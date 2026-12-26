SELECT count(*) FILTER (period='Night') AS night_orders, count(*) AS total_orders,
       round(100.0*count(*) FILTER (period='Night')/count(*),2) AS night_share_pct
FROM fact_orders WHERE since_launch;
