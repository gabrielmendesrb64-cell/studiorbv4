"""Procedimentos: cadastro, edição, ativação, exclusão (preservando histórico) e imagens."""
import io
import re
import uuid

from flask import Blueprint, Response, jsonify, request
from PIL import Image, ImageOps, UnidentifiedImageError

from .auth import login_required
from .db import DB_ERRORS, audit, get_db, tx
from .utils import ApiError, clean_str, now_iso, parse_cents, parse_int

bp = Blueprint("procedures", __name__)
Image.MAX_IMAGE_PIXELS = 80_000_000
MAX_SIDE = 1200


def serialize(r):
    return {
        "id": r["id"], "name": r["name"], "description": r["description"] or "",
        "image_url": f"/media/{r['image_path']}" if r["image_path"] else None,
        "price_cents": r["price_cents"], "maintenance_price_cents": r["maintenance_price_cents"],
        "duration_min": r["duration_min"], "maintenance_duration_min": r["maintenance_duration_min"],
        "active": bool(r["active"]), "usage_count": r["usage_count"] if "usage_count" in r.keys() else 0,
    }


def _payload():
    if request.content_type and request.content_type.startswith("multipart/"):
        return request.form
    return request.get_json(silent=True) or {}


def _save_image(file_storage):
    """Valida pelo conteúdo real (não pela extensão), corrige rotação, redimensiona e grava NO BANCO
    (assim as fotos sobrevivem a novos deploys em hospedagens sem disco persistente)."""
    try:
        img = Image.open(file_storage.stream)
        if img.format not in ("JPEG", "PNG", "WEBP", "GIF", "MPO", "HEIF", "MIT"):
            raise ValueError("formato")
        img = ImageOps.exif_transpose(img)
        img.load()
    except (UnidentifiedImageError, ValueError, OSError, Image.DecompressionBombError):
        raise ApiError("Imagem inválida. Envie uma foto JPG, PNG ou WEBP.", 400, "image")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    has_alpha = img.mode in ("RGBA", "LA", "P") and (img.mode != "P" or "transparency" in img.info)
    buf = io.BytesIO()
    if has_alpha:
        img.convert("RGBA").save(buf, "PNG", optimize=True)
        ext, mime = ".png", "image/png"
    else:
        img.convert("RGB").save(buf, "JPEG", quality=86, optimize=True)
        ext, mime = ".jpg", "image/jpeg"
    name = uuid.uuid4().hex + ext
    get_db().execute("INSERT INTO uploaded_files(name, mime, data, created_at) VALUES (?,?,?,?)",
                     (name, mime, buf.getvalue(), now_iso()))
    return name


def _remove_file(name):
    if name and re.fullmatch(r"[0-9a-f]{32}\.(jpg|png)", name):
        try:
            get_db().execute("DELETE FROM uploaded_files WHERE name = ?", (name,))
        except DB_ERRORS:
            pass


def _parse(data):
    name = clean_str(data.get("name"), "name", "o nome do procedimento", True, 100)
    description = clean_str(data.get("description"), "description", "a descrição", False, 600)
    price = parse_cents(data.get("price_cents"), "price_cents", "o valor do procedimento")
    duration = parse_int(data.get("duration_min"), "duration_min", "a duração do procedimento", 1, 1440)
    m_price = parse_cents(data.get("maintenance_price_cents"), "maintenance_price_cents", "o valor da manutenção", False)
    m_dur = parse_int(data.get("maintenance_duration_min"), "maintenance_duration_min",
                      "a duração da manutenção", 1, 1440, False)
    if (m_price is None) != (m_dur is None):
        raise ApiError("Para oferecer manutenção, informe o valor e a duração da manutenção.", 400,
                       "maintenance_price_cents" if m_price is None else "maintenance_duration_min")
    active = str(data.get("active", "1")).lower() in ("1", "true", "on", "yes")
    return name, description, price, duration, m_price, m_dur, active


def _check_unique_name(db, name, ignore_id=None):
    row = db.execute("SELECT id FROM procedures WHERE lower(name) = lower(?) AND deleted_at IS NULL AND id <> ?",
                     (name, ignore_id or 0)).fetchone()
    if row:
        raise ApiError("Já existe um procedimento com este nome.", 409, "name")


@bp.get("/api/procedures")
@login_required
def list_procedures():
    rows = get_db().execute(
        """SELECT p.*, (SELECT COUNT(*) FROM appointments a WHERE a.procedure_id = p.id) AS usage_count
           FROM procedures p WHERE p.deleted_at IS NULL ORDER BY p.active DESC, lower(p.name)""").fetchall()
    return jsonify(items=[serialize(r) for r in rows])


