SELECT count(*) AS utc_rows, round(100.0*count(*)/(SELECT count(*) FROM raw_orders),1) AS pct_of_raw
FROM raw_orders WHERE created_at LIKE '%Z';
