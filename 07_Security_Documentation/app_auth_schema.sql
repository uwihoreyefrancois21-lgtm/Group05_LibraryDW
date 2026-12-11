-- Application authentication schema for the Streamlit RBAC portal.
-- Execute in database library_dw as a database owner/admin.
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
);

CREATE TABLE IF NOT EXISTS app_audit_log (
    audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor_email TEXT NOT NULL,
    action TEXT NOT NULL,
    object_name TEXT NOT NULL,
    details TEXT,
    accessed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_app_audit_time ON app_audit_log(accessed_at DESC);
