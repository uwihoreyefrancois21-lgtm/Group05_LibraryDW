-- 03: Dimension tables (star schema, PostgreSQL).
CREATE TABLE IF NOT EXISTS dim_date (
    date_key          INTEGER PRIMARY KEY,        -- YYYYMMDD
    full_date         TEXT NOT NULL UNIQUE,       -- ISO 8601
    year              INTEGER NOT NULL,
    quarter           INTEGER NOT NULL,
    month             INTEGER NOT NULL,
    month_name        TEXT NOT NULL,
    week_of_year      INTEGER NOT NULL,
    day_of_week       TEXT NOT NULL,
    day_of_week_num   INTEGER NOT NULL,           -- 1 = Monday ... 7 = Sunday
    is_weekend        INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_department (
    department_key    INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    department_code   TEXT NOT NULL UNIQUE,       -- CS, ENG, BUS, ART, MED, UNK
    department_name   TEXT NOT NULL,
    faculty           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_patron (
    patron_key          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    patron_code         TEXT NOT NULL UNIQUE,     -- pseudonym (SHA-256) or ANON|type|dept
    patron_type         TEXT NOT NULL,            -- Undergraduate, Graduate, Faculty, Staff, Walk-in, Unknown
    masked_student_id   TEXT NOT NULL             -- display-safe, e.g. STU-****-001
);

CREATE TABLE IF NOT EXISTS dim_resource (
    resource_key        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    resource_code       TEXT NOT NULL UNIQUE,     -- ISBN, DIG|<type>, ROOM|<purpose>
    resource_type       TEXT NOT NULL,            -- Physical Book, E-book, Journal, Article, Study Room
    resource_category   TEXT NOT NULL             -- book category, 'Digital', or room purpose
);

CREATE TABLE IF NOT EXISTS dim_room (
    room_key            INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room_number         TEXT NOT NULL UNIQUE      -- standard format R101
);

CREATE TABLE IF NOT EXISTS dim_time_slot (
    time_slot_key       INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slot_name           TEXT NOT NULL UNIQUE,
    start_time          TEXT,
    end_time            TEXT
);

INSERT INTO dim_time_slot (slot_name, start_time, end_time) VALUES
    ('Unspecified', NULL, NULL),
    ('Morning', '08:00', '12:00'),
    ('Afternoon', '12:00', '17:00'),
    ('Evening', '17:00', '21:00')
ON CONFLICT DO NOTHING;
