#!/usr/bin/env python3
"""Generate messy source extracts that mimic the three legacy library systems.

Run:    python generate_source_data.py
Output: 09_Source_Data/book_transactions.csv   (Source 1, MySQL export)
        09_Source_Data/digital_usage.xlsx      (Source 2, Excel)
        09_Source_Data/room_bookings.csv       (Source 3, web app CSV export)
        09_Source_Data/student_master.csv      (lookup used to fix missing departments)
"""
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from sqlalchemy import text

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db_config import get_engine

random.seed(42)
OUT = Path(__file__).resolve().parent / "09_Source_Data"
OUT.mkdir(parents=True, exist_ok=True)

START, END = date(2024, 1, 1), date(2025, 12, 31)
SPAN = (END - START).days

# Canonical code -> spellings found in the legacy systems
DEPT_SPELLINGS = {
    "CS": ["CS", "Computer Science", "CompSci"],
    "ENG": ["ENG", "Engineering", "Engr"],
    "BUS": ["BUS", "Business", "Business Admin"],
    "ART": ["ART", "Arts", "Humanities"],
    "MED": ["MED", "Medicine", "Med"],
}
DEPT_WEIGHTS = [0.25, 0.25, 0.20, 0.15, 0.15]
CATEGORIES = ["Fiction", "Reference", "Textbook", "Science", "History"]
ROOMS = ["101", "102", "103", "104", "105", "201", "202", "203"]
SLOTS = ["Morning", "8AM-10AM", "AM", "Afternoon", "2PM-4PM", "PM", "Evening", "6PM-8PM"]
PURPOSES = ["Study", "Group Project", "Meeting"]


def rand_day():
    return START + timedelta(days=random.randint(0, SPAN))


def messy_date(d: date) -> str:
    """Write a date in one of the formats seen in the legacy systems."""
    r = random.random()
    if r < 0.60:
        return d.isoformat()                      # 2024-01-15
    if r < 0.75:
        return d.strftime("%m/%d/%Y")             # 01/15/2024
    if r < 0.85:
        return d.strftime("%b %d, %Y")            # Jan 15, 2024
    if r < 0.93:
        return d.strftime("%d-%b-%Y")             # 15-Jan-2024
    if d.day > 12:                                # 2024-15-01 (YYYY-DD-MM), only when unambiguous
        return f"{d.year}-{d.day:02d}-{d.month:02d}"
    return d.isoformat()


def build_students(n=300):
    students = []
    for i in range(1, n + 1):
        dept = random.choices(list(DEPT_SPELLINGS), DEPT_WEIGHTS)[0]
        level = "Undergraduate" if random.random() < 0.70 else "Graduate"
        students.append({"StudentID": f"STU-2024-{i:03d}", "dept": dept, "level": level})
    return students


def make_books(students, n=2000):
    isbns = [f"978-{random.randint(10**9, 10**10 - 1)}" for _ in range(80)]
    category_of = {isbn: random.choice(CATEGORIES) for isbn in isbns}
    weights = [1 / (i + 1) for i in range(len(isbns))]   # popular titles borrowed more often
    rows = []
    for tid in range(1, n + 1):
        s = random.choice(students)
        checkout = rand_day()
        returned = None
        if random.random() > 0.15:                       # ~15% not yet returned
            candidate = checkout + timedelta(days=random.randint(3, 30))
            if candidate <= END:
                returned = candidate
        isbn = random.choices(isbns, weights)[0]
        dept_label = random.choice(DEPT_SPELLINGS[s["dept"]]) if random.random() > 0.03 else ""
        rows.append({
            "TransactionID": 1000 + tid,
            "StudentID": s["StudentID"],
            "BookISBN": isbn,
            "CheckoutDate": messy_date(checkout),
            "ReturnDate": messy_date(returned) if returned else "",
            "Department": dept_label,
            "BookCategory": category_of[isbn],
        })
    return rows + random.sample(rows, 30)                # 30 exact duplicates (system errors)


