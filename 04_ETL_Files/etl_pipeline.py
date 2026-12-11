#!/usr/bin/env python3
"""
ETL pipeline for the University Library Analytics warehouse.

EXTRACT    read the three legacy sources plus the student master file
STAGE      store raw, untouched text in stg_* tables (audit trail)
TRANSFORM  standardise departments, dates, rooms, time slots and resource
           types; remove duplicates; handle missing values; validate
LOAD       populate dimension tables first, then the fact table
           (incremental by default: re-running never duplicates facts)

Run:   python 04_ETL_Files/etl_pipeline.py          # incremental (PostgreSQL)
       python 04_ETL_Files/etl_pipeline.py --full   # empty fact table first, then reload
"""
from __future__ import annotations

import hashlib
import logging
import re
import sys
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "09_Source_Data"

sys.path.insert(0, str(ROOT))
from db_config import get_engine, run_sql_file  # noqa: E402
DDL = ROOT / "03_Database_Files"
ETL_DIR = ROOT / "04_ETL_Files"
ERROR_LOG = ETL_DIR / "error_log_sample.txt"
DQ_REPORT = ETL_DIR / "data_quality_report.csv"
SECURE_VIEWS = ROOT / "07_Security_Documentation" / "secure_views.sql"

DDL_FILES = [
    "01_create_database.sql",
    "02_create_staging_tables.sql",
    "03_create_dimension_tables.sql",
    "04_create_fact_tables.sql",
    "05_create_indexes.sql",
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")
log = logging.getLogger("etl")

# ---------------------------------------------------------------- cleansing rules
DATE_FORMATS = ["%Y-%m-%d", "%Y-%d-%m", "%m/%d/%Y", "%b %d, %Y", "%d-%b-%Y"]

DEPT_ALIASES = {
    "CS": "CS", "COMPUTER SCIENCE": "CS", "COMPSCI": "CS",
    "ENG": "ENG", "ENGINEERING": "ENG", "ENGR": "ENG",
    "BUS": "BUS", "BUSINESS": "BUS", "BUSINESS ADMIN": "BUS",
    "ART": "ART", "ARTS": "ART", "HUMANITIES": "ART",
    "MED": "MED", "MEDICINE": "MED", "MED.": "MED",
}
DEPT_NAMES = {"CS": "Computer Science", "ENG": "Engineering", "BUS": "Business",
              "ART": "Arts & Humanities", "MED": "Medicine", "UNK": "Unknown"}
DEPT_FACULTY = {"CS": "Science & Technology", "ENG": "Science & Technology",
                "BUS": "Business", "ART": "Arts & Humanities", "MED": "Health Sciences",
                "UNK": "Unknown"}
PATRON_ALIASES = {"STUDENT": "Undergraduate", "GRAD STUDENT": "Graduate",
                  "UNDERGRADUATE": "Undergraduate", "GRADUATE": "Graduate",
                  "FACULTY": "Faculty", "STAFF": "Staff"}
RESOURCE_ALIASES = {"E-BOOK": "E-book", "EBOOK": "E-book", "JOURNAL": "Journal", "ARTICLE": "Article"}

FACT_COLS = ["source_system", "source_record_id", "activity_date", "activity_type", "dept",
             "patron_code", "patron_type", "masked_id", "resource_code", "resource_type",
             "resource_category", "room_number", "time_slot", "quantity", "loan_days",
             "reading_minutes", "booking_hours", "is_returned"]


# ---------------------------------------------------------------- helpers
def is_blank(v) -> bool:
    return v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() in ("", "nan", "NULL")


def parse_date(value) -> str | None:
    """Return ISO 8601 (YYYY-MM-DD), or None if no known format matches."""
    if is_blank(value):
        return None
    text = str(value).strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def clean_dept(value) -> str | None:
    if is_blank(value):
        return None
    return DEPT_ALIASES.get(str(value).strip().upper())


def clean_room(value) -> str | None:
    """'R-101', 'Room101', 'r101' -> 'R101'."""
    if is_blank(value):
        return None
    digits = re.sub(r"\D", "", str(value))
    return f"R{digits}" if digits else None


def clean_time_slot(value) -> str:
    """Map any legacy slot text to a standard block. Unknown text -> 'Unspecified'."""
    if is_blank(value):
        return "Unspecified"
    text = str(value).strip().upper()
    if text in ("MORNING", "AM"):
        return "Morning"
    if text in ("AFTERNOON", "PM"):
        return "Afternoon"
    if text == "EVENING":
        return "Evening"
    m = re.match(r"(\d{1,2})\s*(AM|PM)", text)          # '8AM-10AM', '2PM-4PM'
    if m:
        hour = int(m.group(1)) % 12 + (12 if m.group(2) == "PM" else 0)
        return "Morning" if hour < 12 else "Afternoon" if hour < 17 else "Evening"
    return "Unspecified"


def to_number(value) -> float | None:
    """Handles text with thousands separators, e.g. '1,250' -> 1250.0."""
    if is_blank(value):
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except ValueError:
        return None


def pseudonymise(student_id: str) -> str:
    """One-way key: the raw StudentID never enters the warehouse."""
    return "P" + hashlib.sha256(student_id.encode("utf-8")).hexdigest()[:12]


def mask_student_id(student_id: str) -> str:
    return f"STU-****-{student_id[-3:]}"


def py(v):
    """Convert pandas/numpy values to plain Python values the database can store (NaN -> NULL)."""
    if v is None:
        return None
    if not isinstance(v, str) and pd.isna(v):
        return None
    return v.item() if hasattr(v, "item") else v


class Quality:
    """Collects data-quality metrics and rejected/flagged records."""

    def __init__(self):
        self.metrics: dict[str, int] = {}
        self.errors: list[tuple[str, str, str]] = []

    def count(self, metric: str, n: int = 1):
        self.metrics[metric] = self.metrics.get(metric, 0) + n

    def reject(self, source: str, record_id, reason: str):
        self.errors.append((source, str(record_id), reason))
        self.count(f"{source}_rejected")


def std_date(value, dq: Quality, source: str) -> str | None:
    iso = parse_date(value)
    if iso is not None and str(value).strip() != iso:
        dq.count(f"{source}_dates_reformatted")
    return iso


def record(**kwargs) -> dict:
    row = dict.fromkeys(FACT_COLS)
    row.update(kwargs)
    return row


def build_student_lookup(raw: pd.DataFrame) -> dict:
    lookup = {}
    for r in raw.itertuples(index=False):
        lookup[str(r.StudentID).strip()] = {
            "dept": clean_dept(r.Department) or "UNK",
            "level": PATRON_ALIASES.get(str(r.AcademicLevel).strip().upper(), "Unknown"),
        }
    return lookup


def patron_for(student_id: str | None, students: dict) -> dict:
    if student_id is None:
        return {"code": "UNKNOWN", "type": "Walk-in", "masked": "UNKNOWN", "dept": None}
    master = students.get(student_id)
    return {"code": pseudonymise(student_id),
            "type": master["level"] if master else "Unknown",
            "masked": mask_student_id(student_id),
            "dept": master["dept"] if master else None}


# ---------------------------------------------------------------- transforms
def transform_books(raw: pd.DataFrame, students: dict, dq: Quality) -> list[dict]:
    dq.metrics["book_rows_extracted"] = len(raw)
    deduped = raw.drop_duplicates(subset=["TransactionID"], keep="first")
    dq.count("book_exact_duplicates_removed", len(raw) - len(deduped))
    out = []
    for r in deduped.itertuples(index=False):
        tid = r.TransactionID
        checkout = std_date(r.CheckoutDate, dq, "book")
        if checkout is None:
            dq.reject("book_transactions", tid, f"unparseable CheckoutDate '{r.CheckoutDate}'")
            continue

        sid = None if is_blank(r.StudentID) else str(r.StudentID).strip()
        patron = patron_for(sid, students)
        dept = patron["dept"] or clean_dept(r.Department) or "UNK"
        if is_blank(r.Department) and patron["dept"]:
            dq.count("book_department_filled_from_master")
        if dept == "UNK":
            dq.count("book_department_unknown")

        loan_days, is_returned = None, 0
        if not is_blank(r.ReturnDate):
            returned = std_date(r.ReturnDate, dq, "book")
            if returned is None:
                dq.errors.append(("book_transactions", str(tid), f"unparseable ReturnDate '{r.ReturnDate}'; kept as not returned"))
            else:
                days = (date.fromisoformat(returned) - date.fromisoformat(checkout)).days
                if days < 0:
                    dq.errors.append(("book_transactions", str(tid), "ReturnDate earlier than CheckoutDate; kept as not returned"))
                    dq.count("book_return_before_checkout")
                else:
                    loan_days, is_returned = days, 1
        if is_returned == 0:
            dq.count("book_not_yet_returned")

        out.append(record(
            source_system="BOOK_LENDING", source_record_id=str(tid), activity_date=checkout,
            activity_type="Book Loan", dept=dept,
            patron_code=patron["code"], patron_type=patron["type"], masked_id=patron["masked"],
            resource_code=str(r.BookISBN).strip(), resource_type="Physical Book",
            resource_category="Uncategorised" if is_blank(r.BookCategory) else str(r.BookCategory).strip(),
            time_slot="Unspecified", quantity=1, loan_days=loan_days, is_returned=is_returned))
    return out


def transform_digital(raw: pd.DataFrame, dq: Quality) -> list[dict]:
    dq.metrics["digital_rows_extracted"] = len(raw)
    out = []
    for idx, r in raw.iterrows():
        rec_id = f"DL-R{idx + 2}"                       # Excel row number (header = row 1)
        day = std_date(r["Date"], dq, "digital")
        if day is None:
            dq.reject("digital_usage", rec_id, f"unparseable Date '{r['Date']}'")
            continue
        count = to_number(r["DownloadCount"])
        if count is None:
            dq.reject("digital_usage", rec_id, f"non-numeric DownloadCount '{r['DownloadCount']}'")
            continue
        if isinstance(r["DownloadCount"], str) and "," in r["DownloadCount"]:
            dq.count("digital_download_count_comma_removed")

        dept = clean_dept(r["Faculty"])
        if dept is None:
            dq.count("digital_faculty_unknown")
            dept = "UNK"

        ptype = PATRON_ALIASES.get(str(r["UserType"]).strip().upper(), "Unknown")
        raw_rtype = str(r["ResourceType"]).strip()
        rtype = RESOURCE_ALIASES.get(raw_rtype.upper(), "Other")
        if raw_rtype.upper() in RESOURCE_ALIASES and raw_rtype != rtype:
            dq.count("digital_resource_type_recased")

        minutes = to_number(r["Duration_Minutes"])
        if minutes is None:
            dq.count("digital_duration_missing")

        out.append(record(
            source_system="DIGITAL", source_record_id=rec_id, activity_date=day,
            activity_type="Digital Download", dept=dept,
            patron_code=f"ANON|{ptype}|{dept}", patron_type=ptype, masked_id="ANONYMOUS",
            resource_code=f"DIG|{rtype}", resource_type=rtype, resource_category="Digital",
            time_slot="Unspecified", quantity=int(count),
            reading_minutes=int(minutes) if minutes is not None else None))
    return out


def transform_rooms(raw: pd.DataFrame, students: dict, dq: Quality) -> list[dict]:
    dq.metrics["room_rows_extracted"] = len(raw)
    deduped = raw.drop_duplicates(subset=["BookingID"], keep="first")
    dq.count("room_duplicates_removed", len(raw) - len(deduped))
    out = []
    for r in deduped.itertuples(index=False):
        bid = str(r.BookingID)
        day = std_date(r.BookingDate, dq, "room")
        if day is None:
            dq.reject("room_bookings", bid, f"unparseable BookingDate '{r.BookingDate}'")
            continue
        room = clean_room(r.RoomNumber)
        if room is None:
            dq.reject("room_bookings", bid, "missing room number")
            continue
        if room != str(r.RoomNumber).strip():
            dq.count("room_number_standardised")
        hours = to_number(r.DurationHours)
        if hours is None:
            dq.reject("room_bookings", bid, f"invalid DurationHours '{r.DurationHours}'")
            continue
        slot = clean_time_slot(r.TimeSlot)
        if slot == "Unspecified":
            dq.count("room_time_slot_unspecified")

        sid = None if is_blank(r.StudentID) else str(r.StudentID).strip()
        if sid is None:
            dq.count("room_walk_in_no_student_id")
        patron = patron_for(sid, students)

        out.append(record(
            source_system="ROOM_BOOKING", source_record_id=bid, activity_date=day,
            activity_type="Room Booking", dept=patron["dept"] or "UNK",
            patron_code=patron["code"], patron_type=patron["type"], masked_id=patron["masked"],
            resource_code=f"ROOM|{str(r.Purpose).strip()}", resource_type="Study Room",
            resource_category=str(r.Purpose).strip(),
            room_number=room, time_slot=slot, quantity=1, booking_hours=hours))
    return out


# ---------------------------------------------------------------- load helpers
def insert_ignore(conn, table: str, columns: list[str], rows) -> int:
    """Insert rows, silently skipping any that already exist (unique keys)."""
    if not rows:
        return 0
    names = [f"p{i}" for i in range(len(columns))]
    sql = (f"INSERT INTO {table} ({', '.join(columns)}) "
           f"VALUES ({', '.join(':' + n for n in names)}) ON CONFLICT DO NOTHING")
    params = [{n: py(v) for n, v in zip(names, row)} for row in rows]
    return conn.execute(text(sql), params).rowcount


def seed_dates(conn):
    cols = ["date_key", "full_date", "year", "quarter", "month", "month_name", "week_of_year",
            "day_of_week", "day_of_week_num", "is_weekend"]
    rows = []
    for d in pd.date_range("2023-01-01", "2026-12-31", freq="D"):
        rows.append((int(d.strftime("%Y%m%d")), d.strftime("%Y-%m-%d"), d.year,
                     (d.month - 1) // 3 + 1, d.month, d.strftime("%B"),
                     int(d.isocalendar()[1]), d.strftime("%A"), d.isoweekday(),
                     int(d.isoweekday() >= 6)))
    insert_ignore(conn, "dim_date", cols, rows)


def load_dimensions(conn, fact: pd.DataFrame):
    seed_dates(conn)
    insert_ignore(conn, "dim_department", ["department_code", "department_name", "faculty"],
                  [(c, DEPT_NAMES[c], DEPT_FACULTY[c]) for c in sorted(set(fact["dept"]))])
    patrons = fact.drop_duplicates("patron_code")[["patron_code", "patron_type", "masked_id"]].values.tolist()
    insert_ignore(conn, "dim_patron", ["patron_code", "patron_type", "masked_student_id"], patrons)
    resources = fact.drop_duplicates("resource_code")[
        ["resource_code", "resource_type", "resource_category"]].values.tolist()
    insert_ignore(conn, "dim_resource", ["resource_code", "resource_type", "resource_category"], resources)
    rooms = [(r,) for r in fact["room_number"].dropna().unique()]
    insert_ignore(conn, "dim_room", ["room_number"], rooms)


def keymap(conn, table: str, natural: str, surrogate: str) -> dict:
    return dict(conn.execute(text(f"SELECT {natural}, {surrogate} FROM {table}")).fetchall())


def load_fact(conn, fact: pd.DataFrame) -> int:
    dept_k = keymap(conn, "dim_department", "department_code", "department_key")
    patron_k = keymap(conn, "dim_patron", "patron_code", "patron_key")
    resource_k = keymap(conn, "dim_resource", "resource_code", "resource_key")
    room_k = keymap(conn, "dim_room", "room_number", "room_key")
    slot_k = keymap(conn, "dim_time_slot", "slot_name", "time_slot_key")

    rows = []
    for r in fact.itertuples(index=False):
        rows.append((
            r.source_system, r.source_record_id, int(r.activity_date.replace("-", "")),
            dept_k[r.dept], patron_k[r.patron_code], resource_k[r.resource_code],
            room_k.get(r.room_number) if isinstance(r.room_number, str) else None,
            slot_k[r.time_slot], r.activity_type, r.quantity, r.loan_days,
            r.reading_minutes, r.booking_hours, r.is_returned))
    cols = ["source_system", "source_record_id", "date_key", "department_key", "patron_key",
            "resource_key", "room_key", "time_slot_key", "activity_type", "quantity",
            "loan_days", "reading_minutes", "booking_hours", "is_returned"]
    return insert_ignore(conn, "fact_library_usage", cols, rows)


def fact_count(conn) -> int:
    return conn.execute(text("SELECT COUNT(*) FROM fact_library_usage")).scalar()


def validate(conn) -> dict:
    checks = {
        "fact_rows_in_warehouse": "SELECT COUNT(*) FROM fact_library_usage",
        "duplicate_source_records": ("SELECT COUNT(*) FROM (SELECT source_system, source_record_id "
                                     "FROM fact_library_usage GROUP BY 1, 2 HAVING COUNT(*) > 1) d"),
        "negative_loan_days": "SELECT COUNT(*) FROM fact_library_usage WHERE loan_days < 0",
        "orphan_date_keys": ("SELECT COUNT(*) FROM fact_library_usage f LEFT JOIN dim_date d "
                             "ON d.date_key = f.date_key WHERE d.date_key IS NULL"),
        "digital_downloads_total": ("SELECT COALESCE(SUM(quantity), 0) FROM fact_library_usage "
                                    "WHERE activity_type = 'Digital Download'"),
        "loans_not_yet_returned": ("SELECT COUNT(*) FROM fact_library_usage "
                                   "WHERE activity_type = 'Book Loan' AND is_returned = 0"),
    }
    return {name: conn.execute(text(sql)).scalar() for name, sql in checks.items()}


def write_reports(dq: Quality, checks: dict):
    ETL_DIR.mkdir(parents=True, exist_ok=True)
    with ERROR_LOG.open("w", encoding="utf-8") as fh:
        fh.write("source_table\trecord_id\treason\n")
        for source, record_id, reason in dq.errors:
            fh.write(f"{source}\t{record_id}\t{reason}\n")
    rows = [("cleansing", k, v) for k, v in sorted(dq.metrics.items())]
    rows += [("validation", k, v) for k, v in checks.items()]
    pd.DataFrame(rows, columns=["section", "metric", "value"]).to_csv(DQ_REPORT, index=False)


# ---------------------------------------------------------------- main
def main():
    full_reload = "--full" in sys.argv
    dq = Quality()

    log.info("1/4 EXTRACT source files")
    # Source 1: Book Lending System, a PostgreSQL database (library_lending)
    lending = get_engine(database="library_lending")
    books_raw = pd.read_sql("SELECT * FROM book_transactions", lending).fillna("").astype(str)
    lending.dispose()
    digital_raw = pd.read_excel(SRC / "digital_usage.xlsx", dtype=str, keep_default_na=False)
    rooms_raw = pd.read_csv(SRC / "room_bookings.csv", dtype=str, keep_default_na=False)
    students_raw = pd.read_csv(SRC / "student_master.csv", dtype=str, keep_default_na=False)

    engine = get_engine()
    for ddl in DDL_FILES:
        run_sql_file(engine, DDL / ddl)

    log.info("2/4 STAGE raw copies")
    for table, df in [("stg_book_transactions", books_raw),
                      ("stg_digital_usage", digital_raw),
                      ("stg_room_bookings", rooms_raw),
                      ("stg_student_master", students_raw)]:
        df.to_sql(table, engine, if_exists="append", index=False)

    log.info("3/4 TRANSFORM (clean, standardise, de-duplicate, validate)")
    students = build_student_lookup(students_raw)
    records = (transform_books(books_raw, students, dq)
               + transform_digital(digital_raw, dq)
               + transform_rooms(rooms_raw, students, dq))
    fact = pd.DataFrame(records, columns=FACT_COLS)
    log.info("   %s clean fact rows ready; %s records rejected", len(fact), len(dq.errors))

    log.info("4/4 LOAD dimensions, then fact table")
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM etl_error_log"))
        if dq.errors:
            conn.execute(text("INSERT INTO etl_error_log (source_table, source_record, reason) "
                              "VALUES (:s, :r, :m)"),
                         [{"s": s, "r": r, "m": m} for s, r, m in dq.errors])
        if full_reload:
            conn.execute(text("DELETE FROM fact_library_usage"))
            log.info("   --full: fact table emptied before reload")
        load_dimensions(conn, fact)
        before = fact_count(conn)
        load_fact(conn, fact)
        inserted = fact_count(conn) - before

    run_sql_file(engine, SECURE_VIEWS)
    with engine.connect() as conn:
        checks = validate(conn)
    if checks["duplicate_source_records"]:
        log.error("Validation failed: duplicate source records found")
    write_reports(dq, checks)
    engine.dispose()

    log.info("Inserted %s new fact rows (existing rows skipped)", inserted)
    log.info("Database: PostgreSQL library_dw")
    log.info("Error log: %s", ERROR_LOG)
    log.info("DQ report: %s", DQ_REPORT)
    print("\nValidation summary:")
    for name, value in checks.items():
        print(f"  {name:<28} {value}")


if __name__ == "__main__":
    main()
