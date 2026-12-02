"""Configurações do studio."""
from flask import Blueprint, jsonify, request

from .auth import login_required
from .db import audit, get_db, get_setting, set_setting, tx
from .utils import ApiError, clean_str, parse_time, time_to_min

bp = Blueprint("settings", __name__)


def _payload(db):
    return {"studio_name": get_setting(db, "studio_name", "Studio RB"),
            "opening_time": get_setting(db, "opening_time", "08:00"),
            "closing_time": get_setting(db, "closing_time", "20:00")}


@bp.get("/api/settings")
@login_required
def get_settings():
    return jsonify(**_payload(get_db()))


@bp.put("/api/settings")
@login_required
def put_settings():
    data = request.get_json(silent=True) or {}
    name = clean_str(data.get("studio_name"), "studio_name", "o nome do studio", True, 80)
    o = parse_time(data.get("opening_time"), "opening_time", "a hora de abertura")
    c = parse_time(data.get("closing_time"), "closing_time", "a hora de fechamento")
    if time_to_min(o) >= time_to_min(c):
        raise ApiError("A abertura deve ser antes do fechamento.", 400, "closing_time")
    with tx() as db:
        for k, v in (("studio_name", name), ("opening_time", o), ("closing_time", c)):
            set_setting(db, k, v)
        audit(db, "settings", None, "updated", {"studio_name": name, "opening_time": o, "closing_time": c})
    return jsonify(**_payload(get_db()))


@bp.get("/api/audit")
@login_required
def audit_list():
    rows = get_db().execute(
        """SELECT l.entity, l.entity_id, l.action, l.details, l.at, u.name AS user_name FROM audit_log l
           LEFT JOIN users u ON u.id = l.user_id ORDER BY l.id DESC LIMIT 100""").fetchall()
    return jsonify(items=[dict(r) for r in rows])
