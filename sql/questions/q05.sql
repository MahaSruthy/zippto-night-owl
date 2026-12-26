SELECT period, round(100.0*avg(on_time::INT),2) AS on_time_pct, round(avg(delivered_minutes),2) AS avg_minutes,
       round(avg(promised_minutes),1) AS promised_minutes
FROM fact_orders WHERE since_launch GROUP BY period ORDER BY period DESC;
