"""Studio RB — sistema de gestão (Flask + SQLite persistente)."""
import logging
import os
import secrets
from datetime import timedelta
from pathlib import Path

from flask import Blueprint, Flask, jsonify, redirect, render_template, request, url_for
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge
from werkzeug.security import generate_password_hash

from . import appointments, auth, clients, finance, procedures, settings
from .db import DB_ERRORS, close_db, get_db, init_db
from .utils import ApiError, now_iso

main = Blueprint("main", __name__)


@main.get("/")
@auth.login_required
def index():
    return render_template("app.html", csrf=auth.csrf_token())


@main.get("/healthz")
def healthz():
    get_db().execute("SELECT 1").fetchone()
    return jsonify(ok=True)


def _load_secret_key(instance_dir):
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    path = Path(instance_dir) / "secret_key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
        try:
            path.chmod(0o600)
        except OSError:
            pass
    return path.read_text().strip()


def create_user(config, name, email, password):
    from .db import connect
    from .utils import clean_email, valid_password
    email = clean_email(email, required=True)
    valid_password(password)
    conn = connect(config)
    try:
        conn.execute("INSERT INTO users(name, email, password_hash, created_at) VALUES (?,?,?,?)",
                     (name, email, generate_password_hash(password), now_iso()))
    finally:
        conn.close()


def _users_count(config):
    from .db import connect
    conn = connect(config)
    try:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    finally:
        conn.close()


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    instance = Path(os.environ.get("STUDIO_DATA_DIR") or Path(app.root_path).parent / "instance")
    instance.mkdir(parents=True, exist_ok=True)
    app.config.update(
        INSTANCE_DIR=str(instance),
        DATABASE=str(instance / "studio_rb.db"),
        DATABASE_URL=os.environ.get("DATABASE_URL") or None,  # PostgreSQL (Supabase); sem ele usa SQLite
        MAX_CONTENT_LENGTH=41 * 1024 * 1024,  # fotos de até 40 MB
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
        JSON_AS_ASCII=False,
        BASE_URL=os.environ.get("BASE_URL", ""),
        SMTP_HOST=os.environ.get("SMTP_HOST", ""),
        SMTP_PORT=int(os.environ.get("SMTP_PORT", "587")),
        SMTP_USER=os.environ.get("SMTP_USER", ""),
        SMTP_PASSWORD=os.environ.get("SMTP_PASSWORD", ""),
        SMTP_FROM=os.environ.get("SMTP_FROM", "Studio RB <no-reply@studiorb.local>"),
        SMTP_TLS=os.environ.get("SMTP_TLS", "1") == "1",
    )
    if config:
        app.config.update(config)
        if "DATABASE" in config:
            app.config["INSTANCE_DIR"] = str(Path(config["DATABASE"]).parent)
    app.secret_key = app.config.get("SECRET_KEY") or _load_secret_key(app.config["INSTANCE_DIR"])

    logging.basicConfig(level=logging.INFO)
    init_db(app.config)

    # usuária inicial via variáveis de ambiente (nenhuma senha fica no código)
    email, pw = os.environ.get("STUDIO_ADMIN_EMAIL"), os.environ.get("STUDIO_ADMIN_PASSWORD")
    if email and pw:
        if not _users_count(app.config):
            create_user(app.config, os.environ.get("STUDIO_ADMIN_NAME", "Proprietária"), email, pw)

    if os.environ.get("TRUST_PROXY") == "1":  # atrás de proxy (Render): IP real do cliente e https corretos
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    app.teardown_appcontext(close_db)
    for bp in (auth.bp, procedures.bp, clients.bp, appointments.bp, finance.bp, settings.bp, main):
        app.register_blueprint(bp)

    @app.before_request
    def _csrf():
        if request.path.startswith("/api/") and request.path not in ("/api/login", "/api/password/forgot",
                                                                      "/api/password/reset"):
            auth.check_csrf()
        elif request.path in ("/api/login", "/api/password/forgot", "/api/password/reset"):
            auth.check_csrf()

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src https://fonts.gstatic.com; script-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        if request.path.startswith("/api/") or request.path in ("/", "/login"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(ApiError)
    def _api_error(e):
        body = {"error": e.message, "field": e.field, "code": e.code, **e.extra}
        return jsonify(body), e.status

    @app.errorhandler(RequestEntityTooLarge)
    def _too_large(_e):
        return jsonify(error="Arquivo muito grande (máximo de 40 MB).", field="image"), 413

    def _db_error(e):
        app.logger.exception("Erro de banco de dados")
        if "locked" in str(e).lower():
            return jsonify(error="O banco de dados está ocupado. Tente novamente em instantes.", code="db_busy"), 503
        return jsonify(error="Não foi possível salvar as informações. Nada foi alterado; tente novamente.",
                       code="db_error"), 500

    for _cls in DB_ERRORS:
        app.register_error_handler(_cls, _db_error)

    @app.errorhandler(HTTPException)
    def _http_error(e):
        if request.path.startswith("/api/") or request.path.startswith("/media/"):
            return jsonify(error=e.description, code=e.name), e.code
        if e.code == 404:
            return redirect(url_for("main.index"))
        return e

    @app.errorhandler(Exception)
    def _unexpected(e):
        app.logger.exception("Erro inesperado")
        return jsonify(error="Ocorreu um erro inesperado. Tente novamente.", code="server_error"), 500

    return app
