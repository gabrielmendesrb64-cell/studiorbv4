"""Agendamentos e transições de status."""
import json

from flask import Blueprint, jsonify, request

from .auth import login_required
from .clients import find_or_create_client
from .db import audit, get_db, get_setting, tx
from .utils import (ApiError, clean_email, clean_str, normalize_phone, now_iso, parse_cents, parse_date, parse_int,
                    parse_time, time_to_min, today_sp)

bp = Blueprint("appointments", __name__)

STATUS_LABEL = {"pending": "Pendente", "confirmed": "Confirmado", "completed": "Concluído", "cancelled": "Cancelado"}

BASE_SQL = """
SELECT a.*, c.name AS client_name, c.phone AS client_phone, c.email AS client_email
FROM appointments a JOIN clients c ON c.id = a.client_id
"""


def serialize(r):
    keys = ("id", "client_id", "client_name", "client_phone", "client_email", "procedure_id", "procedure_name", "kind",
            "scheduled_date", "scheduled_time", "duration_min", "price_cents", "status", "notes", "completed_at",
            "completed_date", "received_cents", "cancelled_at", "cancel_reason", "created_at")
    return {k: r[k] for k in keys}


def get_appt(db, aid):
    row = db.execute(BASE_SQL + " WHERE a.id = ?", (aid,)).fetchone()
    if not row:
        raise ApiError("Agendamento não encontrado.", 404)
    return row


def _warnings(db, date, time, duration, ignore_id=None):
    """Conflitos de horário e fora do expediente (avisos que a proprietária pode confirmar)."""
    start, end = time_to_min(time), time_to_min(time) + duration
    msgs = []
    rows = db.execute(
        """SELECT a.id, a.scheduled_time, a.duration_min, c.name FROM appointments a JOIN clients c ON c.id = a.client_id
           WHERE a.scheduled_date = ? AND a.status <> 'cancelled' AND a.id <> ?""", (date, ignore_id or 0)).fetchall()
    for r in rows:
        s = time_to_min(r["scheduled_time"])
        if start < s + r["duration_min"] and s < end:
            msgs.append(f"Conflita com {r['name']} às {r['scheduled_time']} (duração {r['duration_min']} min).")
    opening, closing = get_setting(db, "opening_time", "08:00"), get_setting(db, "closing_time", "20:00")
    if start < time_to_min(opening) or end > time_to_min(closing):
        msgs.append(f"Fora do expediente do studio ({opening} às {closing}).")
    return msgs


def _procedure_for(db, procedure_id, kind, current=None):
    """current = agendamento existente: permite manter procedimento já inativo se não mudou."""
    p = db.execute("SELECT * FROM procedures WHERE id = ?", (procedure_id,)).fetchone()
    unchanged = current is not None and current["procedure_id"] == procedure_id
    if not p or (p["deleted_at"] and not unchanged):
        raise ApiError("Procedimento não encontrado.", 404, "procedure_id")
    if not p["active"] and not unchanged:
        raise ApiError("Este procedimento está inativo e não pode ser agendado.", 400, "procedure_id")
    if kind == "maintenance":
        if p["maintenance_price_cents"] is None:
            raise ApiError("Este procedimento não possui manutenção cadastrada.", 400, "kind")
        return p, p["maintenance_price_cents"], p["maintenance_duration_min"]
    return p, p["price_cents"], p["duration_min"]


def _parse_common(data):
    kind = data.get("kind") or "procedure"
    if kind not in ("procedure", "maintenance"):
        raise ApiError("Tipo de atendimento inválido.", 400, "kind")
    return {
        "name": clean_str(data.get("client_name"), "client_name", "o nome da cliente", True, 120),
        "phone": normalize_phone(data.get("phone")),
        "email": clean_email(data.get("email")),
        "client_id": parse_int(data.get("client_id"), "client_id", "a cliente", 1, 10**9, False),
        "procedure_id": parse_int(data.get("procedure_id"), "procedure_id", "o procedimento", 1, 10**9),
        "kind": kind,
        "date": parse_date(data.get("date"), "date", "a data do atendimento").isoformat(),
        "time": parse_time(data.get("time"), "time", "o horário do atendimento"),
        "price": parse_cents(data.get("price_cents"), "price_cents", "o valor", False),
        "notes": clean_str(data.get("notes"), "notes", "as observações", False, 1000),
        "force": bool(data.get("force")),
    }


