"""Experiment readout, decision scenarios and bonus analyses. Called by build.py."""
import numpy as np, pandas as pd
from scipy import stats

Z = stats.norm.ppf(.975)

def welch(a, b):
    """free minus control with 95% CI and p-value; ratio lift CI by delta method."""
    ma, mb = a.mean(), b.mean(); va, vb = a.var(ddof=1)/len(a), b.var(ddof=1)/len(b)
    d, se = ma-mb, np.sqrt(va+vb)
    out = dict(free=ma, control=mb, diff=d, lo=d-Z*se, hi=d+Z*se, p=2*stats.norm.sf(abs(d/se)))
    if mb > 0 and ma > 0:
        r = ma/mb; s = r*np.sqrt(va/ma**2+vb/mb**2)
        out |= dict(lift=100*(r-1), lift_lo=100*(r-1-Z*s), lift_hi=100*(r-1+Z*s))
    return {k: float(v) for k, v in out.items()}

def ratio(num, den):
    """Ratio of sums with the customer as the cluster (delta method): returns estimate, variance."""
    r = num.sum()/den.sum(); e = num-r*den
    return r, len(e)*e.var(ddof=1)/den.sum()**2

def ratio_test(f, c, num, den):
    a, va = ratio(f[num], f[den]); b, vb = ratio(c[num], c[den]); d, se = a-b, np.sqrt(va+vb)
    s = a/b*np.sqrt(va/a**2+vb/b**2) if a > 0 and b > 0 else np.nan
    return {k: float(v) for k, v in dict(free=a, control=b, diff=d, lo=d-Z*se, hi=d+Z*se, p=2*stats.norm.sf(abs(d/se)),
            lift=100*(a/b-1), lift_lo=100*(a/b-1-Z*s), lift_hi=100*(a/b-1+Z*s)).items()}

def experiment(con):
    u = con.execute("SELECT * FROM user_experiment ORDER BY customer_id").df()
    for col in ['night_orders','day_orders','pre_orders']: u[col] = u[col].astype(float)
    u['converted'] = (u.night_orders > 0).astype(float); u['repeat'] = (u.night_orders > 1).astype(float)
    u['tenure'] = (pd.Timestamp('2026-09-28')-pd.to_datetime(u.signup_date)).dt.days.astype(float)
    u['total_margin'] = u.night_margin+u.day_margin
    f, c = u[u.experiment_group == 'free_delivery'], u[u.experiment_group == 'control']
    fee = con.execute("""SELECT experiment_group g, delivery_fee::DOUBLE fee, count(*) n FROM fact_orders
                     WHERE since_launch AND period='Night' GROUP BY 1,2 ORDER BY 1,2""").df()
    checks = {
        'srm': dict(free=len(f), control=len(c), p=float(stats.chisquare([len(f), len(c)]).pvalue)),
        'city_mix_p': float(stats.chi2_contingency(pd.crosstab(u.city, u.experiment_group))[1]),
        'pre_orders': welch(f.pre_orders, c.pre_orders), 'pre_gmv': welch(f.pre_gmv, c.pre_gmv),
        'tenure_days': welch(f.tenure, c.tenure), 'fees_charged': fee.to_dict('records')}
    effects = {
        'conversion': welch(f.converted, c.converted), 'night_orders_per_user': welch(f.night_orders, c.night_orders),
        'orders_per_night_customer': ratio_test(f, c, 'night_orders', 'converted'),
        'repeat_among_night_customers': ratio_test(f, c, 'repeat', 'converted'),
        'night_aov': ratio_test(f, c, 'night_gmv', 'night_orders'),
        'margin_per_night_order': ratio_test(f, c, 'night_margin', 'night_orders'),
        'night_margin_per_user': welch(f.night_margin, c.night_margin),
        'day_orders_per_user': welch(f.day_orders, c.day_orders),
        'total_margin_per_user': welch(f.total_margin, c.total_margin)}
    # Robustness: bootstrap of the headline lift, and regression adjustment on pre-period behaviour + city
    rng = np.random.default_rng(7); fa, ca = f.night_orders.values, c.night_orders.values
    boot = [fa[rng.integers(0, len(fa), len(fa))].mean()/ca[rng.integers(0, len(ca), len(ca))].mean()-1 for _ in range(2000)]
    import statsmodels.formula.api as smf
    u['treat'] = (u.experiment_group == 'free_delivery').astype(int)
    m = smf.ols('night_orders ~ treat + pre_orders + pre_gmv + tenure + C(city)', u).fit(cov_type='HC1')
    robust = dict(boot_lo=float(100*np.quantile(boot, .025)), boot_hi=float(100*np.quantile(boot, .975)),
                  adj_diff=float(m.params['treat']), adj_lo=float(m.conf_int().loc['treat', 0]), adj_hi=float(m.conf_int().loc['treat', 1]))
    # Novelty: user x week matrix with zeros kept
    w = con.execute("SELECT customer_id, week, count(*) n FROM fact_orders WHERE since_launch AND period='Night' GROUP BY 1,2").df()
    W = w.pivot(index='customer_id', columns='week', values='n').reindex(u.customer_id).fillna(0); t = u.treat.values == 1
    weekly = pd.DataFrame([dict(week=int(k), **welch(W[k][t], W[k][~t])) for k in W.columns])
    x = np.arange(8)-3.5; slope = pd.Series((W.values@x)/(x@x))
    early, late = W[[9,10,11,12]].sum(axis=1), W[[13,14,15,16]].sum(axis=1)
    novelty = dict(slope=welch(slope[t], slope[~t]), first4=welch(early[t], early[~t]), last4=welch(late[t], late[~t]),
                   last2=welch(W[[15,16]].sum(axis=1)[t], W[[15,16]].sum(axis=1)[~t]))
    by_city = pd.DataFrame([dict(city=k, **welch(g[g.treat == 1].night_orders, g[g.treat == 0].night_orders)) for k, g in u.groupby('city')])
    e = effects; n = len(f)
    extra = e['night_orders_per_user']['diff']*n
    cost = dict(extra_orders=extra, margin_lost=-e['night_margin_per_user']['diff']*n,
                margin_lost_lo=-e['night_margin_per_user']['hi']*n, margin_lost_hi=-e['night_margin_per_user']['lo']*n,
                fee_forgone=float(f.night_orders.sum()*25), cost_per_extra_order=-e['night_margin_per_user']['diff']/e['night_orders_per_user']['diff'])
    return dict(checks=checks, effects=effects, robust=robust, novelty=novelty, cost=cost), weekly, by_city, u