@bp.post("/api/procedures")
@login_required
def create_procedure():
    data = _payload()
    name, desc, price, dur, m_price, m_dur, active = _parse(data)
    file = request.files.get("image")
    image = _save_image(file) if file and file.filename else None
    try:
        with tx() as db:
            _check_unique_name(db, name)
            now = now_iso()
            cur = db.execute(
                """INSERT INTO procedures(name, description, image_path, price_cents, maintenance_price_cents,
                   duration_min, maintenance_duration_min, active, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (name, desc, image, price, m_price, dur, m_dur, int(active), now, now))
            pid = cur.lastrowid
            audit(db, "procedure", pid, "created", {"name": name, "price_cents": price})
    except BaseException:
        _remove_file(image)
        raise
    row = get_db().execute("SELECT *, 0 AS usage_count FROM procedures WHERE id = ?", (pid,)).fetchone()
    return jsonify(item=serialize(row)), 201


@bp.put("/api/procedures/<int:pid>")
@login_required
def update_procedure(pid):
    data = _payload()
    name, desc, price, dur, m_price, m_dur, active = _parse(data)
    file = request.files.get("image")
    new_image = _save_image(file) if file and file.filename else None
    remove = str(data.get("remove_image", "")).lower() in ("1", "true")
    old_image = None
    try:
        with tx() as db:
            row = db.execute("SELECT * FROM procedures WHERE id = ? AND deleted_at IS NULL", (pid,)).fetchone()
            if not row:
                raise ApiError("Procedimento não encontrado.", 404)
            _check_unique_name(db, name, pid)
            image = row["image_path"]
            if new_image or remove:
                old_image, image = row["image_path"], new_image
            changes = {}
            for key, new in (("name", name), ("description", desc), ("price_cents", price),
                             ("maintenance_price_cents", m_price), ("duration_min", dur),
                             ("maintenance_duration_min", m_dur), ("active", int(active))):
                if (row[key] or None) != (new or None) if key in ("description",) else row[key] != new:
                    changes[key] = {"de": row[key], "para": new}
            if new_image or remove:
                changes["image"] = True
            db.execute(
                """UPDATE procedures SET name=?, description=?, image_path=?, price_cents=?, maintenance_price_cents=?,
                   duration_min=?, maintenance_duration_min=?, active=?, updated_at=? WHERE id=?""",
                (name, desc, image, price, m_price, dur, m_dur, int(active), now_iso(), pid))
            if changes:
                audit(db, "procedure", pid, "updated", changes)
    except BaseException:
        _remove_file(new_image)
        raise
    _remove_file(old_image)
    row = get_db().execute(
        "SELECT p.*, (SELECT COUNT(*) FROM appointments a WHERE a.procedure_id = p.id) AS usage_count "
        "FROM procedures p WHERE id = ?", (pid,)).fetchone()
    return jsonify(item=serialize(row))


@bp.post("/api/procedures/<int:pid>/toggle")
@login_required
def toggle_procedure(pid):
    data = request.get_json(silent=True) or {}
    active = 1 if data.get("active") else 0
    with tx() as db:
        cur = db.execute("UPDATE procedures SET active = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL",
                         (active, now_iso(), pid))
        if cur.rowcount == 0:
            raise ApiError("Procedimento não encontrado.", 404)
        audit(db, "procedure", pid, "activated" if active else "deactivated")
    return jsonify(ok=True, active=bool(active))


@bp.delete("/api/procedures/<int:pid>")
@login_required
def delete_procedure(pid):
    image = None
    with tx() as db:
        row = db.execute("SELECT * FROM procedures WHERE id = ? AND deleted_at IS NULL", (pid,)).fetchone()
        if not row:
            raise ApiError("Procedimento não encontrado.", 404)
        used = db.execute("SELECT COUNT(*) FROM appointments WHERE procedure_id = ?", (pid,)).fetchone()[0]
        if used:
            # há histórico: mantém o registro (atendimentos antigos continuam intactos), apenas oculta e desativa
            db.execute("UPDATE procedures SET deleted_at = ?, active = 0, updated_at = ? WHERE id = ?",
                       (now_iso(), now_iso(), pid))
            mode = "archived"
        else:
            db.execute("DELETE FROM procedures WHERE id = ?", (pid,))
            image, mode = row["image_path"], "deleted"
        audit(db, "procedure", pid, "deleted" if mode == "deleted" else "archived", {"name": row["name"]})
    _remove_file(image)
    return jsonify(ok=True, mode=mode)


@bp.get("/media/<path:name>")
@login_required
def media(name):
    if not re.fullmatch(r"[0-9a-f]{32}\.(jpg|png)", name):
        raise ApiError("Arquivo não encontrado.", 404)
    row = get_db().execute("SELECT mime, data FROM uploaded_files WHERE name = ?", (name,)).fetchone()
    if not row:
        raise ApiError("Arquivo não encontrado.", 404)
    resp = Response(bytes(row["data"]), mimetype=row["mime"])
    resp.headers["Cache-Control"] = "private, max-age=3600"
    return resp
