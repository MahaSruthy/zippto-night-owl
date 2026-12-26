-- Refund belongs to the period of the ORIGINAL order (refund rows are stamped 6 hours later)
SELECT period, sum(gmv) AS gmv, sum(refund_gmv) AS refunded_gmv,
       round(100.0*sum(refund_gmv)/sum(gmv),2) AS refund_rate_pct
FROM fact_orders WHERE since_launch GROUP BY period ORDER BY period DESC;
