"""Authenticated, role-aware University Library Analytics dashboard.

Run:
    python -m streamlit run 06_Dashboards/dashboard_app.py

Required bootstrap:
    set LIBRARY_DW_PASSWORD=<PostgreSQL password>
    set LIBRARY_DW_ADMIN_EMAIL=admin@library.local
    set LIBRARY_DW_ADMIN_PASSWORD=<strong initial password>
"""
from pathlib import Path
import sys
import os
import hmac
import hashlib
import secrets
from datetime import datetime, timezone

import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from db_config import get_engine  # noqa: E402

DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
SLOT_ORDER = ["Morning", "Afternoon", "Evening"]
ROLE_LABELS = {
    "admin": "Administrator",
    "analyst": "Data Analyst",
    "department_head": "Department Head",
}
# One fixed color per service so the same activity keeps the same color in every chart.
ACTIVITY_COLORS = {
    "Book Loan": "#1D4ED8",         # blue
    "Digital Download": "#059669",  # green
    "Room Booking": "#EA580C",      # orange
}
# Calendar quarters stored in dim_date.quarter.
QUARTER_LABELS = {
    1: "Q1 (January–March)",
    2: "Q2 (April–June)",
    3: "Q3 (July–September)",
    4: "Q4 (October–December)",
}
st.set_page_config(page_title="University Library Analytics | Secure Portal",
                   page_icon="📚", layout="wide")


def password_hash(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 310_000).hex()
    return f"pbkdf2_sha256$310000${salt}${digest}"


def password_verify(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations, salt, expected = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(),
                                     int(iterations)).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def ensure_auth_tables():
    engine = get_engine()
    try:
        with engine.begin() as conn:
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS app_users (
                    user_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    full_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('admin','analyst','department_head')),
                    department_code TEXT,
                    active BOOLEAN NOT NULL DEFAULT TRUE,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    created_by TEXT,
                    CHECK ((role = 'department_head' AND department_code IS NOT NULL)
                        OR (role <> 'department_head' AND department_code IS NULL))
                )
            """))
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS app_audit_log (
                    audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    actor_email TEXT NOT NULL,
                    action TEXT NOT NULL,
                    object_name TEXT NOT NULL,
                    details TEXT,
                    accessed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """))
            conn.execute(text("""
                CREATE INDEX IF NOT EXISTS idx_app_audit_time
                ON app_audit_log(accessed_at DESC)
            """))
            # Bootstrap administrator is created only when both variables are set.
            admin_email = os.getenv("LIBRARY_DW_ADMIN_EMAIL", "").strip().lower()
            admin_password = os.getenv("LIBRARY_DW_ADMIN_PASSWORD", "")
            if admin_email and admin_password:
                exists = conn.execute(text("SELECT 1 FROM app_users WHERE email=:email"),
                                      {"email": admin_email}).first()
                if not exists:
                    conn.execute(text("""
                        INSERT INTO app_users(email, full_name, password_hash, role, created_by)
                        VALUES (:email, 'System Administrator', :password_hash, 'admin', 'bootstrap')
                    """), {"email": admin_email, "password_hash": password_hash(admin_password)})
    finally:
        engine.dispose()


