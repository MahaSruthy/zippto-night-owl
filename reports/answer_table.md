# The 12 answers

Every answer was computed twice (SQL below, and separately in pandas inside `src/build.py`); the build fails if they differ.

| # | Question | Answer |
|---|---|---|
| 1 | How many delivered orders are there after cleaning (all 16 weeks)? | **316,981 delivered orders** |
| 2 | Net GMV (GMV minus refunds) by city since launch, ranked. | **1. Bengaluru ₹32,123,771.74; 2. Mumbai ₹29,164,027.49; 3. Gurugram ₹17,017,372.66; 4. Hyderabad ₹16,815,852.52** |
| 3 | Share of orders since launch that are night orders (%). | **16.89% (29,343 of 173,726)** |
| 4 | Average order value (GMV) of night and of day orders since launch. | **Night ₹475.08; Day ₹575.30** |
| 5 | On-time % (delivered within the promised minutes) for night and day orders since launch. | **Night 80.31%; Day 66.58%** |
| 6 | Contribution margin per order for night and day orders since launch. | **Night -₹21.52; Day ₹97.17** |
| 7 | Which city has the most negative contribution margin per night order? | **Hyderabad, at -₹52.14 per night order** |
| 8 | Night repeat rate: of customers with a night order since launch, what % placed 2 or more? | **85.72% (7,687 of 8,968 customers)** |
| 9 | Refund rate (refunded GMV as % of GMV) for night and day orders since launch. | **Night 2.72%; Day 1.81%** |
| 10 | How many duplicate order rows did you remove? | **3,702 rows** |
| 11 | How many raw rows have timestamps in UTC? | **102,224 rows (30.0% of raw)** |
| 12 | Experiment: night orders per assigned user in the free-delivery and control groups since launch, and the % lift. | **Free delivery 0.7467; Control 0.6501; lift +14.85%** |

## Q1. How many delivered orders are there after cleaning (all 16 weeks)?

**316,981 delivered orders**

|   delivered_orders |
|-------------------:|
|             316981 |

```sql
SELECT count(*) AS delivered_orders FROM fact_orders;
```

## Q2. Net GMV (GMV minus refunds) by city since launch, ranked.

**1. Bengaluru ₹32,123,771.74; 2. Mumbai ₹29,164,027.49; 3. Gurugram ₹17,017,372.66; 4. Hyderabad ₹16,815,852.52**

|   rank | city      |         gmv |   refunds |     net_gmv |
|-------:|:----------|------------:|----------:|------------:|
|      1 | Bengaluru | 3.27689e+07 |    645157 | 3.21238e+07 |
|      2 | Mumbai    | 2.97502e+07 |    586163 | 2.9164e+07  |
|      3 | Gurugram  | 1.73517e+07 |    334294 | 1.70174e+07 |
|      4 | Hyderabad | 1.7133e+07  |    317167 | 1.68159e+07 |

```sql
SELECT rank() OVER (ORDER BY sum(gmv-refund_gmv) DESC) AS rank, city,
       sum(gmv) AS gmv, sum(refund_gmv) AS refunds, sum(gmv-refund_gmv) AS net_gmv
FROM fact_orders WHERE since_launch GROUP BY city ORDER BY rank;
```

## Q3. Share of orders since launch that are night orders (%).

**16.89% (29,343 of 173,726)**

|   night_orders |   total_orders |   night_share_pct |
|---------------:|---------------:|------------------:|
|          29343 |         173726 |             16.89 |

```sql
SELECT count(*) FILTER (period='Night') AS night_orders, count(*) AS total_orders,
       round(100.0*count(*) FILTER (period='Night')/count(*),2) AS night_share_pct
FROM fact_orders WHERE since_launch;
```

## Q4. Average order value (GMV) of night and of day orders since launch.

**Night ₹475.08; Day ₹575.30**

| period   |   orders |    aov |
|:---------|---------:|-------:|
| Night    |    29343 | 475.08 |
| Day      |   144383 | 575.3  |

```sql
SELECT period, count(*) AS orders, round(avg(gmv),2) AS aov
FROM fact_orders WHERE since_launch GROUP BY period ORDER BY period DESC;
```

## Q5. On-time % (delivered within the promised minutes) for night and day orders since launch.

**Night 80.31%; Day 66.58%**

| period   |   on_time_pct |   avg_minutes |   promised_minutes |
|:---------|--------------:|--------------:|-------------------:|
| Night    |         80.31 |         12.51 |                 15 |
| Day      |         66.58 |          9.12 |                 10 |

```sql
SELECT period, round(100.0*avg(on_time::INT),2) AS on_time_pct, round(avg(delivered_minutes),2) AS avg_minutes,
       round(avg(promised_minutes),1) AS promised_minutes
FROM fact_orders WHERE since_launch GROUP BY period ORDER BY period DESC;
```

## Q6. Contribution margin per order for night and day orders since launch.

**Night -₹21.52; Day ₹97.17**

| period   |   orders |   net_revenue_per_order |   rider_per_order |   packaging_per_order |   store_per_order |   margin_per_order |      total_margin |
|:---------|---------:|------------------------:|------------------:|----------------------:|------------------:|-------------------:|------------------:|
| Night    |    29343 |                  113.71 |             58    |                     7 |             70.23 |             -21.52 | -631513           |
| Day      |   144383 |                  138.99 |             34.81 |                     7 |              0    |              97.17 |       1.40303e+07 |