@bp.get("/api/appointments")
@login_required
def list_appointments():
    a = request.args
    where, args = [], []
    if a.get("status"):
        sts = [s for s in a["status"].split(",") if s in STATUS_LABEL]
        if sts:
            where.append(f"a.status IN ({','.join('?' * len(sts))})")
            args += sts
    today = today_sp().isoformat()
    when = a.get("when")
    if when == "upcoming":
        where.append("a.scheduled_date >= ?"); args.append(today)
    elif when == "past":
        where.append("a.scheduled_date < ?"); args.append(today)
    elif when == "today":
        where.append("a.scheduled_date = ?"); args.append(today)
    if a.get("date_from"):
        where.append("a.scheduled_date >= ?"); args.append(parse_date(a["date_from"], "date_from").isoformat())
    if a.get("date_to"):
        where.append("a.scheduled_date <= ?"); args.append(parse_date(a["date_to"], "date_to").isoformat())
    if a.get("procedure_id", "").isdigit():
        where.append("a.procedure_id = ?"); args.append(int(a["procedure_id"]))
    if a.get("client_id", "").isdigit():
        where.append("a.client_id = ?"); args.append(int(a["client_id"]))
    q = (a.get("q") or "").strip().lower()
    if q:
        digits = "".join(ch for ch in q if ch.isdigit())
        cond = "(lower(c.name) LIKE ? OR lower(a.procedure_name) LIKE ?"
        args += [f"%{q}%", f"%{q}%"]
        if digits:
            cond += " OR c.phone LIKE ?"; args.append(f"%{digits}%")
        where.append(cond + ")")
    order = "DESC" if a.get("order") == "desc" else "ASC"
    limit = min(int(a["limit"]) if a.get("limit", "").isdigit() else 500, 1000)
    sql = BASE_SQL + (" WHERE " + " AND ".join(where) if where else "")
    db = get_db()
    total = db.execute("SELECT COUNT(*) FROM (" + sql + ") AS q", args).fetchone()[0]
    rows = db.execute(sql + f" ORDER BY a.scheduled_date {order}, a.scheduled_time {order}, a.id {order} LIMIT ?",
                      args + [limit]).fetchall()
    return jsonify(items=[serialize(r) for r in rows], total=total)


@bp.get("/api/appointments/<int:aid>")
@login_required
def get_appointment(aid):
    db = get_db()
    row = get_appt(db, aid)
    hist = db.execute(
        """SELECT l.action, l.details, l.at, u.name AS user_name FROM audit_log l
           LEFT JOIN users u ON u.id = l.user_id WHERE l.entity = 'appointment' AND l.entity_id = ? ORDER BY l.id""",
        (aid,)).fetchall()
    history = [{"action": h["action"], "details": json.loads(h["details"]) if h["details"] else None,
                "at": h["at"], "user": h["user_name"]} for h in hist]
    return jsonify(item=serialize(row), history=history)


@bp.post("/api/appointments")
@login_required
def create_appointment():
    d = _parse_common(request.get_json(silent=True) or {})
    with tx() as db:
        proc, default_price, duration = _procedure_for(db, d["procedure_id"], d["kind"])
        price = default_price if d["price"] is None else d["price"]
        warns = _warnings(db, d["date"], d["time"], duration)
        if warns and not d["force"]:
            raise ApiError("Verifique o horário escolhido.", 409, "time", "warning", {"warnings": warns})
        cid = find_or_create_client(db, d["client_id"], d["name"], d["phone"], d["email"])
        now = now_iso()
        cur = db.execute(
            """INSERT INTO appointments(client_id, procedure_id, procedure_name, kind, scheduled_date, scheduled_time,
               duration_min, price_cents, status, notes, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,'pending',?,?,?)""",
            (cid, proc["id"], proc["name"], d["kind"], d["date"], d["time"], duration, price, d["notes"], now, now))
        aid = cur.lastrowid
        audit(db, "appointment", aid, "created", {"procedure": proc["name"], "kind": d["kind"], "price_cents": price,
                                                  "date": d["date"], "time": d["time"]})
    return jsonify(item=serialize(get_appt(get_db(), aid))), 201


