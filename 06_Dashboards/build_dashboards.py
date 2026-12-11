#!/usr/bin/env python3
"""Build three interactive HTML dashboards from the warehouse.
Each file is self-contained (Plotly JS embedded), so it opens offline in any browser.

Run:  python 06_Dashboards/build_dashboards.py
Output: executive_dashboard.html, department_dashboard.html, operational_dashboard.html
"""
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.io as pio

# Charts render on a white canvas with dark text so every label stays readable.
pio.templates.default = "plotly_white"

HERE = Path(__file__).resolve().parent
import sys
sys.path.insert(0, str(HERE.parent))
from db_config import get_engine  # noqa: E402
DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
SLOT_ORDER = ["Morning", "Afternoon", "Evening"]
# One fixed color per service so the same activity keeps the same color in every chart.
ACTIVITY_COLORS = {
    "Book Loan": "#1D4ED8",         # blue
    "Digital Download": "#059669",  # green
    "Room Booking": "#EA580C",      # orange
}


def read(conn, sql: str) -> pd.DataFrame:
    return pd.read_sql_query(sql, conn)


def kpi_cards(items) -> str:
    cards = "".join(
        f'<div class="kpi"><div class="v">{value}</div><div class="l">{label}</div></div>'
        for label, value in items)
    return f'<div class="kpis">{cards}</div>'


