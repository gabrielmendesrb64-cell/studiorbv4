"""Autenticação, sessão, CSRF, limite de tentativas e recuperação de senha."""
import hashlib
import hmac
import logging
import secrets
import smtplib
import time
from datetime import timedelta
from email.message import EmailMessage
from functools import wraps
from pathlib import Path

from flask import Blueprint, current_app, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .db import audit, get_db, get_setting, tx
from .utils import ApiError, clean_email, clean_str, now_iso, today_sp, valid_password

bp = Blueprint("auth", __name__)
log = logging.getLogger("studio_rb")

MAX_FAILS = 5
WINDOW = 15 * 60
RESET_TTL = 60 * 60
# hash falso para manter o tempo de resposta parecido quando o e-mail não existe
_DUMMY_HASH = generate_password_hash("senha-inexistente-0")


# ---------- sessão / usuário atual ----------
def current_user():
    if "user" in g:
        return g.user
    user = None
    uid = session.get("uid")
    if uid:
        row = get_db().execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        if row and row["session_version"] == session.get("uv"):
            user = row
        else:
            session.clear()
    g.user = user
    return user


def login_required(view):
    @wraps(view)
    def wrapper(*a, **kw):
        if not current_user():
            if request.path.startswith("/api/") or request.path.startswith("/media/"):
                raise ApiError("Sessão expirada. Entre novamente.", 401, code="auth")
            return redirect(url_for("auth.login_page"))
        return view(*a, **kw)
    return wrapper


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def check_csrf():
    """Chamado em before_request para métodos que alteram dados."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sent = request.headers.get("X-CSRF-Token", "")
        expected = session.get("csrf", "")
        if not expected or not hmac.compare_digest(sent, expected):
            raise ApiError("Requisição inválida. Recarregue a página e tente de novo.", 403, code="csrf")


def user_payload(u):
    return {"id": u["id"], "name": u["name"], "email": u["email"]}


# ---------- páginas ----------
@bp.get("/login")
def login_page():
    if current_user():
        return redirect(url_for("main.index"))
    return render_template("login.html", csrf=csrf_token())


@bp.get("/reset")
def reset_page():
    return render_template("reset.html", csrf=csrf_token())


# ---------- API ----------
def _client_ip():
    return request.remote_addr or "?"


def _too_many(db, email, ip):
    since = time.time() - WINDOW
    fails = db.execute(
        "SELECT COUNT(*) FROM login_attempts WHERE email = ? AND ip = ? AND success = 0 AND at > ?",
        (email, ip, since)).fetchone()[0]
    return fails >= MAX_FAILS


@bp.post("/api/login")
def api_login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    remember = bool(data.get("remember"))
    if not email or not password:
        raise ApiError("Informe e-mail e senha.", 400)
    db = get_db()
    ip = _client_ip()
    if _too_many(db, email, ip):
        raise ApiError("Muitas tentativas. Aguarde alguns minutos e tente novamente.", 429, code="rate_limit")
    user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    ok = check_password_hash(user["password_hash"] if user else _DUMMY_HASH, password) and user is not None
    with tx() as t:
        t.execute("INSERT INTO login_attempts(email, ip, success, at) VALUES (?,?,?,?)",
                  (email[:254], ip, 1 if ok else 0, time.time()))
        t.execute("DELETE FROM login_attempts WHERE at < ?", (time.time() - 24 * 3600,))
        if ok:
            t.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now_iso(), user["id"]))
    if not ok:
        raise ApiError("E-mail ou senha incorretos.", 401, code="bad_credentials")
    session.clear()  # evita fixação de sessão
    session["uid"] = user["id"]
    session["uv"] = user["session_version"]
    session["csrf"] = secrets.token_urlsafe(32)
    session.permanent = remember  # "manter conectada": 30 dias; senão expira ao fechar o navegador
    return jsonify(ok=True, user=user_payload(user), csrf=session["csrf"])


@bp.post("/api/logout")
def api_logout():
    session.clear()
    return jsonify(ok=True)


@bp.get("/api/session")
def api_session():
    user = current_user()
    if not user:
        raise ApiError("Não autenticado.", 401, code="auth")
    db = get_db()
    return jsonify(user=user_payload(user), csrf=csrf_token(), today=today_sp().isoformat(),
                   studio_name=get_setting(db, "studio_name", "Studio RB"))


# ---------- recuperação de senha ----------
def _send_reset(email, name, link):
    cfg = current_app.config
    if cfg.get("SMTP_HOST"):
        msg = EmailMessage()
        msg["Subject"] = "Studio RB — redefinição de senha"
        msg["From"] = cfg["SMTP_FROM"]
        msg["To"] = email
        msg.set_content(
            f"Olá, {name}!\n\nPara criar uma nova senha, acesse o link abaixo (válido por 1 hora):\n{link}\n\n"
            "Se você não pediu isso, ignore este e-mail.")
        try:
            with smtplib.SMTP(cfg["SMTP_HOST"], cfg["SMTP_PORT"], timeout=15) as s:
                if cfg.get("SMTP_TLS", True):
                    s.starttls()
                if cfg.get("SMTP_USER"):
                    s.login(cfg["SMTP_USER"], cfg["SMTP_PASSWORD"])
                s.send_message(msg)
            return
        except Exception:  # noqa: BLE001
            log.exception("Falha ao enviar e-mail de redefinição")
    # Sem SMTP configurado (ou falha): o link fica registrado no servidor para a administradora.
    path = Path(cfg["INSTANCE_DIR"]) / "reset_links.log"
    with path.open("a", encoding="utf-8") as f:
        f.write(f"{now_iso()}  {email}  {link}\n")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    log.warning("SMTP não configurado: link de redefinição de %s gravado em %s", email, path)


@bp.post("/api/password/forgot")
def api_forgot():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    generic = jsonify(ok=True, message="Se o e-mail estiver cadastrado, enviaremos as instruções para redefinir a senha.")
    if not email:
        raise ApiError("Informe o e-mail.", 400, "email")
    db = get_db()
    ip = _client_ip()
    # limite simples reaproveitando a tabela de tentativas
    key = "reset:" + email
    since = time.time() - WINDOW
    n = db.execute("SELECT COUNT(*) FROM login_attempts WHERE email = ? AND at > ?", (key, since)).fetchone()[0]
    if n >= 3:
        return generic
    user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    with tx() as t:
        t.execute("INSERT INTO login_attempts(email, ip, success, at) VALUES (?,?,?,?)", (key[:254], ip, 1, time.time()))
        if user:
            token = secrets.token_urlsafe(32)
            t.execute("INSERT INTO password_resets(user_id, token_hash, expires_at, created_at) VALUES (?,?,?,?)",
                      (user["id"], hashlib.sha256(token.encode()).hexdigest(), time.time() + RESET_TTL, now_iso()))
            audit(t, "account", user["id"], "password_reset_requested", user_id=user["id"])
    if user:
        base = current_app.config.get("BASE_URL") or request.host_url.rstrip("/")
        _send_reset(user["email"], user["name"], f"{base}/reset?token={token}")
    return generic


@bp.post("/api/password/reset")
def api_reset():
    data = request.get_json(silent=True) or {}
    token = data.get("token") or ""
    pw = valid_password(data.get("password"))
    th = hashlib.sha256(token.encode()).hexdigest()
    with tx() as t:
        row = t.execute("SELECT * FROM password_resets WHERE token_hash = ?", (th,)).fetchone()
        if not row or row["used_at"] or row["expires_at"] < time.time():
            raise ApiError("Link inválido ou expirado. Peça uma nova redefinição.", 400, code="bad_token")
        t.execute("UPDATE password_resets SET used_at = ? WHERE id = ?", (now_iso(), row["id"]))
        # invalida sessões antigas ao trocar a senha
        t.execute("UPDATE users SET password_hash = ?, session_version = session_version + 1 WHERE id = ?",
                  (generate_password_hash(pw), row["user_id"]))
        audit(t, "account", row["user_id"], "password_reset_done", user_id=row["user_id"])
    session.clear()
    return jsonify(ok=True)


# ---------- conta ----------
@bp.put("/api/account")
@login_required
def api_account():
    data = request.get_json(silent=True) or {}
    name = clean_str(data.get("name"), "name", "o nome", True, 100)
    email = clean_email(data.get("email"), required=True)
    u = current_user()
    with tx() as t:
        if t.execute("SELECT 1 FROM users WHERE email = ? AND id <> ?", (email, u["id"])).fetchone():
            raise ApiError("Este e-mail já está em uso.", 409, "email")
        t.execute("UPDATE users SET name = ?, email = ? WHERE id = ?", (name, email, u["id"]))
        audit(t, "account", u["id"], "profile_updated")
    g.pop("user", None)
    return jsonify(ok=True, user=user_payload(current_user()))


@bp.post("/api/account/password")
@login_required
def api_change_password():
    data = request.get_json(silent=True) or {}
    u = current_user()
    if not check_password_hash(u["password_hash"], data.get("current") or ""):
        raise ApiError("Senha atual incorreta.", 400, "current")
    pw = valid_password(data.get("password"), "password")
    with tx() as t:
        t.execute("UPDATE users SET password_hash = ?, session_version = session_version + 1 WHERE id = ?",
                  (generate_password_hash(pw), u["id"]))
        audit(t, "account", u["id"], "password_changed")
    new_uv = get_db().execute("SELECT session_version FROM users WHERE id = ?", (u["id"],)).fetchone()[0]
    session["uv"] = new_uv  # mantém esta sessão; as demais são encerradas
    g.pop("user", None)
    return jsonify(ok=True)
