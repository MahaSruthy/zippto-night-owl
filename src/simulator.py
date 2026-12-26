"""Decision Lab engine: what would the last 8 weeks have looked like under different choices?

Demand under "free" and "paid" delivery is not a guess: it is scaled from the two randomised groups.
Only the order-change slider is an assumption the user makes."""
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CITIES = ['Bengaluru', 'Mumbai', 'Gurugram', 'Hyderabad']
NIGHTS, STORES, RIDER, STORE = 56, 4, 58.0, 2300.0
REFUND = {'Leave out (cost sheet)': 0.0, 'Lose the 22% margin': 0.22, 'Lose the full amount': 1.0}

def base_table(con):
    """One row per city and experiment group. Written by build.py."""
    return con.execute("""SELECT u.city, u.experiment_group, count(*) AS users, sum(u.night_orders)::DOUBLE AS orders,
        sum(u.night_margin) AS margin, var_samp(u.night_margin) AS margin_var,
        (SELECT coalesce(sum(f.refund_gmv),0)::DOUBLE FROM fact_orders f WHERE f.since_launch AND f.period='Night'
          AND f.city=u.city AND f.experiment_group=u.experiment_group) AS refunds
        FROM user_experiment u GROUP BY 1,2 ORDER BY 1,2""").df()

def load(): return pd.read_csv(ROOT/'data/processed/scenario_base.csv')

def simulate(base, fee='today', cities=CITIES, store_cost=STORE, rider_cost=RIDER, order_change=0.0, refund_share=0.0):
    """fee: 'today' (half free, half paid) | 'paid' (everyone pays Rs 25) | 'free'. Returns one row per city."""
    if fee not in ('today', 'paid', 'free'): raise ValueError("fee must be today, paid or free")
    rows = []
    for c in CITIES:
        b = base[base.city == c].set_index('experiment_group'); users = b.users.sum()
        if fee == 'today': o, m, r, se = b.orders.sum(), b.margin.sum(), b.refunds.sum(), 0.0       # what happened, no estimate
        else:
            g = b.loc['control' if fee == 'paid' else 'free_delivery']; k = users/g.users
            o, m, r, se = g.orders*k, g.margin*k, g.refunds*k, np.sqrt(g.margin_var/g.users)*users
        x = 1+order_change; o, m, r, se = o*x, m*x, r*x, se*x
        per = (m-(rider_cost-RIDER)*o-refund_share*r)/o if o else 0.0
        on = c in cities; store = store_cost*STORES*NIGHTS
        rows.append(dict(city=c, open=on, orders=o if on else 0.0, orders_per_store=o/(STORES*NIGHTS) if on else 0.0, margin_before_store=per,
                         breakeven=store_cost/per if per > 0 else np.inf, margin=per*o-store if on else 0.0, half_width=1.96*se if on else 0.0))
    return pd.DataFrame(rows)

def total(d): return float(d.margin.sum()), float(np.sqrt((d.half_width**2).sum()))
