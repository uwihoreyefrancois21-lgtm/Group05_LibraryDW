-- =====================================================================
-- University Library Analytics: business queries (PostgreSQL)
-- Each query starts with "-- name:" and is run by run_analytics.py.
-- =====================================================================

-- name: q01_monthly_usage_trend
-- Level 1: monthly physical loans vs digital downloads vs room bookings
SELECT d.year, d.month_name, d.month,
       SUM(CASE WHEN f.activity_type = 'Book Loan'        THEN f.quantity ELSE 0 END) AS physical_loans,
       SUM(CASE WHEN f.activity_type = 'Digital Download' THEN f.quantity ELSE 0 END) AS digital_downloads,
       SUM(CASE WHEN f.activity_type = 'Room Booking'     THEN f.quantity ELSE 0 END) AS room_bookings
FROM fact_library_usage f
JOIN dim_date d ON d.date_key = f.date_key
GROUP BY d.year, d.month, d.month_name
ORDER BY d.year, d.month;

-- name: q02_month_over_month
-- Level 1: month-over-month change in total usage (window LAG)
WITH monthly AS (
    SELECT d.year, d.month, SUM(f.quantity) AS total_usage
    FROM fact_library_usage f
    JOIN dim_date d ON d.date_key = f.date_key
    GROUP BY d.year, d.month
)
SELECT year, month, total_usage,
       LAG(total_usage) OVER (ORDER BY year, month) AS previous_month,
       ROUND(100.0 * (total_usage - LAG(total_usage) OVER (ORDER BY year, month))
             / NULLIF(LAG(total_usage) OVER (ORDER BY year, month), 0), 1) AS pct_change
FROM monthly
ORDER BY year, month;

-- name: q03_department_ranking
-- Level 1: departments ranked by number of library transactions (events)
SELECT dp.department_name,
       COUNT(*)                                                                  AS activity_events,
       SUM(CASE WHEN f.activity_type = 'Book Loan'        THEN 1 ELSE 0 END)     AS loans,
       SUM(CASE WHEN f.activity_type = 'Digital Download' THEN f.quantity ELSE 0 END) AS downloads,
       SUM(CASE WHEN f.activity_type = 'Room Booking'     THEN 1 ELSE 0 END)     AS room_bookings,
       RANK() OVER (ORDER BY COUNT(*) DESC)                                      AS usage_rank
FROM fact_library_usage f
JOIN dim_department dp ON dp.department_key = f.department_key
GROUP BY dp.department_name
ORDER BY usage_rank;

-- name: q04_room_peak_day_slot
-- Level 1: busiest day-of-week and time slot for study room bookings
SELECT d.day_of_week, d.day_of_week_num, t.slot_name,
       COUNT(*)                        AS bookings,
       ROUND(SUM(f.booking_hours), 1)  AS booked_hours
FROM fact_library_usage f
JOIN dim_date d       ON d.date_key = f.date_key
JOIN dim_time_slot t  ON t.time_slot_key = f.time_slot_key
WHERE f.activity_type = 'Room Booking'
GROUP BY d.day_of_week, d.day_of_week_num, t.slot_name
ORDER BY bookings DESC;

-- name: q05_top10_books
-- Level 1: top 10 most borrowed books (ISBN and category)
SELECT r.resource_code AS isbn, r.resource_category AS category, COUNT(*) AS times_borrowed
FROM fact_library_usage f
JOIN dim_resource r ON r.resource_key = f.resource_key
WHERE f.activity_type = 'Book Loan'
GROUP BY r.resource_code, r.resource_category
ORDER BY times_borrowed DESC
LIMIT 10;

-- name: q06_downloads_by_resource
-- Level 1: digital downloads by resource type (source has no journal titles)
SELECT r.resource_type,
       SUM(f.quantity) AS downloads,
       COUNT(*)        AS download_events
FROM fact_library_usage f
JOIN dim_resource r ON r.resource_key = f.resource_key
WHERE f.activity_type = 'Digital Download'
GROUP BY r.resource_type
ORDER BY downloads DESC;

-- name: q07_avg_loan_by_dept_cat
-- Level 1: average loan duration by department and book category (returned loans only)
SELECT dp.department_name, r.resource_category,
       COUNT(*)                     AS returned_loans,
       ROUND(AVG(f.loan_days), 2)   AS avg_loan_days,
       MIN(f.loan_days)             AS min_days,
       MAX(f.loan_days)             AS max_days
