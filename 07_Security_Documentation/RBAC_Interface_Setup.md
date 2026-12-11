# RBAC interface setup and test guide

## Roles implemented in the interface
- **Administrator (`admin`)**: all warehouse dashboard views, user provisioning, and audit log.
- **Data Analyst (`analyst`)**: read-only analytics across all departments; no user administration or audit log tab.
- **Department Head (`department_head`)**: analytics only for their assigned department. The department predicate is applied in the SQL query before the data is loaded into Streamlit.

The dashboard requires login for every user. The Streamlit session stores the authenticated user record; logout clears it. Account creation is administrator-only. Passwords are PBKDF2-HMAC-SHA256 hashes with random salts. Authentication failures and dashboard views are logged in `app_audit_log`. Patron identifiers shown in dashboards are the existing masked `dim_patron.masked_student_id` field.

## Prerequisites
- PostgreSQL 17 and database `library_dw` are configured and populated using the project ETL.
- Python dependencies from `requirements.txt` installed in the project virtual environment.
- The database connection variables documented in the root README are configured.

## Bootstrap the first administrator (PowerShell)
Set these in the same PowerShell terminal before launching Streamlit. Use a unique strong password; do not commit it into Git:
```powershell
$env:LIBRARY_DW_PASSWORD="your_postgres_password"
$env:LIBRARY_DW_ADMIN_EMAIL="admin@library.local"
$env:LIBRARY_DW_ADMIN_PASSWORD="Use-a-unique-strong-password-here"
python -m streamlit run 06_Dashboards\dashboard_app.py
```
The app creates the auth tables automatically and inserts this initial administrator only if that email does not already exist. If the bootstrap variables are omitted and no administrator exists, no user can sign in; configure them and restart.

## Provision additional users
Sign in as administrator, open **User Administration**, enter the user's name/email, select role, and set a temporary password of at least 12 characters. Department Head requires selecting a department. Accounts are not self-registered. Share temporary credentials through a secure channel.

## Verification checklist
1. Open the app in a fresh/private browser session: login form must appear.
2. Attempt dashboard URL without login: Streamlit should show only the login screen.
3. Admin login: User Administration and Audit Log tabs appear.
4. Analyst login: analytics tabs appear; admin tabs are absent; dashboard is read-only.
5. Department Head login: sidebar shows department scope; data must contain only that department's records.
6. Log out: dashboard content disappears and login screen returns.
7. Invalid password: error shown and failed login event written to audit log.

## Security notes / production hardening
- This is an academic demonstration of application-layer RBAC. The app's PostgreSQL connection uses the configured database account. For production, use a dedicated least-privilege service account, enforce PostgreSQL row-level security or department-specific database roles/views, configure TLS, protect secrets outside source control, and enable database audit tooling (e.g., pgaudit).
- Streamlit session state is app-session scoped; use HTTPS behind a reverse proxy for remote deployment.
- Password reset, account deactivation, and enforced first-login password change are not yet exposed as interface workflows.
