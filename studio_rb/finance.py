"""Financeiro e dashboard. Somente atendimentos CONCLUÍDOS, pela DATA DE CONCLUSÃO."""
from flask import Blueprint, jsonify, request

from .auth import login_required
from .db import get_db
from .utils import ApiError, period_bounds, today_sp

bp = Blueprint("finance", __name__)


@bp.get("/api/dashboard")
@login_required
def dashboard():
    db = get_db()
    today = today_sp().isoformat()
    counts = {r["status"]: r["n"] for r in db.execute("SELECT status, COUNT(*) AS n FROM appointments GROUP BY status")}
    today_n = db.execute(
        "SELECT COUNT(*) FROM appointments WHERE scheduled_date = ? AND status IN ('pending','confirmed','completed')",
        (today,)).fetchone()[0]
    upcoming = db.execute(
        """SELECT a.id, a.scheduled_date, a.scheduled_time, a.status, a.procedure_name, a.kind, a.price_cents, c.name AS client_name
           FROM appointments a JOIN clients c ON c.id = a.client_id
           WHERE a.status IN ('pending','confirmed') AND a.scheduled_date >= ?
           ORDER BY a.scheduled_date, a.scheduled_time LIMIT 8""", (today,)).fetchall()
    ym = today[:7]
    month = db.execute(
        "SELECT COALESCE(SUM(received_cents),0) AS total, COUNT(*) AS n FROM appointments a "
        "WHERE status='completed' AND substr(completed_date,1,7) = ?", (ym,)).fetchone()
    return jsonify(
        pending=counts.get("pending", 0), confirmed=counts.get("confirmed", 0), today=today_n,
        total=sum(counts.values()), completed=counts.get("completed", 0), cancelled=counts.get("cancelled", 0),
        upcoming=[dict(r) for r in upcoming], month_total_cents=month["total"], month_count=month["n"], today_date=today)


@bp.get("/api/finance")
@login_required
def finance():
    mode = request.args.get("mode", "monthly")
    ref = request.args.get("ref") or today_sp().isoformat()[:7]
    start, end, label, short, detail, months = period_bounds(mode, ref)
    pid = request.args.get("procedure_id", "")
    db = get_db()

    where = "a.status = 'completed' AND a.completed_date BETWEEN ? AND ?"
    args = [start, end]
    if pid:
        if not pid.isdigit():
            raise ApiError("Procedimento inválido.", 400, "procedure_id")
        where += " AND a.procedure_id = ?"
        args.append(int(pid))

    t = db.execute(f"SELECT COALESCE(SUM(a.received_cents),0) AS total, COUNT(*) AS n, "
                   f"COUNT(DISTINCT a.client_id) AS clients FROM appointments a WHERE {where}", args).fetchone()
    total, n = t["total"], t["n"]

    by_service = db.execute(
        f"""SELECT a.procedure_id, a.procedure_name AS name, COUNT(*) AS count, SUM(a.received_cents) AS total_cents, MAX(a.completed_at) AS last_at
            FROM appointments a WHERE {where} GROUP BY a.procedure_id, a.procedure_name
            ORDER BY last_at""", args).fetchall()
    # procedimento com nome alterado ao longo do tempo → agrupa pelo id, exibindo o nome mais recente do período
    merged = {}
    for r in by_service:
        m = merged.setdefault(r["procedure_id"], {"procedure_id": r["procedure_id"], "name": r["name"], "count": 0, "total_cents": 0})
        m["name"] = r["name"]  # ordenado por conclusão mais recente: fica o nome mais recente do período
        m["count"] += r["count"]
        m["total_cents"] += r["total_cents"]
    services = sorted(merged.values(), key=lambda x: (-x["total_cents"], x["name"]))
    for s in services:
        s["share"] = round(s["total_cents"] * 100 / total, 1) if total else 0

    rows = db.execute(
        f"""SELECT a.id, c.name AS client_name, a.procedure_name, a.kind, a.scheduled_date, a.scheduled_time,
                   a.completed_date, a.completed_at, a.received_cents, a.price_cents, a.status
            FROM appointments a JOIN clients c ON c.id = a.client_id
            WHERE {where}
            ORDER BY a.completed_date DESC, a.completed_at DESC""", args).fetchall()

    monthly = {m: 0 for m, _ in months}
    for r in db.execute(f"SELECT substr(a.completed_date,1,7) AS m, SUM(a.received_cents) AS t FROM appointments a "
                        f"WHERE {where} GROUP BY m", args):
        monthly[r["m"]] = r["t"]

    return jsonify(
        mode=mode, ref=ref, start=start, end=end, label=label, short=short, detail=detail,
        total_cents=total, count=n, clients=t["clients"], average_cents=round(total / n) if n else 0,
        services=services, items=[dict(r) for r in rows],
        chart=[{"month": m, "label": lb, "total_cents": monthly[m]} for m, lb in months])
