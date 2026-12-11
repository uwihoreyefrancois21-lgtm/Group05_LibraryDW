# Running the Library Warehouse on PostgreSQL

## 1. One-time setup (already done if you followed the earlier steps)
- PostgreSQL 17 is installed and running.
- Database `library_dw` exists (pgAdmin: `CREATE DATABASE library_dw;`).
- Packages are installed in your venv: `python -m pip install -r requirements.txt`

## 1a. The three source systems
| Source | Where the data lives | Loaded by |
|---|---|---|
| 1. Book Lending System | PostgreSQL database `library_lending`, table `book_transactions` (also saved as CSV in `09_Source_Data`) | `generate_source_data.py` |
| 2. Digital Resources System | Excel file `09_Source_Data\digital_usage.xlsx` | ETL |
| 3. Study Room Booking System | CSV file `09_Source_Data\room_bookings.csv` | ETL |

The ETL reads source 1 from PostgreSQL and sources 2 and 3 from files, then loads everything into `library_dw`.

## 2. Set your password for each terminal window

Command Prompt (applies to this window only):
```bat
set LIBRARY_DW_PASSWORD=your_postgres_password
set PG_BIN=C:\Program Files\PostgreSQL\17\bin
```
PowerShell:
```powershell
$env:LIBRARY_DW_PASSWORD="your_postgres_password"
$env:PG_BIN="C:\Program Files\PostgreSQL\17\bin"
```
`PG_BIN` is only needed for backups. If you skip the password, the scripts ask for it.

## 3. Run the project
```bat
cd /d "D:\Btech\Data Mining and Data Warehousing\DatawarehouseLibraryDW"
python.venv\Scripts\activate.bat
python generate_source_data.py
python 04_ETL_Files\etl_pipeline.py
python 05_Analytics_Package\run_analytics.py yourname
python 06_Dashboards\build_dashboards.py
python 07_Security_Documentation\backup_restore.py backup
```

Interactive dashboard (keep this window open):
```bat
python -m streamlit run 06_Dashboards\dashboard_app.py
```

## 4. Check the data in pgAdmin
Open pgAdmin, expand Servers > PostgreSQL 17 > Databases > library_dw > Schemas > public > Tables.
Right-click `fact_library_usage` and choose **View/Edit Data > All Rows**. Or run in the Query Tool:
```sql
SELECT COUNT(*) FROM fact_library_usage;   -- expect 4500
SELECT * FROM v_usage_masked LIMIT 10;     -- masked view for analysts
```

## 5. Re-running
- `etl_pipeline.py` is incremental: rerunning adds no duplicates.
- `etl_pipeline.py --full` clears the fact table and reloads it.

## 6. Troubleshooting
| Error | Fix |
|---|---|
| `password authentication failed` | Re-enter `LIBRARY_DW_PASSWORD` (set it again in this window) |
| `database "library_dw" does not exist` | Create it in pgAdmin |
| `pg_dump` not found | Set `PG_BIN` to your PostgreSQL `bin` folder |
| `No module named sqlalchemy` | Activate the venv, then `python -m pip install -r requirements.txt` |


## Secure RBAC Dashboard (Login Required)

The Streamlit interface now requires an authenticated account and routes dashboard access by role:
- `admin`: all dashboard analytics, account provisioning, and audit trail.
- `analyst`: read-only, all-department analytics.
- `department_head`: analytics limited to the department assigned to the account (SQL-level filter before rows are returned to the UI).

### Start with the initial administrator (PowerShell)
```powershell
$env:LIBRARY_DW_PASSWORD="your_postgres_password"
$env:LIBRARY_DW_ADMIN_EMAIL="admin@library.local"
$env:LIBRARY_DW_ADMIN_PASSWORD="Use-a-unique-strong-password-here"
python -m streamlit run 06_Dashboards\dashboard_app.py
```
The application creates `app_users` and `app_audit_log` when launched. The bootstrap administrator is inserted only once, when the two admin environment variables are provided and that email is not already in the table. No public registration exists. See `07_Security_Documentation/RBAC_Interface_Setup.md` for role tests and security caveats.