def audit(actor, action, object_name, details=""):
    engine = get_engine()
    try:
        with engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO app_audit_log(actor_email, action, object_name, details)
                VALUES (:actor, :action, :object, :details)
            """), {"actor": actor, "action": action, "object": object_name, "details": details})
    finally:
        engine.dispose()


def authenticate(email, password):
    engine = get_engine()
    try:
        with engine.connect() as conn:
            user = conn.execute(text("""
                SELECT user_id, email, full_name, password_hash, role, department_code
                FROM app_users WHERE email=:email AND active=TRUE
            """), {"email": email.strip().lower()}).mappings().first()
        if user and password_verify(password, user["password_hash"]):
            return dict(user)
        return None
    finally:
        engine.dispose()


def get_data(user):
    # Authorization scope is applied in the SQL WHERE clause before rows reach Streamlit.
    scope_clause = ""
    params = {}
    if user["role"] == "department_head":
        scope_clause = "WHERE dp.department_code = :department_code"
        params["department_code"] = user["department_code"]
    engine = get_engine()
    try:
        return pd.read_sql_query(text(f"""
            SELECT d.year, d.month, d.quarter, d.day_of_week, f.activity_type, f.quantity,
                   f.loan_days, f.booking_hours, f.is_returned,
                   dp.department_code, dp.department_name,
                   p.patron_type, p.masked_student_id, r.resource_category,
                   t.slot_name, rm.room_number
            FROM fact_library_usage f
            JOIN dim_date d ON d.date_key = f.date_key
            JOIN dim_department dp ON dp.department_key = f.department_key
            JOIN dim_patron p ON p.patron_key = f.patron_key
            JOIN dim_resource r ON r.resource_key = f.resource_key
            JOIN dim_time_slot t ON t.time_slot_key = f.time_slot_key
            LEFT JOIN dim_room rm ON rm.room_key = f.room_key
            {scope_clause}
        """), engine, params=params)
    finally:
        engine.dispose()


# --- Session persistence: keeps the user signed in across browser refreshes --------
@st.cache_resource(show_spinner=False)
def _session_store() -> dict:
    """Process-wide store of active sessions, so a refresh does not log the user out."""
    return {}


def _sign_in(user: dict) -> None:
    token = secrets.token_urlsafe(24)
    _session_store()[token] = user
    st.session_state["user"] = user
    st.session_state["_token"] = token
    st.query_params["session"] = token


def _sign_out() -> None:
    _session_store().pop(st.session_state.get("_token"), None)
    st.session_state.pop("user", None)
    st.session_state.pop("_token", None)
    st.query_params.clear()


def _restore_session():
    """Re-hydrates the signed-in user from the URL token after a page refresh."""
    token = st.query_params.get("session")
    user = _session_store().get(token) if token else None
    if user:
        st.session_state["user"] = user
        st.session_state["_token"] = token
    return user


def login_screen():
    st.markdown("""
    <div style="text-align:center;padding:2rem 0 1rem">
      <div style="font-size:3rem">📚</div>
      <h1 style="margin-bottom:.2rem">University Library Analytics</h1>
      <p style="color:#64748b">Secure Data Warehouse Portal · Role-Based Access Control</p>
    </div>
    """, unsafe_allow_html=True)
    left, center, right = st.columns([1, 1.15, 1])
    with center:
        with st.container(border=True):
            st.subheader("Sign in")
            st.caption("Authenticate to access your role-authorized analytics dashboard.")
            with st.form("login_form", clear_on_submit=True):
                email = st.text_input("Email address", placeholder="name@library.edu")
                password = st.text_input("Password", type="password")
                submitted = st.form_submit_button("Sign in securely", type="primary",
                                                  width="stretch")
            if submitted:
                if not email.strip() or not password:
                    st.error("Enter both your email address and password.")
                else:
                    try:
                        user = authenticate(email, password)
                    except Exception as exc:
                        st.error("Could not connect to the authentication database. Check setup.")
                        st.exception(exc)
                        return
                    if user:
                        _sign_in(user)
                        audit(user["email"], "LOGIN_SUCCESS", "authentication", "Successful login")
                        st.rerun()
                    else:
                        st.error("Invalid credentials or inactive account.")
                        # Store failed attempt audit without exposing whether the account exists.
                        try:
                            audit(email.strip().lower(), "LOGIN_FAILED", "authentication",
                                  "Invalid credentials or inactive account")
                        except Exception:
                            pass
        st.info("Accounts are provisioned by an administrator.")
    

def admin_user_management(user):
    st.subheader("User & Role Administration")
    st.caption("Provision accounts and assign least-privilege roles.")
    engine = get_engine()
    try:
        with engine.connect() as conn:
            departments = conn.execute(text("""
                SELECT department_code, department_name
                FROM dim_department WHERE department_code <> 'UNK'
                ORDER BY department_name
            """)).all()
            users = pd.read_sql_query(text("""
                SELECT email, full_name, role, department_code, active, created_at
                FROM app_users ORDER BY created_at DESC
            """), conn)
    finally:
        engine.dispose()
    # Role (and the department for a Department Head) sit outside the form so selecting
    # the role reruns the page and immediately reveals the required department selector.
    role = st.selectbox("Role", list(ROLE_LABELS), format_func=lambda x: ROLE_LABELS[x])
    dept_code = None
    if role == "department_head":
        choices = {name: code for code, name in departments}
        if choices:
            chosen = st.selectbox(
                "Department name",
                list(choices),
                index=None,
                placeholder="Select the department this head will manage",
                help="Department Heads can only see their own department's data.",
            )
            dept_code = choices.get(chosen)
        else:
            st.warning("No departments are available to assign to a Department Head.")
    with st.form("create_user", clear_on_submit=True):
        c1, c2 = st.columns(2)
        full_name = c1.text_input("Full name")
        email = c2.text_input("Email")
        initial_password = st.text_input("Temporary password (minimum 12 characters)",
                                        type="password")
        confirm = st.text_input("Confirm temporary password", type="password")
        create = st.form_submit_button("Create account", type="primary")
    if create:
        if not full_name.strip() or not email.strip():
            st.error("Full name and email are required.")
        elif len(initial_password) < 12:
            st.error("Use a temporary password with at least 12 characters.")
        elif initial_password != confirm:
            st.error("Passwords do not match.")
        elif role == "department_head" and not dept_code:
            st.error("A department must be assigned to a Department Head.")
        else:
            engine = get_engine()
            try:
                with engine.begin() as conn:
                    conn.execute(text("""
                        INSERT INTO app_users(email, full_name, password_hash, role,
                                              department_code, created_by)
                        VALUES (:email, :name, :hash, :role, :department, :creator)
                    """), {"email": email.strip().lower(), "name": full_name.strip(),
                           "hash": password_hash(initial_password), "role": role,
                           "department": dept_code, "creator": user["email"]})
                audit(user["email"], "USER_CREATED", "app_users",
                      f"Created {email.strip().lower()} as {role}; department={dept_code}")
                st.success("Account created. Share the temporary credentials securely.")
                st.rerun()
            except Exception as exc:
                st.error("Could not create account. The email may already exist.")
                st.exception(exc)
            finally:
                engine.dispose()
    st.markdown("#### Existing accounts")
    st.dataframe(users, width="stretch", hide_index=True)
    st.warning("Role changes and account deactivation should be performed only by authorized administrators.")


def show_audit_log(user):
    engine = get_engine()
    try:
        with engine.connect() as conn:
            logs = pd.read_sql_query(text("""
                SELECT audit_id, actor_email, action, object_name, details, accessed_at
                FROM app_audit_log ORDER BY accessed_at DESC LIMIT 500
            """), conn)
    finally:
        engine.dispose()
    st.dataframe(logs, width="stretch", hide_index=True)


SOURCE_DIR = Path(__file__).resolve().parents[1] / "09_Source_Data"
DQ_REPORT = Path(__file__).resolve().parents[1] / "04_ETL_Files" / "data_quality_report.csv"


@st.cache_data(show_spinner=False, ttl=3600)
def source_record_counts() -> dict:
    """Row counts for each raw file in 09_Source_Data."""
    counts: dict = {}
    if not SOURCE_DIR.exists():
        return counts
    for path in sorted(SOURCE_DIR.iterdir()):
        if path.suffix.lower() not in {".csv", ".xlsx", ".xls"}:
            continue
        try:
            if path.suffix.lower() in {".xlsx", ".xls"}:
                counts[path.name] = int(len(pd.read_excel(path)))
            else:
                counts[path.name] = int(len(pd.read_csv(path)))
        except Exception:
            counts[path.name] = None
    return counts


@st.cache_data(show_spinner=False, ttl=3600)
def etl_quality_report() -> pd.DataFrame:
    """Reads the data-quality report written by 04_ETL_Files/etl_pipeline.py."""
    if not DQ_REPORT.exists():
        return pd.DataFrame(columns=["section", "metric", "value"])
    try:
        return pd.read_csv(DQ_REPORT)
    except Exception:
        return pd.DataFrame(columns=["section", "metric", "value"])


KPI_COLORS = ["#1D4ED8", "#059669", "#EA580C", "#7C3AED",
              "#0891B2", "#DB2777", "#65A30D", "#CA8A04"]


def kpi_card(col, label: str, value: str, color: str) -> None:
    """Renders a single statistic as a coloured gradient card."""
    col.markdown(
        f"""<div style="background:linear-gradient(135deg,{color},{color}CC);
        border-radius:14px;padding:16px 18px;box-shadow:0 6px 18px {color}33;height:100%;">
        <div style="font-size:.78rem;font-weight:600;color:rgba(255,255,255,.85);
        text-transform:uppercase;letter-spacing:.04em;">{label}</div>
        <div style="font-size:1.9rem;font-weight:700;color:#fff;line-height:1.25;
        margin-top:2px;">{value}</div>
        </div>""",
        unsafe_allow_html=True,
    )


def dashboard():
    user = st.session_state["user"]
    role = user["role"]
    st.sidebar.markdown("### 📚 Library Analytics")
    st.sidebar.success("Authenticated")
    st.sidebar.write(f"**{user['full_name']}**")
    st.sidebar.caption(user["email"])
    st.sidebar.markdown(f"**Role:** {ROLE_LABELS[role]}")
    if role == "department_head":
        st.sidebar.info(f"Department scope: {user['department_code']}")
    if st.sidebar.button("Logout", width="stretch"):
        audit(user["email"], "LOGOUT", "authentication", "User logged out")
        _sign_out()
        st.rerun()

    st.title("University Library Analytics")
    try:
        base = get_data(user)
    except Exception as exc:
        st.error("Unable to load warehouse data. Check database configuration and schema.")
        st.exception(exc)
        st.stop()
    if base.empty:
        st.warning("No records are available within your authorized data scope.")
        st.stop()

    base["month_label"] = base["year"].astype(str) + "-" + base["month"].astype(str).str.zfill(2)

    # Dashboard tabs are role-aware: admin can administer, analysts have read-only analytics,
    # department heads see only data restricted in SQL before it is loaded.
    tabs = ["Executive Analytics", "Department Analytics", "Operational Analytics"]
    if role == "admin":
        tabs += ["User Administration", "Audit Log"]
    tab_objects = st.tabs(tabs)
    with tab_objects[0]:
        year_values = sorted(base["year"].unique().tolist())
        quarter_values = sorted(base["quarter"].unique().tolist())
        service_values = sorted(base["activity_type"].unique().tolist())
        c1, c2, c3 = st.columns(3)
        year_sel = c1.multiselect("Filter by year", year_values, default=year_values,
                                  key="exec_years")
        quarter_sel = c2.multiselect(
            "Filter by quarter", quarter_values, default=quarter_values,
            format_func=lambda q: QUARTER_LABELS.get(int(q), f"Q{q}"),
            key="exec_quarters")
        service_sel = c3.multiselect("Filter by service", service_values,
                                     default=service_values, key="exec_services")

        month_values = sorted(base["month"].unique().tolist())
        dept_values = sorted(base["department_name"].unique().tolist())
        c4, c5 = st.columns(2)
        month_sel = c4.multiselect(
            "Filter by month", month_values, default=month_values,
            format_func=lambda m: pd.Timestamp(2000, int(m), 1).strftime("%B"),
            key="exec_months")
        if role == "department_head":
            # The head's rows are already scoped in SQL; lock the selector to their
            # own department so other departments can never be selected.
            dept_sel = dept_values
            c5.text_input("Department (locked to your scope)",
                          dept_values[0] if dept_values else "No department assigned",
                          disabled=True)
        else:
            dept_sel = c5.multiselect("Filter by department", dept_values,
                                      default=dept_values, key="exec_depts")

        df = base[base["year"].isin(year_sel)
                  & base["quarter"].isin(quarter_sel)
                  & base["activity_type"].isin(service_sel)
                  & base["month"].isin(month_sel)
                  & base["department_name"].isin(dept_sel)]
    
    
        if df.empty:
            st.warning("No data matches the selected filters.")
        else:
            loans = int((df["activity_type"] == "Book Loan").sum())
            downloads = int(df.loc[df["activity_type"] == "Digital Download", "quantity"].sum())
            bookings = int((df["activity_type"] == "Room Booking").sum())
            avg_loan = df.loc[df["activity_type"] == "Book Loan", "loan_days"].astype(float).mean()

            not_returned = int((df["is_returned"] == 0).sum())

            # Every card reacts to the filters: usage KPIs, the size of the current
            # selection and its outstanding loans.
            st.markdown("##### Key metrics")
            cards = [
                ("Physical loans", f"{loans:,}", KPI_COLORS[0]),
                ("Digital downloads", f"{downloads:,}", KPI_COLORS[1]),
                ("Study room bookings", f"{bookings:,}", KPI_COLORS[2]),
                ("Average loan (days)",
                 f"{avg_loan:.1f}" if pd.notna(avg_loan) else "N/A", KPI_COLORS[3]),
                ("Records in view", f"{len(df):,}", KPI_COLORS[4]),
                ("Loans not yet returned", f"{not_returned:,}", KPI_COLORS[5]),
            ]
            card_cols = st.columns(len(cards))
            for col, (label, value, color) in zip(card_cols, cards):
                kpi_card(col, label, value, color)
            trend = df.groupby(["month_label", "activity_type"], as_index=False)["quantity"].sum()
            st.plotly_chart(px.line(trend, x="month_label", y="quantity", color="activity_type",
                                    color_discrete_map=ACTIVITY_COLORS,
                                    markers=True, title="Monthly usage trend by service"),
                            width="stretch")
            mix = df.groupby("activity_type", as_index=False)["quantity"].sum()
            st.plotly_chart(px.pie(mix, names="activity_type", values="quantity", hole=0.45,
                                   color="activity_type", color_discrete_map=ACTIVITY_COLORS,
                                   title="Usage mix by service"), width="stretch")
            st.dataframe(df.groupby("department_name", as_index=False)["quantity"].sum()
                         .sort_values("quantity", ascending=False),
                         width="stretch", hide_index=True)

    with tab_objects[1]:
        st.subheader("Department Analysis")
        # Uses the same filtered selection as the Executive tab so the figures always
        # match the chosen year, quarter, service, month and department.
        if df.empty:
            st.info("No data matches the selected filters.")
        else:
            dept = df.groupby(["department_name", "activity_type"], as_index=False)["quantity"].sum()
            st.plotly_chart(px.bar(dept, x="department_name", y="quantity", color="activity_type",
                                   color_discrete_map=ACTIVITY_COLORS,
                                   barmode="stack", title="Library usage by department"),
                            width="stretch")
            loans_df = df[df["activity_type"] == "Book Loan"]
            loan_len = loans_df.groupby("department_name", as_index=False)["loan_days"].mean()
            st.plotly_chart(px.bar(loan_len, x="department_name", y="loan_days",
                                   title="Average loan duration by department (days)"),
                            width="stretch")
            patron = df.groupby("patron_type", as_index=False)["quantity"].sum()
            st.plotly_chart(px.bar(patron, x="patron_type", y="quantity",
                                   title="Usage by patron type"), width="stretch")

    with tab_objects[2]:
        st.subheader("Operational Analysis")
        rooms = base[base["activity_type"] == "Room Booking"]
        if rooms.empty:
            st.info("No room booking records in your authorized scope.")
        else:
            heat = (rooms.groupby(["day_of_week", "slot_name"]).size().unstack(fill_value=0)
                    .reindex(index=DAY_ORDER, columns=SLOT_ORDER).fillna(0))
            st.plotly_chart(px.imshow(heat, text_auto=True, aspect="auto",
                                      labels=dict(x="Time slot", y="Day", color="Bookings"),
                                      title="Peak study room booking times"),
                            width="stretch")
            popular = rooms.groupby("room_number", as_index=False).size().rename(columns={"size":"bookings"})
            st.plotly_chart(px.bar(popular, x="room_number", y="bookings",
                                   title="Study room popularity"), width="stretch")

    if role == "admin":
        with tab_objects[3]:
            admin_user_management(user)
        with tab_objects[4]:
            st.subheader("Security Audit Trail")
            show_audit_log(user)

    with st.expander("SQL query examples used by this analytics dashboard"):
        st.markdown("**Monthly usage trend (role scope is enforced by the application query):**")
        st.code("""