@bp.put("/api/appointments/<int:aid>")
@login_required
def update_appointment(aid):
    d = _parse_common(request.get_json(silent=True) or {})
    with tx() as db:
        cur_row = get_appt(db, aid)
        if cur_row["status"] not in ("pending", "confirmed"):
            raise ApiError("Somente agendamentos pendentes ou confirmados podem ser editados.", 409)
        same_proc = cur_row["procedure_id"] == d["procedure_id"] and cur_row["kind"] == d["kind"]
        proc, default_price, duration = _procedure_for(db, d["procedure_id"], d["kind"], cur_row)
        if same_proc:  # mantém nome e duração combinados no momento do agendamento
            name_snapshot, duration = cur_row["procedure_name"], cur_row["duration_min"]
            default_price = cur_row["price_cents"]
        else:
            name_snapshot = proc["name"]
        price = default_price if d["price"] is None else d["price"]
        warns = _warnings(db, d["date"], d["time"], duration, aid)
        if warns and not d["force"]:
            raise ApiError("Verifique o horário escolhido.", 409, "time", "warning", {"warnings": warns})
        cid = find_or_create_client(db, d["client_id"], d["name"], d["phone"], d["email"])
        db.execute(
            """UPDATE appointments SET client_id=?, procedure_id=?, procedure_name=?, kind=?, scheduled_date=?,
               scheduled_time=?, duration_min=?, price_cents=?, notes=?, updated_at=? WHERE id=?""",
            (cid, proc["id"], name_snapshot, d["kind"], d["date"], d["time"], duration, price, d["notes"], now_iso(), aid))
        changes = {}
        for label, old, new in (("data", cur_row["scheduled_date"], d["date"]), ("horário", cur_row["scheduled_time"], d["time"]),
                                ("procedimento", cur_row["procedure_name"], name_snapshot),
                                ("valor", cur_row["price_cents"], price), ("cliente", cur_row["client_id"], cid)):
            if old != new:
                changes[label] = {"de": old, "para": new}
        audit(db, "appointment", aid, "updated", changes or None)
    return jsonify(item=serialize(get_appt(get_db(), aid)))


def _transition(aid, allowed_from, to, extra_sets="", extra_args=(), details=None, action=None):
    """Troca de status atômica: o UPDATE só afeta a linha se o status de origem ainda for válido,
    então duas requisições simultâneas jamais concluem (ou contabilizam) o mesmo atendimento duas vezes."""
    with tx() as db:
        row = get_appt(db, aid)
        marks = ",".join("?" * len(allowed_from))
        cur = db.execute(
            f"UPDATE appointments SET status = ?, updated_at = ?{extra_sets} WHERE id = ? AND status IN ({marks})",
            (to, now_iso(), *extra_args, aid, *allowed_from))
        if cur.rowcount != 1:
            raise ApiError(f"Não foi possível alterar: o agendamento já está {STATUS_LABEL[row['status']].lower()}.",
                           409, code="bad_status")
        audit(db, "appointment", aid, action or to, {"de": row["status"], "para": to, **(details or {})})
    return jsonify(item=serialize(get_appt(get_db(), aid)))


@bp.post("/api/appointments/<int:aid>/confirm")
@login_required
def confirm(aid):
    return _transition(aid, ("pending",), "confirmed")


@bp.post("/api/appointments/<int:aid>/cancel")
@login_required
def cancel(aid):
    data = request.get_json(silent=True) or {}
    reason = clean_str(data.get("reason"), "reason", "o motivo", False, 300)
    return _transition(aid, ("pending", "confirmed"), "cancelled", ", cancelled_at = ?, cancel_reason = ?",
                       (now_iso(), reason), {"motivo": reason} if reason else None)


@bp.post("/api/appointments/<int:aid>/reopen")
@login_required
def reopen(aid):
    return _transition(aid, ("cancelled",), "pending", ", cancelled_at = NULL, cancel_reason = NULL", action="reopened")


@bp.post("/api/appointments/<int:aid>/complete")
@login_required
def complete(aid):
    data = request.get_json(silent=True) or {}
    with_db = get_db()
    row = get_appt(with_db, aid)
    received = parse_cents(data.get("received_cents"), "received_cents", "o valor recebido", False)
    if received is None:
        received = row["price_cents"]
    cdate = data.get("completed_date")
    cdate = parse_date(cdate, "completed_date", "a data de conclusão").isoformat() if cdate else today_sp().isoformat()
    if cdate > today_sp().isoformat():
        raise ApiError("A data de conclusão não pode ser no futuro.", 400, "completed_date")
    return _transition(aid, ("pending", "confirmed"), "completed",
                       ", completed_at = ?, completed_date = ?, received_cents = ?",
                       (now_iso(), cdate, received),
                       {"valor_recebido_cents": received, "data_conclusao": cdate}, "completed")
