SELECT rank() OVER (ORDER BY sum(gmv-refund_gmv) DESC) AS rank, city,
       sum(gmv) AS gmv, sum(refund_gmv) AS refunds, sum(gmv-refund_gmv) AS net_gmv
FROM fact_orders WHERE since_launch GROUP BY city ORDER BY rank;
