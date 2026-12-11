-- Masked, role-ready views. The ETL runs this file after every load.
-- Analysts query these views; raw staging tables are not granted to them.
-- Drop the dependent department views first, so the base view can be replaced on every run.
DROP VIEW IF EXISTS v_dept_cs, v_dept_eng, v_dept_bus, v_dept_art, v_dept_med;
DROP VIEW IF EXISTS v_usage_masked;
CREATE VIEW v_usage_masked AS
SELECT d.full_date, d.year, d.quarter, d.month, d.day_of_week,
       dp.department_code, dp.department_name, dp.faculty,
       p.patron_type,
       r.resource_type, r.resource_category,
       rm.room_number, t.slot_name,
       f.activity_type, f.quantity, f.loan_days, f.is_returned,
       f.reading_minutes, f.booking_hours
FROM fact_library_usage f
JOIN dim_date d       ON d.date_key = f.date_key
JOIN dim_department dp ON dp.department_key = f.department_key
JOIN dim_patron p     ON p.patron_key = f.patron_key
JOIN dim_resource r   ON r.resource_key = f.resource_key
LEFT JOIN dim_room rm ON rm.room_key = f.room_key
JOIN dim_time_slot t  ON t.time_slot_key = f.time_slot_key;
-- Note: patron_code and masked_student_id are deliberately excluded from this view.

-- Department-head views: each head sees only their own department.
DROP VIEW IF EXISTS v_dept_cs;
CREATE VIEW v_dept_cs AS SELECT * FROM v_usage_masked WHERE department_code = 'CS';

DROP VIEW IF EXISTS v_dept_eng;
CREATE VIEW v_dept_eng AS SELECT * FROM v_usage_masked WHERE department_code = 'ENG';

DROP VIEW IF EXISTS v_dept_bus;
CREATE VIEW v_dept_bus AS SELECT * FROM v_usage_masked WHERE department_code = 'BUS';

DROP VIEW IF EXISTS v_dept_art;
CREATE VIEW v_dept_art AS SELECT * FROM v_usage_masked WHERE department_code = 'ART';

DROP VIEW IF EXISTS v_dept_med;
CREATE VIEW v_dept_med AS SELECT * FROM v_usage_masked WHERE department_code = 'MED';
