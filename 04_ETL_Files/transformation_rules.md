# Data Cleansing and Transformation Rules

| # | Source | Issue (from the brief) | Rule applied | Metric in data_quality_report.csv |
|---|---|---|---|---|
| 1 | Books | Department spelled CS / Computer Science / CompSci | Mapped to canonical code `CS` (`DEPT_ALIASES`) | book_department_filled_from_master |
| 2 | Books | Missing Department (3%) | Looked up from student master; `UNK` if still unknown | book_department_filled_from_master |
| 3 | Books | ReturnDate NULL (not yet returned) | `is_returned = 0`, `loan_days = NULL` | book_not_yet_returned |
| 4 | Books | Exact duplicate TransactionID | Keep first occurrence | book_exact_duplicates_removed |
| 5 | All | Mixed date formats | Parsed to ISO 8601 `YYYY-MM-DD` (formats: ISO, YYYY-DD-MM, MM/DD/YYYY, Mon DD, YYYY, DD-Mon-YYYY) | *_dates_reformatted |
| 6 | Digital | ENG / Engineering / Engr | Mapped to `ENG` | digital_faculty_unknown |
| 7 | Digital | E-book vs e-Book vs ebook | Standardised to `E-book` | digital_resource_type_recased |
| 8 | Digital | DownloadCount stored as text with commas | Commas removed, cast to integer | digital_download_count_comma_removed |
| 9 | Digital | Missing Duration_Minutes (older records) | Kept as NULL, excluded from reading-time averages | digital_duration_missing |
| 10 | Rooms | R101 / R-101 / Room101 | Standardised to `R101` | room_number_standardised |
| 11 | Rooms | TimeSlot: Morning / 8AM-10AM / AM | Mapped to Morning, Afternoon, Evening (or Unspecified) | room_time_slot_unspecified |
| 12 | Rooms | Duplicate BookingID (system error) | Keep first occurrence | room_duplicates_removed |
| 13 | Rooms | Missing StudentID (walk-ins) | Patron type `Walk-in`, code `UNKNOWN` | room_walk_in_no_student_id |
| 14 | All | Invalid values (text where numbers expected, unparseable dates) | Row rejected and written to etl_error_log / error_log_sample.txt | *_rejected |
| 15 | All | Privacy | StudentID pseudonymised (SHA-256); masked display ID stored | n/a |

Loading strategy: **ETL** (transform before load). Dimensions load first, then facts. Incremental by default: `UNIQUE(source_system, source_record_id)` plus `INSERT OR IGNORE` means re-runs never duplicate facts. `--full` empties the fact table first.

Refresh schedule (recommended): daily incremental at 01:00; weekly full reload on Sunday at 02:00; monthly backup verification on the 1st.
