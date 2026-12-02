"""Clientes."""
from flask import Blueprint, jsonify, request

from .auth import login_required
from .db import audit, get_db, tx
from .utils import ApiError, clean_email, clean_str, normalize_phone, now_iso

bp = Blueprint("clients", __name__)

STATS_SQL = """
SELECT c.*,
  (SELECT COUNT(*) FROM appointments a WHERE a.client_id = c.id) AS appointments_count,
  (SELECT COUNT(*) FROM appointments a WHERE a.client_id = c.id AND a.status = 'completed') AS completed_count,
  (SELECT COALESCE(SUM(received_cents), 0) FROM appointments a WHERE a.client_id = c.id AND a.status = 'completed') AS total_received_cents,
  (SELECT MAX(scheduled_date) FROM appointments a WHERE a.client_id = c.id AND a.status = 'completed') AS last_visit
FROM clients c
"""


def serialize(r):
    return {k: r[k] for k in ("id", "name", "phone", "email", "notes", "appointments_count",
                              "completed_count", "total_received_cents", "last_visit")}


def find_or_create_client(db, client_id, name, phone, email):
    """Usa a cliente existente (por id, ou por telefone + nome) ou cadastra uma nova."""
    if client_id:
        row = db.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
        if not row:
            raise ApiError("Cliente não encontrada.", 404, "client_id")
        if email and not row["email"]:
            db.execute("UPDATE clients SET email = ?, updated_at = ? WHERE id = ?", (email, now_iso(), row["id"]))
        return row["id"]
    row = db.execute("SELECT id, email FROM clients WHERE phone = ? AND lower(name) = lower(?)", (phone, name)).fetchone()
    if row:
        if email and not row["email"]:
            db.execute("UPDATE clients SET email = ?, updated_at = ? WHERE id = ?", (email, now_iso(), row["id"]))
        return row["id"]
    now = now_iso()
    cur = db.execute("INSERT INTO clients(name, phone, email, created_at, updated_at) VALUES (?,?,?,?,?)",
                     (name, phone, email, now, now))
    audit(db, "client", cur.lastrowid, "created", {"name": name})
    return cur.lastrowid


def _parse(data):
    name = clean_str(data.get("name"), "name", "o nome da cliente", True, 120)
    phone = normalize_phone(data.get("phone"))
    email = clean_email(data.get("email"))
    notes = clean_str(data.get("notes"), "notes", "as observações", False, 1000)
    return name, phone, email, notes


@bp.get("/api/clients")
@login_required
def list_clients():
    q = (request.args.get("q") or "").strip()
    sql, args = STATS_SQL, []
    if q:
        digits = "".join(ch for ch in q if ch.isdigit())
        sql += " WHERE lower(c.name) LIKE ? OR lower(COALESCE(c.email,'')) LIKE ?"
        args += [f"%{q.lower()}%", f"%{q.lower()}%"]
        if digits:
            sql += " OR c.phone LIKE ?"
            args.append(f"%{digits}%")
    sql += " ORDER BY lower(c.name) LIMIT 1000"
    rows = get_db().execute(sql, args).fetchall()
    return jsonify(items=[serialize(r) for r in rows])


@bp.get("/api/clients/<int:cid>")
@login_required
def get_client(cid):
    db = get_db()
    row = db.execute(STATS_SQL + " WHERE c.id = ?", (cid,)).fetchone()
    if not row:
        raise ApiError("Cliente não encontrada.", 404)
    appts = db.execute(
        """SELECT id, procedure_name, kind, scheduled_date, scheduled_time, status, price_cents, received_cents, completed_date
           FROM appointments WHERE client_id = ? ORDER BY scheduled_date DESC, scheduled_time DESC""", (cid,)).fetchall()
    return jsonify(item=serialize(row), appointments=[dict(a) for a in appts])


@bp.post("/api/clients")
@login_required
def create_client():
    name, phone, email, notes = _parse(request.get_json(silent=True) or {})
    with tx() as db:
        if db.execute("SELECT 1 FROM clients WHERE phone = ? AND lower(name) = lower(?)", (phone, name)).fetchone():
            raise ApiError("Esta cliente já está cadastrada com este telefone.", 409, "phone")
        now = now_iso()
        cur = db.execute("INSERT INTO clients(name, phone, email, notes, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                         (name, phone, email, notes, now, now))
        audit(db, "client", cur.lastrowid, "created", {"name": name})
        cid = cur.lastrowid
    return jsonify(item=serialize(get_db().execute(STATS_SQL + " WHERE c.id = ?", (cid,)).fetchone())), 201


@bp.put("/api/clients/<int:cid>")
@login_required
def update_client(cid):
    name, phone, email, notes = _parse(request.get_json(silent=True) or {})
    with tx() as db:
        if not db.execute("SELECT 1 FROM clients WHERE id = ?", (cid,)).fetchone():
            raise ApiError("Cliente não encontrada.", 404)
        if db.execute("SELECT 1 FROM clients WHERE phone = ? AND lower(name) = lower(?) AND id <> ?",
                      (phone, name, cid)).fetchone():
            raise ApiError("Já existe outra cliente com este nome e telefone.", 409, "phone")
        db.execute("UPDATE clients SET name=?, phone=?, email=?, notes=?, updated_at=? WHERE id=?",
                   (name, phone, email, notes, now_iso(), cid))
        audit(db, "client", cid, "updated", {"name": name})
    return jsonify(item=serialize(get_db().execute(STATS_SQL + " WHERE c.id = ?", (cid,)).fetchone()))


@bp.delete("/api/clients/<int:cid>")
@login_required
def delete_client(cid):
    with tx() as db:
        row = db.execute("SELECT name FROM clients WHERE id = ?", (cid,)).fetchone()
        if not row:
            raise ApiError("Cliente não encontrada.", 404)
        if db.execute("SELECT 1 FROM appointments WHERE client_id = ? LIMIT 1", (cid,)).fetchone():
            raise ApiError("Esta cliente possui agendamentos no histórico e não pode ser excluída.", 409)
        db.execute("DELETE FROM clients WHERE id = ?", (cid,))
        audit(db, "client", cid, "deleted", {"name": row["name"]})
    return jsonify(ok=True)