SELECT d.year, d.month,
       SUM(CASE WHEN f.activity_type='Book Loan' THEN f.quantity ELSE 0 END) AS physical_loans,
       SUM(CASE WHEN f.activity_type='Digital Download' THEN f.quantity ELSE 0 END) AS digital_downloads,
       SUM(CASE WHEN f.activity_type='Room Booking' THEN f.quantity ELSE 0 END) AS room_bookings
FROM fact_library_usage f
JOIN dim_date d ON d.date_key=f.date_key
JOIN dim_department dp ON dp.department_key=f.department_key
-- Department Head: AND dp.department_code = :department_code
GROUP BY d.year, d.month
ORDER BY d.year, d.month;
""", language="sql")
        st.markdown("**Department usage ranking (Admin/Analyst scope):**")
        st.code("""
SELECT dp.department_name, SUM(f.quantity) AS total_usage,
       RANK() OVER (ORDER BY SUM(f.quantity) DESC) AS usage_rank
FROM fact_library_usage f
JOIN dim_department dp ON dp.department_key=f.department_key
GROUP BY dp.department_name
ORDER BY usage_rank;
""", language="sql")
        st.markdown("**Audit query (Admin only):**")
        st.code("""
SELECT actor_email, action, object_name, details, accessed_at
FROM app_audit_log
ORDER BY accessed_at DESC
LIMIT 500;
""", language="sql")

    # Log dashboard access for traceability; never write credentials to logs.
    audit(user["email"], "DASHBOARD_VIEW", "library_analytics",
          f"role={role}; department={user.get('department_code') or 'ALL'}")


# Hide the auto-generated anchor-link icon Streamlit adds next to headings.
st.markdown("""
<style>
[data-testid="stHeaderActionElements"] {display: none !important;}
[data-testid="stHeadingWithActionElements"] a {display: none !important;}
</style>
""", unsafe_allow_html=True)

try:
    ensure_auth_tables()
except Exception as exc:
    st.error("Authentication database setup failed. Verify PostgreSQL is running and credentials are set.")
    st.exception(exc)
    st.stop()

if "user" not in st.session_state:
    _restore_session()

if "user" not in st.session_state:
    login_screen()
else:
    dashboard()