FROM fact_library_usage f
JOIN dim_department dp ON dp.department_key = f.department_key
JOIN dim_resource   r  ON r.resource_key = f.resource_key
WHERE f.activity_type = 'Book Loan' AND f.is_returned = 1
GROUP BY dp.department_name, r.resource_category
ORDER BY dp.department_name, avg_loan_days DESC;

-- name: q08_drilldown_year_qtr_month
-- Level 2 drill-down: Year -> Quarter -> Month, same measure at each level
SELECT 1 AS level_order, 'Year' AS level, CAST(d.year AS TEXT) AS period, SUM(f.quantity) AS usage
FROM fact_library_usage f JOIN dim_date d ON d.date_key = f.date_key
GROUP BY d.year
UNION ALL
SELECT 2, 'Quarter', d.year || '-Q' || d.quarter, SUM(f.quantity)
FROM fact_library_usage f JOIN dim_date d ON d.date_key = f.date_key
GROUP BY d.year, d.quarter
UNION ALL
SELECT 3, 'Month', d.year || '-' || LPAD(d.month::text, 2, '0'), SUM(f.quantity)
FROM fact_library_usage f JOIN dim_date d ON d.date_key = f.date_key
GROUP BY d.year, d.month
ORDER BY level_order, period;

-- name: q09_rollup_weekly_bookings
-- Level 2 roll-up: daily room bookings rolled up to ISO weeks
SELECT d.year, d.week_of_year,
       COUNT(*)                       AS bookings,
       ROUND(SUM(f.booking_hours), 1) AS booked_hours
FROM fact_library_usage f
JOIN dim_date d ON d.date_key = f.date_key
WHERE f.activity_type = 'Room Booking'
GROUP BY d.year, d.week_of_year
ORDER BY d.year, d.week_of_year;

-- name: q10_slice_q1_2024
-- Level 2 slice: all activity restricted to Q1 2024
SELECT f.activity_type,
       COUNT(*)        AS events,
       SUM(f.quantity) AS volume
FROM fact_library_usage f
JOIN dim_date d ON d.date_key = f.date_key
WHERE d.year = 2024 AND d.quarter = 1
GROUP BY f.activity_type
ORDER BY volume DESC;

-- name: q11_dice_eng_downloads_mar
-- Level 2 dice: Engineering digital downloads in March, by year, resource and patron type
SELECT d.year, r.resource_type, p.patron_type, SUM(f.quantity) AS downloads
FROM fact_library_usage f
JOIN dim_date d       ON d.date_key = f.date_key
JOIN dim_department dp ON dp.department_key = f.department_key
JOIN dim_resource r   ON r.resource_key = f.resource_key
JOIN dim_patron p     ON p.patron_key = f.patron_key
WHERE dp.department_code = 'ENG'
  AND f.activity_type = 'Digital Download'
  AND d.month = 3
GROUP BY d.year, r.resource_type, p.patron_type
ORDER BY d.year, downloads DESC;

-- name: q12_pivot_resource_dept
-- Level 2 pivot: resource types (rows) by department (columns), downloads
SELECT r.resource_type,
       SUM(CASE WHEN dp.department_code = 'CS'  THEN f.quantity ELSE 0 END) AS CS,
       SUM(CASE WHEN dp.department_code = 'ENG' THEN f.quantity ELSE 0 END) AS ENG,
       SUM(CASE WHEN dp.department_code = 'BUS' THEN f.quantity ELSE 0 END) AS BUS,
       SUM(CASE WHEN dp.department_code = 'ART' THEN f.quantity ELSE 0 END) AS ART,
       SUM(CASE WHEN dp.department_code = 'MED' THEN f.quantity ELSE 0 END) AS MED,
       SUM(CASE WHEN dp.department_code = 'UNK' THEN f.quantity ELSE 0 END) AS UNK
FROM fact_library_usage f
JOIN dim_department dp ON dp.department_key = f.department_key
JOIN dim_resource   r  ON r.resource_key = f.resource_key
WHERE f.activity_type = 'Digital Download'
GROUP BY r.resource_type
ORDER BY r.resource_type;

-- name: q13_patron_type_usage
-- Level 3 insight: usage pattern by patron type (undergraduate vs graduate and others)
SELECT p.patron_type,
       COUNT(*)                                                       AS events,
       SUM(f.quantity)                                                AS volume,
       ROUND(AVG(CASE WHEN f.activity_type = 'Book Loan' THEN f.loan_days END), 1) AS avg_loan_days,
       ROUND(AVG(CASE WHEN f.activity_type = 'Room Booking' THEN f.booking_hours END), 2) AS avg_booking_hours