def scenarios(con):
    """What each city earns if everyone pays the Rs 25 fee, estimated from the randomised control group."""
    d = con.execute("""
      WITH a AS (SELECT city, count(*) users, sum(night_orders) all_orders, sum(night_margin) all_margin,
                 count(*) FILTER (experiment_group='control') cu, sum(night_orders) FILTER (experiment_group='control') co,
                 sum(night_margin) FILTER (experiment_group='control') cm FROM user_experiment GROUP BY 1),
           s AS (SELECT city, sum(store_cost) store, count(*) sn FROM store_nights GROUP BY 1)
      SELECT * FROM a JOIN s USING(city) ORDER BY city""").df().astype({k: float for k in ['users','all_orders','cu','co','sn']})
    u = con.execute("SELECT city, night_margin FROM user_experiment WHERE experiment_group='control'").df()
    d['actual_margin'] = d.all_margin-d.store; d['fee_orders'] = d.co/d.cu*d.users
    d['fee_margin'] = d.cm/d.cu*d.users-d.store
    se = u.groupby('city').night_margin.agg(lambda x: x.std()/np.sqrt(len(x))).reindex(d.city).values*d.users
    d['fee_lo'], d['fee_hi'] = d.fee_margin-Z*se, d.fee_margin+Z*se
    d['margin_per_paid_order'] = d.cm/d.co; d['actual_density'] = d.all_orders/d.sn; d['fee_density'] = d.fee_orders/d.sn
    d['breakeven_density_paid'] = 2300/d.margin_per_paid_order; d['breakeven_density_now'] = 2300/(d.all_margin/d.all_orders)
    return d

def day_halo(u):
    """Bonus: do night users order more by day? Compare with their own pre-launch rate (difference in differences)."""
    n, o = u[u.converted == 1], u[u.converted == 0]
    ch = lambda g: g.day_orders-g.pre_orders      # 8 weeks after minus 8 weeks before (no night orders existed before)
    return dict(night_pre=float(n.pre_orders.mean()), night_post=float(n.day_orders.mean()),
                other_pre=float(o.pre_orders.mean()), other_post=float(o.day_orders.mean()),
                did=welch(ch(n), ch(o)))

def forecast(con):
    """Bonus: 28-day night demand per city. Model chosen by rolling backtest."""
    from statsmodels.tsa.holtwinters import ExponentialSmoothing as ES
    d = con.execute("SELECT night_date ds, city, sum(night_orders)::DOUBLE y FROM store_nights GROUP BY ALL ORDER BY 1").df()
    P = d.pivot(index='ds', columns='city', values='y').asfreq('D'); P['All cities'] = P.sum(axis=1)
    models = {
      'Same day last week': lambda y, h: np.resize(y.values[-7:], h),
      'Weekday mean, last 4 weeks': lambda y, h: np.resize(y[-28:].values.reshape(4, 7).mean(0), h),
      'Level x weekday': lambda y, h: (lambda s: y[-14:].mean()*np.resize(s, h))((y[-28:].values.reshape(4, 7).mean(0))/y[-28:].mean()),
      'Holt-Winters, damped': lambda y, h: ES(y, trend='add', damped_trend=True, seasonal='add', seasonal_periods=7, initialization_method='estimated').fit().forecast(h).values}
    rows, res = [], {}
    for k, fn in models.items():
        err = []
        for cut in (28, 35, 42):
            y = P['All cities']; h = min(14, 56-cut); a = y[cut:cut+h].values; p = fn(y[:cut], h); err += list((a-p)/p)
        rows.append(dict(model=k, wape=100*np.mean(np.abs(err)))); res[k] = err
    bt = pd.DataFrame(rows).sort_values('wape'); best = bt.model.iloc[0]
    idx = pd.date_range(P.index[-1]+pd.Timedelta(days=1), periods=28); out = []
    for col in P:
        y = P[col]; p = models[best](y, 28)
        e = []
        for cut in (28, 35, 42): q = models[best](y[:cut], 14); e += list((y[cut:cut+14].values-q)/q)
        s = np.std(e)
        out += [dict(date=i, city=col, forecast=v, lo=v*(1-Z*s), hi=v*(1+Z*s)) for i, v in zip(idx, p)]
    hist = P.reset_index().melt('ds', var_name='city', value_name='orders').rename(columns={'ds': 'date'})
    return pd.DataFrame(out), hist, bt
