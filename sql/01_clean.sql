-- M1: raw -> clean. Every step is a view/table so each count can be audited.
CREATE OR REPLACE TABLE raw_orders AS
SELECT * FROM read_csv('data/raw/orders.csv.gz', header=true, all_varchar=true, nullstr='');

-- 1. Types, one city spelling, one clock (legacy_pos is stamped in UTC, app in IST)
CREATE OR REPLACE TABLE typed_orders AS
SELECT order_id, customer_id, store_id, rider_id,
       CASE lower(trim(city))
            WHEN 'blr' THEN 'Bengaluru' WHEN 'bangalore' THEN 'Bengaluru' WHEN 'bengaluru' THEN 'Bengaluru'
            WHEN 'bombay' THEN 'Mumbai' WHEN 'mumbai' THEN 'Mumbai'
            WHEN 'gurgaon' THEN 'Gurugram' WHEN 'gurugram' THEN 'Gurugram'
            WHEN 'hyd' THEN 'Hyderabad' WHEN 'hyderabad' THEN 'Hyderabad' END AS city,
       CASE WHEN created_at LIKE '%Z'
            THEN CAST(replace(rtrim(created_at,'Z'),'T',' ') AS TIMESTAMP) + INTERVAL 330 MINUTE
            ELSE CAST(created_at AS TIMESTAMP) END AS ts_ist,
       source_system, status, CAST(gmv AS DECIMAL(12,2)) AS gmv,
       CAST(discount AS DECIMAL(12,2)) AS discount, CAST(delivery_fee AS DECIMAL(12,2)) AS delivery_fee,
       promo_code, CAST(promised_minutes AS INT) AS promised_minutes,
       CAST(delivered_minutes AS DOUBLE) AS delivered_minutes, CAST(is_test AS BOOLEAN) AS is_test
FROM raw_orders;

-- 2. Duplicates: same order_id exported by both systems. After steps above the copies are identical.
CREATE OR REPLACE TABLE deduped_orders AS
SELECT * FROM typed_orders
QUALIFY row_number() OVER (PARTITION BY order_id ORDER BY source_system) = 1;

-- 3. Test orders out. 4. Refund rows (negative, id = <order_id>-R) moved onto their original order.
CREATE OR REPLACE TABLE refunds AS
SELECT regexp_replace(order_id,'-R$','') AS order_id, -gmv AS refund_gmv, ts_ist AS refund_ts_ist
FROM deduped_orders WHERE status='REFUNDED' AND NOT is_test;

-- 5. Delivered orders only. Night/day comes from the ORDER time, never from the refund time.
CREATE OR REPLACE TABLE clean_orders AS
SELECT o.* EXCLUDE (is_test, status),
       coalesce(r.refund_gmv,0) AS refund_gmv,
       hour(o.ts_ist) AS hour_ist,
       CASE WHEN hour(o.ts_ist)<4 THEN 'Night' ELSE 'Day' END AS period,
       CAST(o.ts_ist AS DATE) AS order_date,
       CAST(floor(date_diff('day', DATE '2026-08-03', CAST(o.ts_ist AS DATE))/7)+1 AS INT) AS week,
       o.ts_ist >= TIMESTAMP '2026-09-28 00:00:00' AS since_launch
FROM deduped_orders o LEFT JOIN refunds r USING (order_id)
WHERE o.status='DELIVERED' AND NOT o.is_test;
