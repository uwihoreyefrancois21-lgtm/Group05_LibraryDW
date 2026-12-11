---
title: "Database Setup: 03_Database_Files"
---

# Overview

These files create the PostgreSQL warehouse `library_dw`. Run them in order. The ETL in `04_ETL_Files` runs them automatically, so manual setup is only needed for a separate test copy.

| File | Purpose |
|---|---|
| `01_create_database.sql` | Documents the database creation step (the database is created in pgAdmin) |
| `02_create_staging_tables.sql` | Staging tables `stg_*` and the error log |
| `03_create_dimension_tables.sql` | Dimension tables and the four time slots |
| `04_create_fact_tables.sql` | Fact table `fact_library_usage` and the audit log |
| `05_create_indexes.sql` | Indexes on the columns queries filter by |
| `sample_data.sql` | 15 real rows and the dimension rows they use, for testing |

# Step 1: create the database

In pgAdmin, open a Query Tool on the `postgres` database and run:

```sql
CREATE DATABASE library_dw;
```

# Step 2: create the structure

The ETL runs files 01 to 05 automatically. To run them by hand, open a Query Tool on `library_dw` and run each file in order.

# Step 3 (optional): load sample data for testing

Run `sample_data.sql` only in a **new, empty test database**, after files 01 to 05. Do not run it in `library_dw` before the ETL, because the sample keys would conflict with ETL-generated keys.

To test:

```sql
CREATE DATABASE library_sample_test;
```

Run files 01 to 05 and then `sample_data.sql` in that database. The result should be 15 rows in `fact_library_usage`. Drop the test database afterwards.

# Step 4: load the real data

Use the ETL, not the sample file:

```bat
python 04_ETL_Files\etl_pipeline.py
```

The database should then contain 4,500 rows in `fact_library_usage`.

# Checks

```sql
SELECT COUNT(*) FROM fact_library_usage;            -- 4500
SELECT COUNT(*) FROM dim_department;                -- 6 (including UNK)
SELECT * FROM v_usage_masked LIMIT 10;              -- masked analyst view
```
