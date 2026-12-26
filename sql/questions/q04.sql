SELECT period, count(*) AS orders, round(avg(gmv),2) AS aov
FROM fact_orders WHERE since_launch GROUP BY period ORDER BY period DESC;
