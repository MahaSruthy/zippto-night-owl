-- Store cost is taken from store_nights (all 16 stores x 56 nights), so empty nights are charged too
WITH o AS (SELECT period, count(*) AS orders, sum(net_revenue) AS net_revenue, sum(rider_cost) AS rider,
                  sum(packaging_cost) AS packaging FROM fact_orders WHERE since_launch GROUP BY period),
     s AS (SELECT 'Night' AS period, sum(store_cost) AS store FROM store_nights)
SELECT period, orders, round(net_revenue/orders,2) AS net_revenue_per_order, round(rider/orders,2) AS rider_per_order,
       round(packaging/orders,2) AS packaging_per_order, round(coalesce(store,0)/orders,2) AS store_per_order,
       round((net_revenue-rider-packaging-coalesce(store,0))/orders,2) AS margin_per_order,
       round(net_revenue-rider-packaging-coalesce(store,0),0) AS total_margin
FROM o LEFT JOIN s USING (period) ORDER BY period DESC;
