"""Acesso ao banco: PostgreSQL (produção, ex.: Supabase) quando DATABASE_URL existe; senão SQLite em arquivo.

O restante do código escreve SQL com placeholders `?` e usa apenas: execute/fetchone/fetchall/rowcount/lastrowid.
"""
import json
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from flask import current_app, g

from .utils import now_iso

try:  # driver do PostgreSQL (instalado em produção)
    import psycopg
except ImportError:  # pragma: no cover
    psycopg = None

HERE = Path(__file__).parent
SQLITE_SCHEMA = HERE / "schema.sql"
PG_SCHEMA = HERE / "schema_pg.sql"

DB_ERRORS = (sqlite3.Error,) + ((psycopg.Error,) if psycopg else ())
SQL_LOG = None  # os testes podem apontar para uma lista para registrar as consultas

# tabelas sem coluna "id" (não usam RETURNING id no PostgreSQL)
_NO_ID_TABLES = {"settings", "uploaded_files"}
_INSERT_RE = re.compile(r"^\s*INSERT\s+INTO\s+(\w+)", re.I)


def to_pg(sql):
    """Converte placeholders e pede o id gerado nos INSERTs."""
    out = sql.replace("%", "%%").replace("?", "%s")
    m = _INSERT_RE.match(out)
    if m and m.group(1).lower() not in _NO_ID_TABLES and "returning" not in out.lower():
        out = out.rstrip().rstrip(";") + " RETURNING id"
    return out


class Row(dict):
    """Linha do PostgreSQL: acesso por nome ou por posição, como sqlite3.Row."""
    def __getitem__(self, k):
        if isinstance(k, int):
            return list(self.values())[k]
        return super().__getitem__(k)


def _row_factory(cursor):
    cols = [c.name for c in cursor.description] if cursor.description else []
    return lambda values: Row(zip(cols, values))


class Cursor:
    def __init__(self, cur, lastrowid=None):
        self._c, self.lastrowid = cur, lastrowid

    @property
    def rowcount(self):
        return self._c.rowcount

    def fetchone(self):
        return self._c.fetchone()

    def fetchall(self):
        return self._c.fetchall()

    def __iter__(self):
        return iter(self._c.fetchall())


class Conn:
    def __init__(self, raw, kind):
        self.raw, self.kind = raw, kind

    def execute(self, sql, params=()):
        if SQL_LOG is not None:
            SQL_LOG.append((sql, tuple(params)))
        if self.kind == "pg":
            cur = self.raw.execute(to_pg(sql), tuple(params))
            lastid = None
            if _INSERT_RE.match(sql) and cur.description:
                row = cur.fetchone()
                lastid = row[0] if row else None
            return Cursor(cur, lastid)
        cur = self.raw.execute(sql, tuple(params))
        return Cursor(cur, cur.lastrowid)

    def close(self):
        self.raw.close()


def _connect_sqlite(path):
    raw = sqlite3.connect(path, isolation_level=None, timeout=15)  # autocommit; transações explícitas
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA foreign_keys = ON")
    raw.execute("PRAGMA journal_mode = WAL")
    raw.execute("PRAGMA synchronous = NORMAL")
    raw.execute("PRAGMA busy_timeout = 15000")
    return Conn(raw, "sqlite")


def _connect_pg(url):
    if psycopg is None:
        raise RuntimeError("DATABASE_URL definido, mas o driver não está instalado: pip install 'psycopg[binary]'")
    # prepare_threshold=None: compatível com o pooler do Supabase (modo transação)
    raw = psycopg.connect(url, autocommit=True, prepare_threshold=None, row_factory=_row_factory, connect_timeout=15)
    return Conn(raw, "pg")


def connect(config):
    url = config.get("DATABASE_URL")
    return _connect_pg(url) if url else _connect_sqlite(config["DATABASE"])


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config)
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


@contextmanager
def tx():
    """Transação de escrita atômica."""
    db = get_db()
    db.execute("BEGIN IMMEDIATE" if db.kind == "sqlite" else "BEGIN")
    try:
        yield db
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def init_db(config):
    """Cria as tabelas (idempotente). No PostgreSQL usa trava para vários workers iniciando juntos."""
    if not config.get("DATABASE_URL"):
        Path(config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(config)
    try:
        if conn.kind == "sqlite":
            conn.raw.executescript(SQLITE_SCHEMA.read_text(encoding="utf-8"))
        else:
            conn.raw.execute("BEGIN")
            try:
                conn.raw.execute("SELECT pg_advisory_xact_lock(727401)")
                conn.raw.execute(PG_SCHEMA.read_text(encoding="utf-8"))
                conn.raw.execute("COMMIT")
            except BaseException:
                conn.raw.execute("ROLLBACK")
                raise
    finally:
        conn.close()


def audit(db, entity, entity_id, action, details=None, user_id=None):
    if user_id is None:
        try:
            from flask import session
            user_id = session.get("uid")
        except RuntimeError:
            pass
    db.execute(
        "INSERT INTO audit_log(entity, entity_id, action, details, user_id, at) VALUES (?,?,?,?,?,?)",
        (entity, entity_id, action, json.dumps(details, ensure_ascii=False) if details is not None else None,
         user_id, now_iso()),
    )


def get_setting(db, key, default=""):
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(db, key, value):
    db.execute("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
               (key, value))
