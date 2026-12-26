SELECT (SELECT count(*) FROM raw_orders) AS raw_rows, (SELECT count(*) FROM deduped_orders) AS rows_after,
       (SELECT count(*)-count(DISTINCT order_id) FROM raw_orders) AS duplicate_rows_removed;