def make_digital(n=1500):
    rtypes = ["E-book", "e-Book", "ebook", "Journal", "Journal", "Journal", "Article"]
    users = ["Student", "Grad Student", "Faculty", "Staff"]
    user_weights = [0.6, 0.2, 0.1, 0.1]
    all_faculty_spellings = sum(DEPT_SPELLINGS.values(), [])
    rows = []
    for _ in range(n):
        d = rand_day()
        count = random.randint(1, 25)
        if random.random() < 0.05:
            count = random.randint(1000, 3000)
        count_cell = f"{count:,}" if count >= 1000 else count   # text with commas, as seen in the wild
        missing_p = 0.40 if d.year == 2024 else 0.10            # legacy records lack duration
        duration = None if random.random() < missing_p else random.randint(10, 180)
        rows.append({
            "Date": messy_date(d),
            "UserType": random.choices(users, user_weights)[0],
            "ResourceType": random.choice(rtypes),
            "Faculty": random.choice(all_faculty_spellings),
            "DownloadCount": count_cell,
            "Duration_Minutes": duration,
        })
    return rows


def make_rooms(students, n=1000):
    rows = []
    for bid in range(5001, 5001 + n):
        number = random.choice(ROOMS)
        style = random.random()
        room = f"R{number}" if style < 0.5 else (f"R-{number}" if style < 0.8 else f"Room{number}")
        sid = None if random.random() < 0.08 else random.choice(students)["StudentID"]
        rows.append({
            "BookingID": bid,
            "RoomNumber": room,
            "BookingDate": messy_date(rand_day()),
            "TimeSlot": random.choice(SLOTS),
            "StudentID": sid,
            "DurationHours": random.choice([1.0, 1.5, 2.0, 3.0]),
            "Purpose": random.choice(PURPOSES),
        })
    return rows + random.sample(rows, 20)                # 20 duplicate system entries


LENDING_DB = "library_lending"


def load_lending_database(books: pd.DataFrame):
    """Source 1 is a PostgreSQL database (the Book Lending System). Create it if needed,
    then load the book transactions into it. Blank values are stored as NULL, as a real
    system would store them."""
    admin = get_engine(database="postgres", autocommit=True)
    with admin.connect() as conn:
        exists = conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"),
                              {"n": LENDING_DB}).scalar()
        if not exists:
            conn.execute(text(f"CREATE DATABASE {LENDING_DB}"))
    admin.dispose()

    lending = get_engine(database=LENDING_DB)
    books.replace("", None).to_sql("book_transactions", lending, if_exists="replace", index=False)
    lending.dispose()
    print(f"Loaded {len(books)} rows into PostgreSQL database '{LENDING_DB}', table book_transactions")


def main():
    students = build_students()
    books = make_books(students)
    digital = make_digital()
    rooms = make_rooms(students)

    # A few deliberately invalid records, so the ETL error log demonstrates rejection handling
    sid = students[0]["StudentID"]
    books += [{"TransactionID": 9000 + i, "StudentID": sid, "BookISBN": "978-0000000001",
               "CheckoutDate": "sometime in 2024", "ReturnDate": "", "Department": "CS",
               "BookCategory": "Fiction"} for i in range(1, 4)]
    digital += [{"Date": "01/15/2024", "UserType": "Student", "ResourceType": "Journal",
                 "Faculty": "ENG", "DownloadCount": "N/A", "Duration_Minutes": 30}]
    rooms += [{"BookingID": 9900 + i, "RoomNumber": "R101", "BookingDate": "2024-05-02",
               "TimeSlot": "Morning", "StudentID": sid, "DurationHours": "two hours",
               "Purpose": "Study"} for i in range(1, 3)]

    book_df = pd.DataFrame(books)
    book_df.to_csv(OUT / "book_transactions.csv", index=False)   # CSV copy of the same extract
    load_lending_database(book_df)
    pd.DataFrame(digital).to_excel(OUT / "digital_usage.xlsx", index=False, sheet_name="Usage")
    pd.DataFrame(rooms).to_csv(OUT / "room_bookings.csv", index=False)
    pd.DataFrame([{"StudentID": s["StudentID"], "Department": s["dept"], "AcademicLevel": s["level"]}
                  for s in students]).to_csv(OUT / "student_master.csv", index=False)

    print(f"book_transactions.csv : {len(books)} rows")
    print(f"digital_usage.xlsx    : {len(digital)} rows")
    print(f"room_bookings.csv     : {len(rooms)} rows")
    print(f"student_master.csv    : {len(students)} rows")
    print(f"Written to {OUT}")


if __name__ == "__main__":
    main()
    
    
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))