WITH u AS (SELECT customer_id, count(*) AS n FROM fact_orders WHERE since_launch AND period='Night' GROUP BY 1)
SELECT count(*) AS night_customers, count(*) FILTER (n>=2) AS repeat_customers,
       round(100.0*count(*) FILTER (n>=2)/count(*),2) AS night_repeat_rate_pct FROM u;
