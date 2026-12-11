-- 04: Fact table (grain = one source event) and audit trail (PostgreSQL).
CREATE TABLE IF NOT EXISTS fact_library_usage (
    usage_id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_system     TEXT NOT NULL,              -- BOOK_LENDING | DIGITAL | ROOM_BOOKING
    source_record_id  TEXT NOT NULL,
    date_key          INTEGER NOT NULL REFERENCES dim_date(date_key),
    department_key    INTEGER NOT NULL REFERENCES dim_department(department_key),
    patron_key        INTEGER NOT NULL REFERENCES dim_patron(patron_key),
    resource_key      INTEGER NOT NULL REFERENCES dim_resource(resource_key),
    room_key          INTEGER REFERENCES dim_room(room_key),
    time_slot_key     INTEGER NOT NULL REFERENCES dim_time_slot(time_slot_key),
    activity_type     TEXT NOT NULL,              -- Book Loan | Digital Download | Room Booking
    quantity          INTEGER NOT NULL DEFAULT 1, -- loans=1, downloads=DownloadCount, bookings=1
    loan_days         INTEGER,                    -- measure: loan length (NULL if not returned)
    reading_minutes   INTEGER,                    -- measure: digital reading time (NULL if missing)
    booking_hours     NUMERIC(6,2),               -- measure: room booking length
    is_returned       INTEGER,                    -- 1/0 for loans, NULL otherwise
    UNIQUE (source_system, source_record_id)      -- idempotent incremental loads
);

CREATE TABLE IF NOT EXISTS audit_log (
    audit_id     INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_name    TEXT NOT NULL,
    action       TEXT NOT NULL,
    object_name  TEXT NOT NULL,
    details      TEXT,
    accessed_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
