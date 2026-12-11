#!/usr/bin/env python3
"""Backup and restore-drill for the PostgreSQL warehouse.

Usage:
  python 07_Security_Documentation/backup_restore.py backup
  python 07_Security_Documentation/backup_restore.py restore backups/<file>.backup

backup   writes a full custom-format dump with pg_dump, then restores it into a
         temporary drill database and counts rows to prove the backup is usable.
restore  restore drill only: restores into library_dw_restore_drill and reports counts.
         The live library_dw database is not changed.

Needs PostgreSQL's pg_dump and pg_restore tools. If they are not on PATH, set:
  set PG_BIN=C:\\Program Files\\PostgreSQL\\17\\bin
"""
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from db_config import get_engine, get_password, get_settings  # noqa: E402

BACKUP_DIR = ROOT / "backups"
DRILL_DB = "library_dw_restore_drill"
TABLES = ["fact_library_usage", "dim_patron", "dim_department", "dim_date", "audit_log"]


def tool(name: str) -> str:
    bin_dir = os.environ.get("PG_BIN")
    exe = f"{name}.exe" if os.name == "nt" else name      # .exe is only used on Windows
    return str(Path(bin_dir) / exe) if bin_dir else name


def pg_env() -> dict:
    env = os.environ.copy()
    env["PGPASSWORD"] = get_password()
    return env


def conn_args(database: str) -> list[str]:
    s = get_settings()
    return ["-h", s["host"], "-p", str(s["port"]), "-U", s["user"], "-d", database]


def backup():
    BACKUP_DIR.mkdir(exist_ok=True)
    target = BACKUP_DIR / f"library_dw_{datetime.now():%Y%m%d_%H%M%S}.backup"
    subprocess.run([tool("pg_dump"), *conn_args(get_settings()["database"]),
                    "-F", "c", "-f", str(target)], check=True, env=pg_env())
    print(f"Backup written: {target}")
    verify(target)


def verify(path: Path):
    """Restore into a drill database, count rows, then drop the drill database."""
    admin = get_engine(database="postgres", autocommit=True)
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {DRILL_DB}"))
        conn.execute(text(f"CREATE DATABASE {DRILL_DB}"))
    result = subprocess.run([tool("pg_restore"), *conn_args(DRILL_DB), "--no-owner", str(path)],
                            env=pg_env(), capture_output=True, text=True)
    if result.returncode not in (0, 1):   # pg_restore returns 1 for harmless warnings
        raise SystemExit(f"pg_restore failed:\n{result.stderr}")

    drill = get_engine(database=DRILL_DB)
    with drill.connect() as conn:
        counts = {t: conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar() for t in TABLES}
    drill.dispose()
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {DRILL_DB}"))
    admin.dispose()

    print("Restore check: OK")
    for table, n in counts.items():
        print(f"  {table:<20} {n:>8} rows")


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("backup", "restore"):
        raise SystemExit(__doc__)
    if sys.argv[1] == "backup":
        backup()
    else:
        if len(sys.argv) < 3:
            raise SystemExit("Provide the backup file path.")
        verify(Path(sys.argv[2]))
