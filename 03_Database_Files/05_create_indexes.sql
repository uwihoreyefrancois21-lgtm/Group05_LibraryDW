-- 05: Indexes for the most common filters (date, department, resource, room/slot).
CREATE INDEX IF NOT EXISTS ix_fact_date          ON fact_library_usage (date_key);
CREATE INDEX IF NOT EXISTS ix_fact_department    ON fact_library_usage (department_key);
CREATE INDEX IF NOT EXISTS ix_fact_resource      ON fact_library_usage (resource_key);
CREATE INDEX IF NOT EXISTS ix_fact_activity_date ON fact_library_usage (activity_type, date_key);
CREATE INDEX IF NOT EXISTS ix_fact_room_slot     ON fact_library_usage (room_key, time_slot_key);
CREATE INDEX IF NOT EXISTS ix_dim_date_ym        ON dim_date (year, month);
