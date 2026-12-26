WITH o AS (SELECT city, count(*) AS night_orders, sum(margin_before_store) AS m
           FROM fact_orders WHERE since_launch AND period='Night' GROUP BY city),
     s AS (SELECT city, sum(store_cost) AS store, count(*) AS store_nights FROM store_nights GROUP BY city)
SELECT city, night_orders, round(night_orders/store_nights,1) AS orders_per_store_night,
       round(m/night_orders,2) AS margin_before_store, round(store/night_orders,2) AS store_cost_per_order,
       round((m-store)/night_orders,2) AS margin_per_night_order, round(m-store,0) AS total_margin
FROM o JOIN s USING (city) ORDER BY margin_per_night_order;
