-- M2: unit economics. Formula from cost_sheet.json:
--   net revenue = 22% x (GMV - discount) + delivery fee
--   contribution = net revenue - rider cost(hour) - Rs 7 packaging - night store cost share
CREATE OR REPLACE TABLE cost_params AS SELECT * FROM read_json_auto('data/raw/cost_sheet.json');
CREATE OR REPLACE TABLE rider_cost AS
  SELECT CAST(hour AS INT) AS hour_ist, CAST(rider_cost_per_order AS DOUBLE) AS rider_cost
  FROM read_csv('data/raw/cost_rider_by_hour.csv');
CREATE OR REPLACE TABLE stores AS SELECT * FROM read_csv('data/raw/stores.csv');
CREATE OR REPLACE TABLE customers AS
  SELECT c.*, e.experiment_group FROM read_csv('data/raw/customers.csv') c
  LEFT JOIN read_csv('data/raw/experiment_assignment.csv') e USING (customer_id);

-- Every night-enabled store x every night since launch, INCLUDING nights with no orders
CREATE OR REPLACE TABLE store_nights AS
SELECT s.store_id, s.city, CAST(d.d AS DATE) AS night_date,
       (SELECT night_store_cost_per_store_per_night_inr FROM cost_params) AS store_cost,
       count(o.order_id) AS night_orders
FROM stores s
CROSS JOIN generate_series(TIMESTAMP '2026-09-28', TIMESTAMP '2026-11-22', INTERVAL 1 DAY) d(d)
LEFT JOIN clean_orders o ON o.store_id=s.store_id AND o.order_date=CAST(d.d AS DATE) AND o.period='Night' AND o.since_launch
WHERE s.night_enabled
GROUP BY ALL;

CREATE OR REPLACE TABLE fact_orders AS
SELECT o.*, c.experiment_group,
       CASE WHEN hour_ist<4 THEN '00-04 Night' WHEN hour_ist<8 THEN '04-08 Early'
            WHEN hour_ist<12 THEN '08-12 Morning' WHEN hour_ist<16 THEN '12-16 Afternoon'
            WHEN hour_ist<20 THEN '16-20 Evening' ELSE '20-24 Late' END AS hour_band,
       CAST(o.gmv-o.discount AS DOUBLE)*p.gross_margin_on_goods + CAST(o.delivery_fee AS DOUBLE) AS net_revenue,
       rc.rider_cost, p.packaging_cost_per_order AS packaging_cost,
       CASE WHEN o.period='Night' AND o.since_launch THEN sn.store_cost/sn.night_orders ELSE 0 END AS store_cost,
       o.delivered_minutes <= o.promised_minutes AS on_time
FROM clean_orders o CROSS JOIN cost_params p
JOIN rider_cost rc USING (hour_ist)
LEFT JOIN customers c USING (customer_id)
LEFT JOIN store_nights sn ON sn.store_id=o.store_id AND sn.night_date=o.order_date AND o.period='Night';
ALTER TABLE fact_orders ADD COLUMN margin_before_store DOUBLE;
ALTER TABLE fact_orders ADD COLUMN margin DOUBLE;
UPDATE fact_orders SET margin_before_store = net_revenue-rider_cost-packaging_cost,
                       margin = net_revenue-rider_cost-packaging_cost-store_cost;

-- One row per assigned customer, zero-order customers included (experiment unit)
CREATE OR REPLACE TABLE user_experiment AS
SELECT c.customer_id, c.city, c.signup_date, c.experiment_group,
  count(*) FILTER (f.since_launch AND f.period='Night') AS night_orders,
  count(*) FILTER (f.since_launch AND f.period='Day') AS day_orders,
  count(*) FILTER (NOT f.since_launch) AS pre_orders,
  coalesce(sum(f.gmv) FILTER (NOT f.since_launch),0)::DOUBLE AS pre_gmv,
  coalesce(sum(f.gmv) FILTER (f.since_launch AND f.period='Night'),0)::DOUBLE AS night_gmv,
  coalesce(sum(f.margin_before_store) FILTER (f.since_launch AND f.period='Night'),0) AS night_margin,
  coalesce(sum(f.margin_before_store) FILTER (f.since_launch AND f.period='Day'),0) AS day_margin
FROM customers c LEFT JOIN fact_orders f USING (customer_id)
GROUP BY ALL;
