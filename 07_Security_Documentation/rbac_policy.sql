-- ===================================================================
-- RBAC policy for PostgreSQL 17.
-- Run in pgAdmin Query Tool as the postgres superuser, connected to library_dw.
-- ===================================================================

-- 1. Roles (group roles: no login, users are added to them later)
CREATE ROLE dw_admin      NOLOGIN;
CREATE ROLE dw_analyst    NOLOGIN;
CREATE ROLE dw_head_cs    NOLOGIN;
CREATE ROLE dw_head_eng   NOLOGIN;
CREATE ROLE dw_head_bus   NOLOGIN;
CREATE ROLE dw_head_art   NOLOGIN;
CREATE ROLE dw_head_med   NOLOGIN;

-- 2. Start from zero: nobody gets access by default, including PUBLIC
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO dw_admin, dw_analyst, dw_head_cs, dw_head_eng,
                                dw_head_bus, dw_head_art, dw_head_med;

-- 3. Admin: full access, including staging tables that hold raw StudentIDs
GRANT ALL ON ALL TABLES IN SCHEMA public TO dw_admin;

-- 4. Analyst: read-only on the star schema and masked view. No staging tables.
GRANT SELECT ON fact_library_usage, dim_date, dim_department, dim_patron,
               dim_resource, dim_room, dim_time_slot, v_usage_masked TO dw_analyst;

-- 5. Department heads: only their own department's view
GRANT SELECT ON v_dept_cs  TO dw_head_cs;
GRANT SELECT ON v_dept_eng TO dw_head_eng;
GRANT SELECT ON v_dept_bus TO dw_head_bus;
GRANT SELECT ON v_dept_art TO dw_head_art;
GRANT SELECT ON v_dept_med TO dw_head_med;

-- 6. Example login users (replace the password; never share it in chat or email)
-- CREATE ROLE ana LOGIN PASSWORD '<strong-password>' IN ROLE dw_analyst;
-- CREATE ROLE head_eng LOGIN PASSWORD '<strong-password>' IN ROLE dw_head_eng;

-- 7. Encryption and audit (server settings, not SQL)
--   In-transit: set ssl = on in postgresql.conf (TLS between app and server).
--   At-rest:    PostgreSQL has no built-in tablespace encryption; use BitLocker on the
--               disk that holds the data directory.
--   Audit:      the audit_log table records every query run by run_analytics.py.
--               For server-side auditing, install the pgaudit extension.

-- 8. Source system (Book Lending System database) is admin-only
REVOKE CONNECT ON DATABASE library_lending FROM PUBLIC;
GRANT CONNECT ON DATABASE library_lending TO dw_admin;
