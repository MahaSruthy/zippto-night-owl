WITH g AS (SELECT experiment_group, count(*) AS assigned_users, sum(night_orders) AS night_orders,
                  sum(night_orders)/count(*) AS per_user FROM user_experiment GROUP BY 1)
SELECT f.assigned_users AS free_users, f.night_orders AS free_night_orders, round(f.per_user,4) AS free_per_user,
       c.assigned_users AS control_users, c.night_orders AS control_night_orders, round(c.per_user,4) AS control_per_user,
       round(100.0*(f.per_user/c.per_user-1),2) AS lift_pct
FROM g f JOIN g c ON f.experiment_group='free_delivery' AND c.experiment_group='control';
