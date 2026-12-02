#!/usr/bin/env python3
"""Utilitário de administração (funciona com SQLite e com PostgreSQL/Supabase via DATABASE_URL).

  python manage.py create-user "Nome" email@exemplo.com     (pede a senha)
  python manage.py reset-password email@exemplo.com         (pede a nova senha)
  python manage.py backup [destino.db]                       (somente SQLite; no Supabase use os backups do painel)
"""
import getpass
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from werkzeug.security import generate_password_hash

from studio_rb import create_app, create_user
from studio_rb.db import connect
from studio_rb.utils import valid_password


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 1
    app = create_app()
    cfg = app.config
    cmd = argv[1]
    if cmd == "create-user" and len(argv) == 4:
        pw = getpass.getpass("Senha: ")
        if pw != getpass.getpass("Repita a senha: "):
            print("As senhas não conferem.")
            return 1
        create_user(cfg, argv[2], argv[3], pw)
        print("Usuária criada.")
    elif cmd == "reset-password" and len(argv) == 3:
        pw = valid_password(getpass.getpass("Nova senha: "))
        conn = connect(cfg)
        try:
            n = conn.execute("UPDATE users SET password_hash=?, session_version=session_version+1 WHERE email=?",
                             (generate_password_hash(pw), argv[2].strip().lower())).rowcount
        finally:
            conn.close()
        print("Senha alterada." if n else "E-mail não encontrado.")
    elif cmd == "backup":
        if cfg.get("DATABASE_URL"):
            print("Banco PostgreSQL: use os backups do painel do Supabase (ou pg_dump).")
            return 1
        dest = Path(argv[2] if len(argv) > 2 else f"backup-{datetime.now():%Y%m%d-%H%M}.db")
        src, dst = sqlite3.connect(cfg["DATABASE"]), sqlite3.connect(dest)
        src.backup(dst)
        dst.close(); src.close()
        print(f"Backup salvo em {dest}")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
