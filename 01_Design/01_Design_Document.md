# University Library Analytics: Design Document

## 1. Architecture
Three-tier design: **Source layer** (3 legacy systems) → **Staging layer** (`stg_*` raw text copies, `etl_error_log`) → **Warehouse layer** (star schema: `fact_library_usage` plus dimensions) → **Presentation layer** (SQL queries, Excel results, HTML dashboards).

**Approach:** Kimball (bottom-up). Business processes are modelled first (library usage events), with conformed dimensions reused across all three sources.

## 2. Schema choice: Star
A single fact table at the grain of *one source event* (one loan, one download record, one room booking). A star schema was chosen over snowflake because:
- Queries are mostly aggregations by department, time, patron type, or resource. A star needs fewer joins, so it is simpler for the Analytics lead and faster for dashboards.
- Department names are short. Normalising them into a snowflake (faculty → department) would add tables with little storage benefit. The faculty value is kept as a column on `dim_department`.

A galaxy schema was rejected: the three sources share the same dimensions, so one fact table with an `activity_type` column handles all three without duplicated dimensions.

## 3. Dimensions
| Dimension | Purpose | Key decisions |
|---|---|---|
| dim_date | Drill-down / roll-up (year, quarter, month, week, day) | Pre-generated 2023–2026, `date_key = YYYYMMDD` |
| dim_department | Standardised academic units | One row per canonical code (CS, ENG, BUS, ART, MED, UNK) |
| dim_patron | Who used the service | Pseudonymised key; masked display ID; anonymous downloaders get a type+dept key |
| dim_resource | What was used | ISBN for books, resource type for digital, purpose for rooms |
| dim_room | Study rooms | Standard format `R101` |
| dim_time_slot | Time blocks | Morning / Afternoon / Evening / Unspecified |

## 4. Fact table `fact_library_usage`
Grain: one source event. Foreign keys to all dimensions. Measures: `quantity` (additive), `loan_days` (non-additive average), `reading_minutes`, `booking_hours`. `UNIQUE(source_system, source_record_id)` makes incremental loads idempotent.

## 5. Privacy and security decisions
- Raw `StudentID` never enters the warehouse. `dim_patron.patron_code` is a one-way SHA-256 pseudonym.
- `masked_student_id` shows only the last three digits (`STU-****-001`).
- Staging tables hold raw IDs, so only the admin role may read them (see `07_Security_Documentation/rbac_policy.sql`).

## 6. Answers to the design questions
- **Dates across systems:** one `dim_date` shared by every fact; the ETL parses five formats to ISO 8601.
- **Single vs multiple fact tables:** one fact table. Multiple tables would need to be combined for cross-service questions such as "peak usage across all services".
- **Correlation limit:** digital downloads have no student ID, so per-student correlation covers only loans and room bookings.

## 7. Scalability
Indexes on date, department, resource, and activity/date combinations. Moving from SQLite to MySQL or PostgreSQL requires only changing the connection layer and minor DDL syntax (see README, section 10). Partitioning `fact_library_usage` by year is the next step at larger volumes.