def page(title: str, parts: list, filename: str):
    body, plotly_js_included = [], False
    for part in parts:
        if isinstance(part, str):
            body.append(part)
        else:
            body.append(part.to_html(full_html=False, include_plotlyjs=not plotly_js_included))
            plotly_js_included = True
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>{title}</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ font-family: 'Inter', 'Segoe UI', system-ui, -apple-system, Arial, sans-serif;
         background: #F1F5F9; color: #0F172A; margin: 0; padding: 32px 40px 48px; }}
  h1 {{ font-weight: 700; font-size: 26px; letter-spacing: -0.01em; margin: 0 0 4px; }}
  .subtitle {{ color: #475569; font-size: 14px; margin: 0 0 24px; }}
  .kpis {{ display: flex; gap: 16px; flex-wrap: wrap; margin: 16px 0 28px; }}
  .kpi {{ flex: 1; min-width: 190px; padding: 18px 20px; background: #fff;
         border: 1px solid #E2E8F0; border-left: 4px solid #1D4ED8; border-radius: 10px;
         box-shadow: 0 1px 3px rgba(15, 23, 42, 0.08); }}
  .kpi .v {{ font-size: 28px; font-weight: 700; color: #0F172A; }}
  .kpi .l {{ font-size: 13px; color: #475569; margin-top: 4px; }}
  .note {{ font-size: 13px; color: #475569; margin-top: 28px;
          border-top: 1px solid #E2E8F0; padding-top: 12px; }}
</style></head>
<body><h1>{title}</h1>
<p class="subtitle">University Library Analytics · data warehouse report</p>
{''.join(body)}
<p class="note">Source: University Library Analytics warehouse (PostgreSQL library_dw). Dashboard built {datetime.now():%Y-%m-%d %H:%M}.</p>
</body></html>"""
    (HERE / filename).write_text(html, encoding="utf-8")
    print(f"  wrote {HERE / filename}")


def executive(conn):
    k = read(conn, """
        SELECT SUM(CASE WHEN activity_type = 'Book Loan' THEN 1 ELSE 0 END)           AS loans,
               SUM(CASE WHEN activity_type = 'Digital Download' THEN quantity ELSE 0 END) AS downloads,
               SUM(CASE WHEN activity_type = 'Room Booking' THEN 1 ELSE 0 END)        AS bookings,
               ROUND(AVG(loan_days), 1)                                               AS avg_loan_days
        FROM fact_library_usage""").iloc[0]
    trend = read(conn, """
        SELECT d.year || '-' || LPAD(d.month::text, 2, '0') AS month, f.activity_type,
               COUNT(*) AS volume
        FROM fact_library_usage f JOIN dim_date d ON d.date_key = f.date_key
        GROUP BY d.year, d.month, f.activity_type ORDER BY d.year, d.month""")
    mix = trend.groupby("activity_type", as_index=False)["volume"].sum()

    parts = [
        kpi_cards([
            ("Physical loans", f"{int(k.loans):,}"),
            ("Digital downloads", f"{int(k.downloads):,}"),
            ("Study room bookings", f"{int(k.bookings):,}"),
            ("Average loan (days)", f"{k.avg_loan_days}"),
        ]),
        px.line(trend, x="month", y="volume", color="activity_type",
                color_discrete_map=ACTIVITY_COLORS, markers=True,
                title="Monthly activity by service (events)"),
        px.pie(mix, names="activity_type", values="volume", hole=0.4,
               color="activity_type", color_discrete_map=ACTIVITY_COLORS,
               title="Share of library activity (events)"),
    ]
    page("Executive Dashboard: Library Usage", parts, "executive_dashboard.html")


def department(conn):
    by_dept = read(conn, """
        SELECT dp.department_name, f.activity_type, SUM(f.quantity) AS volume
        FROM fact_library_usage f JOIN dim_department dp ON dp.department_key = f.department_key
        GROUP BY dp.department_name, f.activity_type ORDER BY volume DESC""")
    loan_len = read(conn, """
        SELECT dp.department_name, ROUND(AVG(f.loan_days), 2) AS avg_loan_days
        FROM fact_library_usage f JOIN dim_department dp ON dp.department_key = f.department_key
        WHERE f.activity_type = 'Book Loan' AND f.is_returned = 1
        GROUP BY dp.department_name ORDER BY avg_loan_days DESC""")
    patron = read(conn, """
        SELECT p.patron_type, SUM(f.quantity) AS volume
        FROM fact_library_usage f JOIN dim_patron p ON p.patron_key = f.patron_key
        GROUP BY p.patron_type ORDER BY volume DESC""")

    parts = [
        px.bar(by_dept, x="department_name", y="volume", color="activity_type",
               color_discrete_map=ACTIVITY_COLORS,
               title="Library usage by academic department"),
        px.bar(loan_len, x="department_name", y="avg_loan_days",
               title="Average loan length by department (days, returned loans)"),
        px.bar(patron, x="patron_type", y="volume", title="Usage by patron type"),
    ]
    page("Department Dashboard: Usage by Academic Unit", parts, "department_dashboard.html")


def operational(conn):
    heat = read(conn, """
        SELECT d.day_of_week, t.slot_name, COUNT(*) AS bookings
        FROM fact_library_usage f
        JOIN dim_date d      ON d.date_key = f.date_key
        JOIN dim_time_slot t ON t.time_slot_key = f.time_slot_key
        WHERE f.activity_type = 'Room Booking'
        GROUP BY d.day_of_week, t.slot_name""")
    pivot = (heat.pivot_table(index="day_of_week", columns="slot_name", values="bookings", fill_value=0)
             .reindex(index=DAY_ORDER, columns=SLOT_ORDER).fillna(0))

    daily = read(conn, """
        SELECT d.full_date AS day, COUNT(*) AS bookings
        FROM fact_library_usage f JOIN dim_date d ON d.date_key = f.date_key
        WHERE f.activity_type = 'Room Booking' GROUP BY d.full_date ORDER BY d.full_date""")
    daily["rolling_7_day_avg"] = daily["bookings"].rolling(7, min_periods=1).mean().round(1)

    rooms = read(conn, """
        SELECT rm.room_number, COUNT(*) AS bookings
        FROM fact_library_usage f JOIN dim_room rm ON rm.room_key = f.room_key
        WHERE f.activity_type = 'Room Booking' GROUP BY rm.room_number ORDER BY bookings DESC""")

    parts = [
        px.imshow(pivot, text_auto=True, aspect="auto",
                  labels=dict(x="Time slot", y="Day of week", color="Bookings"),
                  title="Study room bookings: day of week x time slot (peak times)"),
        px.line(daily, x="day", y=["bookings", "rolling_7_day_avg"],
                title="Daily study room bookings with 7-day average"),
        px.bar(rooms, x="room_number", y="bookings", title="Study room popularity"),
    ]
    page("Operational Dashboard: Daily Room Metrics", parts, "operational_dashboard.html")


def main():
    conn = get_engine()
    print("Building dashboards...")
    executive(conn)
    department(conn)
    operational(conn)
    conn.dispose()
    print("Open the .html files in any browser.")


if __name__ == "__main__":
    main()
