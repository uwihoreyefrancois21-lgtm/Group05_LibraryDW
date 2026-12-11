"""Shared PostgreSQL connection for every script in the project.

Settings come from environment variables (defaults shown below).
The password is read from LIBRARY_DW_PASSWORD. If that is not set,
the script asks for it in the terminal.

Windows Command Prompt (this window only):
    set LIBRARY_DW_PASSWORD=your_password
PowerShell:
    $env:LIBRARY_DW_PASSWORD="your_password"
"""
import os
from getpass import getpass
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

_password = None


def get_settings() -> dict:
    return {
        "host": os.environ.get("LIBRARY_DW_HOST", "localhost"),
        "port": int(os.environ.get("LIBRARY_DW_PORT", "5432")),
        "user": os.environ.get("LIBRARY_DW_USER", "postgres"),
        "database": os.environ.get("LIBRARY_DW_DB", "library_dw"),
    }


def get_password() -> str:
    global _password
    if _password is None:
        _password = (os.environ.get("LIBRARY_DW_PASSWORD")
                     or getpass(f"PostgreSQL password for {get_settings()['user']}: "))
    return _password


def get_engine(database: str | None = None, autocommit: bool = False):
    """Return a SQLAlchemy engine. Special characters in the password are handled automatically."""
    s = get_settings()
    url = URL.create("postgresql+psycopg2", username=s["user"], password=get_password(),
                     host=s["host"], port=s["port"], database=database or s["database"])
    options = {"isolation_level": "AUTOCOMMIT"} if autocommit else {}
    return create_engine(url, **options)


def run_sql_file(engine, path):
    """Run every statement in a .sql file. Comment lines are skipped."""
    code = "\n".join(ln for ln in Path(path).read_text(encoding="utf-8").splitlines()
                     if not ln.strip().startswith("--"))   # drop comments first
    statements = [stmt.strip() for stmt in code.split(";") if stmt.strip()]
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))