FROM fact_library_usage f
JOIN dim_patron p ON p.patron_key = f.patron_key
GROUP BY p.patron_type
ORDER BY volume DESC;

-- name: q14_room_popularity
-- Study room popularity and the purposes they are booked for
SELECT rm.room_number,
       COUNT(*)                                                              AS bookings,
       ROUND(SUM(f.booking_hours), 1)                                        AS total_hours,
       ROUND(AVG(f.booking_hours), 2)                                        AS avg_hours,
       SUM(CASE WHEN r.resource_category = 'Group Project' THEN 1 ELSE 0 END) AS group_project,
       SUM(CASE WHEN r.resource_category = 'Study'        THEN 1 ELSE 0 END) AS study,
       SUM(CASE WHEN r.resource_category = 'Meeting'      THEN 1 ELSE 0 END) AS meeting
FROM fact_library_usage f
JOIN dim_room rm   ON rm.room_key = f.room_key
JOIN dim_resource r ON r.resource_key = f.resource_key
WHERE f.activity_type = 'Room Booking'
GROUP BY rm.room_number
ORDER BY bookings DESC;

-- name: q15_patron_loans_vs_rooms
-- Correlation input: loans and room bookings per student (used for Pearson r in run_analytics.py)
SELECT p.patron_code,
       SUM(CASE WHEN f.activity_type = 'Book Loan'     THEN 1 ELSE 0 END) AS loans,
       SUM(CASE WHEN f.activity_type = 'Room Booking'  THEN 1 ELSE 0 END) AS room_bookings
FROM fact_library_usage f
JOIN dim_patron p ON p.patron_key = f.patron_key
WHERE p.patron_type IN ('Undergraduate', 'Graduate')
  AND p.masked_student_id <> 'ANONYMOUS'      -- exclude anonymous download patrons
GROUP BY p.patron_code;

-- name: q16_moving_average_3m
-- Level 3 trend: 3-month moving average of monthly events (smooths noise)
WITH monthly AS (
    SELECT d.year, d.month, COUNT(*) AS events
    FROM fact_library_usage f
    JOIN dim_date d ON d.date_key = f.date_key
    GROUP BY d.year, d.month
)
SELECT year, month, events,
       ROUND(AVG(events) OVER (ORDER BY year, month
                               ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 1) AS moving_avg_3m
FROM monthly
ORDER BY year, month;

-- name: q17_drilldown_daily_mar25
-- Level 2 drill-down to the daily level: usage per day in March 2025
SELECT d.full_date, d.day_of_week, SUM(f.quantity) AS usage
FROM fact_library_usage f
JOIN dim_date d ON d.date_key = f.date_key
WHERE d.year = 2025 AND d.month = 3
GROUP BY d.full_date, d.day_of_week
ORDER BY d.full_date;

-- name: q18_digital_vs_physical_share
-- Business question: are digital resources replacing physical books? Monthly share of digital records
WITH monthly AS (
    SELECT d.year, d.month,
           SUM(CASE WHEN f.activity_type = 'Book Loan' THEN 1 ELSE 0 END)         AS physical_loans,
           SUM(CASE WHEN f.activity_type = 'Digital Download' THEN 1 ELSE 0 END)  AS digital_records
    FROM fact_library_usage f
    JOIN dim_date d ON d.date_key = f.date_key
    GROUP BY d.year, d.month
)
SELECT year, month, physical_loans, digital_records,
       ROUND(100.0 * digital_records / NULLIF(physical_loans + digital_records, 0), 1) AS digital_share_pct
FROM monthly
ORDER BY year, month;

-- name: q19_anomaly_months
-- Bonus Q13: months whose activity is more than 2 standard deviations from the average
WITH monthly AS (
    SELECT d.year, d.month, COUNT(*) AS events
    FROM fact_library_usage f
    JOIN dim_date d ON d.date_key = f.date_key
    GROUP BY d.year, d.month
),
stats AS (
    SELECT AVG(events)::numeric AS mean_events, STDDEV_SAMP(events)::numeric AS sd_events FROM monthly
)
SELECT m.year, m.month, m.events,
       ROUND((m.events - s.mean_events) / NULLIF(s.sd_events, 0), 2) AS z_score,
       CASE WHEN ABS((m.events - s.mean_events) / NULLIF(s.sd_events, 0)) > 2
            THEN 'ANOMALY' ELSE 'normal' END AS flag
FROM monthly m CROSS JOIN stats s
ORDER BY m.year, m.month;
