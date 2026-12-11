#!/usr/bin/env python3
"""Run every named query in business_queries.sql (PostgreSQL), print results,
save Excel output, write an audit trail, and compute the bonus correlation.

Run:  python 05_Analytics_Package/run_analytics.py [your_name]
"""
import getpass
import re
import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import text

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from db_config import get_engine  # noqa: E402

QUERIES = HERE / "business_queries.sql"
OUT = HERE / "query_results.xlsx"


def load_queries() -> dict[str, str]:
    parts = re.split(r"^-- name:\s*", QUERIES.read_text(encoding="utf-8"), flags=re.M)[1:]
    queries = {}
    for part in parts:
        name, _, body = part.partition("\n")
        queries[name.strip()] = body.strip()
    return queries


def main():
    user = sys.argv[1] if len(sys.argv) > 1 else getpass.getuser()
    engine = get_engine()
    results = {}
    with engine.begin() as conn:
        for name, sql in load_queries().items():
            df = pd.read_sql_query(sql, conn)
            results[name] = df
            conn.execute(text("INSERT INTO audit_log (user_name, action, object_name, details) "
                              "VALUES (:u, 'QUERY', :o, :d)"),
                         {"u": user, "o": name, "d": f"{len(df)} rows returned"})
            print(f"\n=== {name}  ({len(df)} rows) ===")
            print(df.head(12).to_string(index=False))

    with pd.ExcelWriter(OUT) as xw:
        for name, df in results.items():
            df.to_excel(xw, sheet_name=name[:31], index=False)
    print(f"\nResults saved to {OUT}")

    corr_df = results["q15_patron_loans_vs_rooms"]
    r = corr_df["loans"].corr(corr_df["room_bookings"])
    print(f"\nBonus: Pearson correlation between loans and room bookings per student = {r:.3f}")
    print("Note: downloads are anonymous in the source data, so per-student correlation with")
    print("downloads cannot be measured. This is a documented limitation.")
    engine.dispose()


if __name__ == "__main__":
    main()
