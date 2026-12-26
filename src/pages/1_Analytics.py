"""Analytics: filters, KPIs, margin, experiment, forecast."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import *

page("Analytics")
st.title("Analytics")
downloads((("Executive summary (PDF)", 'CFO_memo.pdf', 'application/pdf'), ("Detailed analytics (PDF)", 'Analytics.pdf', 'application/pdf')))
st.caption("Every tab below also shows its own PDF report. PDFs cover weeks 9 to 16 for all cities, so the filters do not change them.")
sc, wk, exp = out('scenarios').set_index('city'), out('experiment_weekly'), out('experiment.json')
with st.sidebar:
    st.header("Filters")
    fc = st.multiselect("City", CITY, placeholder="All cities"); fb = st.multiselect("Hour band", BANDS, placeholder="All hours")
    fw = st.slider("Week", 1, 16, (9, 16), help="Night delivery launched in week 9 (28 September 2026)"); fg = st.multiselect("Experiment group", list(GROUPS), placeholder="Both groups")
    st.caption("Filters apply to the Overview and Margin tabs. Night is 00:00 to 04:00 IST. Weeks 1 to 8 are before launch.")
lst = lambda v: ','.join(f"'{x}'" for x in v)
W = f"week BETWEEN {fw[0]} AND {fw[1]}"+(f" AND city IN ({lst(fc)})" if fc else '')+(f" AND hour_band IN ({lst(fb)})" if fb else '')+(f" AND experiment_group IN ({lst(GROUPS[g] for g in fg)})" if fg else '')

tabs = st.tabs(["Overview", "Margin", "Experiment", "Forecast and habit"])

with tabs[0]:
    k = q(f"""SELECT count(*) n, sum(gmv)::DOUBLE gmv, sum(gmv-refund_gmv)::DOUBLE net, avg(gmv)::DOUBLE aov, avg(margin) m, sum(margin) tm, 100*avg(on_time::INT) ot, 100.0*sum(refund_gmv)::DOUBLE/sum(gmv)::DOUBLE rf,
              100.0*count(*) FILTER (period='Night')/count(*) ns FROM fact_orders WHERE {W}""").iloc[0]
    if not k.n: st.info("No orders match these filters. Night orders only exist from week 9."); 
    else:
        rp = q(f"SELECT 100.0*count(*) FILTER (n>1)/count(*) r, count(*) c FROM (SELECT customer_id, count(*) n FROM fact_orders WHERE {W} GROUP BY 1)").iloc[0]
        kpis([("Delivered orders", f"{int(k.n):,}", f"{k.ns:.1f}% at night", 0), ("GMV", big(k.gmv), f"{big(k.net)} after refunds", 0), ("Average order value", rs(k.aov), f"{k.rf:.2f}% of GMV refunded", 0),
              ("Margin per order", rs(k.m), f"{big(k.tm)} in total", k.m < 0), ("Repeat rate", f"{rp.r:.1f}%", f"of {int(rp.c):,} customers", 0), ("On-time", f"{k.ot:.1f}%", "within promised time", 0)], per_row=3)
        st.write("")
        a, b = st.columns([3, 2])
        d = q(f"SELECT week, period, count(*) n, avg(margin) m FROM fact_orders WHERE {W} GROUP BY ALL ORDER BY 1")
        with a:
            f = go.Figure()
            for p, c in (('Day', DAY), ('Night', NIGHT)):
                x = d[d.period == p]
                if len(x): f.add_bar(x=x.week, y=x.n, name=p, marker=dict(color=c, line=dict(color='#0b1d33', width=1.5)), hovertemplate='Week %{x}: %{y:,} orders<extra>'+p+'</extra>')
            style(f, title="Orders by week", x="Week").update_layout(barmode='stack'); f.update_xaxes(dtick=1); show(f)
        with b:
            d2 = q(f"SELECT city, avg(margin) m FROM fact_orders WHERE {W} GROUP BY 1 ORDER BY 2 DESC")
            show(style(bars(d2.city, d2.m, [BAD if v < 0 else DAY for v in d2.m], rs), title="Margin per order by city", legend=False))
        st.subheader("Drill down: city, store, hour")
        c1, c2 = st.columns([1, 3])
        lvl = c1.selectbox("City", CITY if not fc else fc, key='dc'); stores = q(f"SELECT DISTINCT store_id FROM fact_orders WHERE {W} AND city='{lvl}' ORDER BY 1").store_id.tolist()
        sel = c1.selectbox("Store", ["All stores", *stores])
        agg = "count(*) AS orders, sum(gmv)::DOUBLE AS gmv, avg(gmv)::DOUBLE AS aov, avg(margin) AS margin, 100*avg(on_time::INT) AS on_time, 100.0*sum(refund_gmv)::DOUBLE/sum(gmv)::DOUBLE AS refunds"
        key, cond = ("store_id", "") if sel == "All stores" else ("hour_ist", f" AND store_id='{sel}'")
        t = q(f"SELECT {key}, {agg} FROM fact_orders WHERE {W} AND city='{lvl}'{cond} GROUP BY 1 ORDER BY 1")
        c1.caption("Pick a store to see it hour by hour.")
        c2.dataframe(t, hide_index=True, width='stretch', height=290, column_config={'store_id': 'Store', 'hour_ist': st.column_config.NumberColumn('Hour (IST)', format='%d:00'), 'orders': st.column_config.NumberColumn('Orders', format='localized'),
            'gmv': st.column_config.NumberColumn('GMV (₹)', format='localized'), 'aov': st.column_config.NumberColumn('AOV (₹)', format='%.2f'), 'margin': st.column_config.NumberColumn('Margin per order (₹)', format='%.2f'),
            'on_time': st.column_config.NumberColumn('On-time %', format='%.1f'), 'refunds': st.column_config.NumberColumn('Refunds % of GMV', format='%.2f')})
    report('overview', 'Orders and delivery')

with tabs[1]:
    e = q(f"SELECT period, avg((gmv-discount)::DOUBLE)*0.22 g, avg(delivery_fee)::DOUBLE f, avg(rider_cost) r, avg(packaging_cost) p, avg(store_cost) s, avg(margin) m FROM fact_orders WHERE {W} GROUP BY 1 ORDER BY 1 DESC").set_index('period')
    if e.empty: st.info("No orders match these filters.")
    for col, p in zip(st.columns(max(len(e), 1)), e.index):
        r = e.loc[p]; f = go.Figure(go.Waterfall(x=['22% of GMV<br>after discount', 'Delivery fee', 'Rider', 'Packaging', 'Night store', 'Margin'], measure=['relative']*5+['total'], y=[r.g, r.f, -r.r, -r.p, -r.s, 0],
            text=[rs(v) for v in (r.g, r.f, -r.r, -r.p, -r.s, r.m)], textposition='outside', textfont_color=INK, cliponaxis=False, increasing_marker_color=DAY, decreasing_marker_color=COST, totals_marker_color=GOOD if r.m > 0 else BAD, connector_line_color=GRID, hovertemplate='%{x}: %{text}<extra></extra>'))
        style(f, 360, f"{p}: from GMV to margin, per order", False); f.update_yaxes(range=[min(0, r.m)*1.6-5, (r.g+r.f)*1.18])
        with col: show(f)
    h = q(f"SELECT hour_band, city, avg(margin) m, count(*) n FROM fact_orders WHERE {W} GROUP BY ALL")
    if len(h):
        P = h.pivot(index='city', columns='hour_band', values='m').reindex([c for c in CITY if c in set(h.city)]); lim = 100
        f = go.Figure(go.Heatmap(z=P.values, x=P.columns, y=P.index, zmid=0, zmin=-lim, zmax=lim, colorscale=[[0, '#c4524c'], [.5, '#2b4763'], [1, '#a36c14']], xgap=3, ygap=3, text=P.map(rs).values, texttemplate='%{text}', textfont=dict(color='white', size=13), hovertemplate='%{y}, %{x}: %{text}<extra></extra>', showscale=False))
        style(f, 290, "Margin per order by hour band and city", False); f.update_yaxes(autorange='reversed'); show(f)
    st.subheader("What each city would earn at night if everyone paid the ₹25 fee")
    a, b = st.columns(2)
    with a:
        f = go.Figure()
        for n, c, col in (("Today", 'actual_margin', MUTED), ("Everyone pays", 'fee_margin', FREE)): f.add_bar(x=CITY, y=sc.loc[CITY, c], name=n, marker=dict(color=col, cornerradius=4), text=[big(v) for v in sc.loc[CITY, c]], textposition='outside', textfont_color=INK, cliponaxis=False)
        style(f, 370, "Night margin over 8 weeks"); f.update_yaxes(range=[-340000, 160000]); show(f)
    with b:
        f = bars(CITY, sc.loc[CITY, 'actual_density'], [LAMP if c in ('Bengaluru', 'Mumbai') else COST for c in CITY], lambda v: f"{v:.1f}"); be = sc.breakeven_density_paid.mean()
        f.add_hline(y=be, line=dict(color=INK, dash='dash', width=1.5), annotation_text=f"Break-even if the fee is paid: {be:.0f}", annotation_position='top right', annotation_font_color=INK)
        style(f, 370, "Orders per store per night", False); f.update_yaxes(range=[0, 56]); show(f)
    st.caption("The paid-fee case scales the randomised control group to all customers in each city. It is an estimate for the same 8 weeks. The filters on the left do not change these two charts.")
    report('margin', 'Margin')

with tabs[2]:
    E, C = exp['effects'], exp['cost']; o = E['night_orders_per_user']
    kpis([("Lift in night orders per user", f"+{o['lift']:.2f}%", f"95% CI +{o['lift_lo']:.1f}% to +{o['lift_hi']:.1f}%", 0), ("Lift in week 16", f"{abs(wk.lift.iloc[-1]):.0f}%", f"95% CI {wk.lift_lo.iloc[-1]:.0f}% to +{wk.lift_hi.iloc[-1]:.0f}%", 0),
          ("Margin lost to free delivery", big(C['margin_lost']), f"95% CI {big(C['margin_lost_lo'])} to {big(C['margin_lost_hi'])}", 1), ("Cost per extra order", rs(C['cost_per_extra_order']), f"{C['extra_orders']:,.0f} extra orders", 1)]); st.write("")
    a, b = st.columns(2)
    with a:
        f = go.Figure()
        for n, c, col in (("Free delivery", 'free', FREE), ("Control", 'control', CTRL)): f.add_scatter(x=wk.week, y=wk[c], name=n, mode='lines+markers', line=dict(color=col, width=2.5), marker_size=8, hovertemplate='Week %{x}: %{y:.4f}<extra>'+n+'</extra>')
        style(f, title="Night orders per assigned user", x="Week"); f.update_yaxes(range=[0, .12]); f.update_xaxes(dtick=1); show(f)
    with b:
        f = go.Figure(go.Scatter(x=wk.week, y=wk.lift, mode='lines+markers+text', text=[f"{abs(v) if abs(v) < .5 else v:.0f}%" for v in wk.lift], textposition='top right', textfont_color=INK, line=dict(color=FREE, width=2.5), marker_size=8, error_y=dict(type='data', array=wk.lift_hi-wk.lift, arrayminus=wk.lift-wk.lift_lo, color='#5a678a', thickness=1.5, width=4), hovertemplate='Week %{x}: %{y:.1f}%<extra></extra>'))
        style(f, title="The lift fades to zero (95% CI)", legend=False, x="Week"); f.update_xaxes(dtick=1); show(f)
    names = {'conversion': ('Users with a night order', 100, '%'), 'night_orders_per_user': ('Night orders per user', 1, ''), 'orders_per_night_customer': ('Orders per night customer', 1, ''), 'repeat_among_night_customers': ('Night repeat rate', 100, '%'), 'night_aov': ('Night order value', 1, '₹'),
             'margin_per_night_order': ('Margin per night order, before store cost', 1, '₹'), 'night_margin_per_user': ('Night margin per user, before store cost', 1, '₹'), 'day_orders_per_user': ('Day orders per user', 1, ''), 'total_margin_per_user': ('Day and night margin per user', 1, '₹')}
    v = lambda x, s, u: rs(x) if u == '₹' else f"{x*s:.2f}%" if u == '%' else f"{x:.4f}"
    st.dataframe(pd.DataFrame([{'Measure': n, 'Free delivery': v(E[k]['free'], s, u), 'Control': v(E[k]['control'], s, u), 'Difference': v(E[k]['diff'], s, u), '95% CI': f"{v(E[k]['lo'], s, u)} to {v(E[k]['hi'], s, u)}", 'p-value': '<0.001' if E[k]['p'] < .001 else f"{E[k]['p']:.3f}", 'Significant': 'Yes' if E[k]['p'] < .05 else 'No'} for k, (n, s, u) in names.items()]), hide_index=True, width='stretch')
    H = exp['checks']
    st.markdown(f"""**Was the split fair?** Yes. {H['srm']['free']:,} against {H['srm']['control']:,} users (p = {H['srm']['p']:.2f}). City mix (p = {H['city_mix_p']:.2f}), pre-launch orders (p = {H['pre_orders']['p']:.2f}) and pre-launch GMV (p = {H['pre_gmv']['p']:.2f}) are balanced, and every user was charged the right fee. Account age differs by 3 days in 255 (p = {H['tenure_days']['p']:.3f}). Adjusting for all of these gives the same effect: {exp['robust']['adj_diff']:.4f} extra orders per user against {o['diff']:.4f} unadjusted.""")
    report('experiment', 'Experiment')

with tabs[3]:
    a, b = st.columns([3, 2]); H = exp['halo']
    with a:
        c = st.selectbox("Forecast for", ['All cities', *CITY]); F, N = out('forecast'), out('night_history'); F, N = F[F.city == c], N[N.city == c]
        f = go.Figure([go.Scatter(x=F.date, y=F.hi, line_width=0, showlegend=False, hoverinfo='skip'), go.Scatter(x=F.date, y=F.lo, fill='tonexty', fillcolor='rgba(240,164,58,.2)', line_width=0, name='95% range', hoverinfo='skip'),
            go.Scatter(x=N.date, y=N.orders, name='Actual', line=dict(color=DAY, width=2)), go.Scatter(x=F.date, y=F.forecast, name='Forecast', line=dict(color=NIGHT, width=2.5))])
        style(f, 380, "Night orders per day"); f.update_yaxes(rangemode='tozero'); show(f)
        bt = out('forecast_backtest'); st.caption(f"Next 28 nights: about {F.forecast.sum():,.0f} orders. Method: {bt.model[0].lower()}, the best of four in a backtest ({bt.wape[0]:.1f}% average daily error for all cities). Assumes today's mix of free and paid delivery.")
    with b:
        f = go.Figure()
        for n, k, col in (("8 weeks before launch", 'pre', MUTED), ("8 weeks after", 'post', DAY)): y = [H['night_'+k], H['other_'+k]]; f.add_bar(x=['Night customers', 'Everyone else'], y=y, name=n, marker=dict(color=col, cornerradius=4), text=[f"{v:.2f}" for v in y], textposition='outside', textfont_color=INK, cliponaxis=False)
        st.write(""); st.write(""); style(f, 380, "Daytime orders per customer"); f.update_yaxes(range=[0, 4.2]); show(f)
        st.caption(f"Night customers do not order more by day. The change is {H['did']['diff']:+.2f} orders against everyone else (95% CI {H['did']['lo']:+.2f} to {H['did']['hi']:+.2f}).")
    report('forecast', 'Forecast and habit')
