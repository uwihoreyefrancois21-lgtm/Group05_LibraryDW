-- 02: Staging area (raw text copies of each source). Recreated on every run.
DROP TABLE IF EXISTS stg_book_transactions;
CREATE TABLE stg_book_transactions (
    "TransactionID" TEXT, "StudentID" TEXT, "BookISBN" TEXT, "CheckoutDate" TEXT,
    "ReturnDate" TEXT, "Department" TEXT, "BookCategory" TEXT,
    load_ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

DROP TABLE IF EXISTS stg_digital_usage;
CREATE TABLE stg_digital_usage (
    "Date" TEXT, "UserType" TEXT, "ResourceType" TEXT, "Faculty" TEXT,
    "DownloadCount" TEXT, "Duration_Minutes" TEXT,
    load_ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

DROP TABLE IF EXISTS stg_room_bookings;
CREATE TABLE stg_room_bookings (
    "BookingID" TEXT, "RoomNumber" TEXT, "BookingDate" TEXT, "TimeSlot" TEXT,
    "StudentID" TEXT, "DurationHours" TEXT, "Purpose" TEXT,
    load_ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

DROP TABLE IF EXISTS stg_student_master;
CREATE TABLE stg_student_master (
    "StudentID" TEXT, "Department" TEXT, "AcademicLevel" TEXT,
    load_ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Every rejected or flagged record is logged here for review.
CREATE TABLE IF NOT EXISTS etl_error_log (
    log_id        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_table  TEXT NOT NULL,
    source_record TEXT,
    reason        TEXT NOT NULL,
    logged_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