```sql
-- Store cost is taken from store_nights (all 16 stores x 56 nights), so empty nights are charged too
WITH o AS (SELECT period, count(*) AS orders, sum(net_revenue) AS net_revenue, sum(rider_cost) AS rider,
                  sum(packaging_cost) AS packaging FROM fact_orders WHERE since_launch GROUP BY period),
     s AS (SELECT 'Night' AS period, sum(store_cost) AS store FROM store_nights)
SELECT period, orders, round(net_revenue/orders,2) AS net_revenue_per_order, round(rider/orders,2) AS rider_per_order,
       round(packaging/orders,2) AS packaging_per_order, round(coalesce(store,0)/orders,2) AS store_per_order,
       round((net_revenue-rider-packaging-coalesce(store,0))/orders,2) AS margin_per_order,
       round(net_revenue-rider-packaging-coalesce(store,0),0) AS total_margin
FROM o LEFT JOIN s USING (period) ORDER BY period DESC;
```

## Q7. Which city has the most negative contribution margin per night order?

**Hyderabad, at -₹52.14 per night order**

| city      |   night_orders |   orders_per_store_night |   margin_before_store |   store_cost_per_order |   margin_per_night_order |   total_margin |
|:----------|---------------:|-------------------------:|----------------------:|-----------------------:|-------------------------:|---------------:|
| Hyderabad |           5061 |                     22.6 |                 49.65 |                 101.8  |                   -52.14 |        -263896 |
| Gurugram  |           5239 |                     23.4 |                 47.68 |                  98.34 |                   -50.65 |        -265380 |
| Mumbai    |           8973 |                     40.1 |                 48.01 |                  57.42 |                    -9.41 |         -84422 |
| Bengaluru |          10070 |                     45   |                 49.39 |                  51.16 |                    -1.77 |         -17816 |

```sql
WITH o AS (SELECT city, count(*) AS night_orders, sum(margin_before_store) AS m
           FROM fact_orders WHERE since_launch AND period='Night' GROUP BY city),
     s AS (SELECT city, sum(store_cost) AS store, count(*) AS store_nights FROM store_nights GROUP BY city)
SELECT city, night_orders, round(night_orders/store_nights,1) AS orders_per_store_night,
       round(m/night_orders,2) AS margin_before_store, round(store/night_orders,2) AS store_cost_per_order,
       round((m-store)/night_orders,2) AS margin_per_night_order, round(m-store,0) AS total_margin
FROM o JOIN s USING (city) ORDER BY margin_per_night_order;
```

## Q8. Night repeat rate: of customers with a night order since launch, what % placed 2 or more?

**85.72% (7,687 of 8,968 customers)**

|   night_customers |   repeat_customers |   night_repeat_rate_pct |
|------------------:|-------------------:|------------------------:|
|              8968 |               7687 |                   85.72 |

```sql
WITH u AS (SELECT customer_id, count(*) AS n FROM fact_orders WHERE since_launch AND period='Night' GROUP BY 1)
SELECT count(*) AS night_customers, count(*) FILTER (n>=2) AS repeat_customers,
       round(100.0*count(*) FILTER (n>=2)/count(*),2) AS night_repeat_rate_pct FROM u;
```

## Q9. Refund rate (refunded GMV as % of GMV) for night and day orders since launch.

**Night 2.72%; Day 1.81%**

| period   |         gmv |     refunded_gmv |   refund_rate_pct |
|:---------|------------:|-----------------:|------------------:|
| Night    | 1.39402e+07 | 378998           |              2.72 |
| Day      | 8.30637e+07 |      1.50378e+06 |              1.81 |

```sql
-- Refund belongs to the period of the ORIGINAL order (refund rows are stamped 6 hours later)
SELECT period, sum(gmv) AS gmv, sum(refund_gmv) AS refunded_gmv,
       round(100.0*sum(refund_gmv)/sum(gmv),2) AS refund_rate_pct
FROM fact_orders WHERE since_launch GROUP BY period ORDER BY period DESC;
```

## Q10. How many duplicate order rows did you remove?

**3,702 rows**

|   raw_rows |   rows_after |   duplicate_rows_removed |
|-----------:|-------------:|-------------------------:|
|     340249 |       336547 |                     3702 |

```sql
SELECT (SELECT count(*) FROM raw_orders) AS raw_rows, (SELECT count(*) FROM deduped_orders) AS rows_after,
       (SELECT count(*)-count(DISTINCT order_id) FROM raw_orders) AS duplicate_rows_removed;
```

## Q11. How many raw rows have timestamps in UTC?

**102,224 rows (30.0% of raw)**

|   utc_rows |   pct_of_raw |
|-----------:|-------------:|
|     102224 |           30 |

```sql
SELECT count(*) AS utc_rows, round(100.0*count(*)/(SELECT count(*) FROM raw_orders),1) AS pct_of_raw
FROM raw_orders WHERE created_at LIKE '%Z';
```

## Q12. Experiment: night orders per assigned user in the free-delivery and control groups since launch, and the % lift.

**Free delivery 0.7467; Control 0.6501; lift +14.85%**

|   free_users |   free_night_orders |   free_per_user |   control_users |   control_night_orders |   control_per_user |   lift_pct |
|-------------:|--------------------:|----------------:|----------------:|-----------------------:|-------------------:|-----------:|
|        21098 |               15754 |          0.7467 |           20902 |                  13589 |             0.6501 |      14.85 |

```sql
WITH g AS (SELECT experiment_group, count(*) AS assigned_users, sum(night_orders) AS night_orders,
                  sum(night_orders)/count(*) AS per_user FROM user_experiment GROUP BY 1)
SELECT f.assigned_users AS free_users, f.night_orders AS free_night_orders, round(f.per_user,4) AS free_per_user,
       c.assigned_users AS control_users, c.night_orders AS control_night_orders, round(c.per_user,4) AS control_per_user,
       round(100.0*(f.per_user/c.per_user-1),2) AS lift_pct
FROM g f JOIN g c ON f.experiment_group='free_delivery' AND c.experiment_group='control';
```
