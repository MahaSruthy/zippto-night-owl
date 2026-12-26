"""One command: raw CSVs -> clean tables -> 12 answers -> experiment -> files used by the dashboard and agent.
   python src/build.py"""
import json, warnings
from pathlib import Path
import duckdb, pandas as pd
import experiment_analysis as analysis, simulator
warnings.filterwarnings('ignore')
ROOT = Path(__file__).resolve().parents[1]
import os; os.chdir(ROOT)

QUESTIONS = {
 1: "How many delivered orders are there after cleaning (all 16 weeks)?",
 2: "Net GMV (GMV minus refunds) by city since launch, ranked.",
 3: "Share of orders since launch that are night orders (%).",
 4: "Average order value (GMV) of night and of day orders since launch.",
 5: "On-time % (delivered within the promised minutes) for night and day orders since launch.",
 6: "Contribution margin per order for night and day orders since launch.",
 7: "Which city has the most negative contribution margin per night order?",
 8: "Night repeat rate: of customers with a night order since launch, what % placed 2 or more?",
 9: "Refund rate (refunded GMV as % of GMV) for night and day orders since launch.",
 10: "How many duplicate order rows did you remove?",
 11: "How many raw rows have timestamps in UTC?",
 12: "Experiment: night orders per assigned user in the free-delivery and control groups since launch, and the % lift."}

def inr(x): return f"{'-' if x < 0 else ''}₹{abs(x):,.2f}"

def headline(n, d):
    r = d.iloc[0]
    by = {x['period']: x for _, x in d.iterrows()} if 'period' in d else {}
    N, D = by.get('Night'), by.get('Day')
    return {
     1: lambda: f"{int(r.delivered_orders):,} delivered orders",
     2: lambda: "; ".join(f"{x['rank']}. {x.city} {inr(x.net_gmv)}" for _, x in d.iterrows()),
     3: lambda: f"{r.night_share_pct}% ({int(r.night_orders):,} of {int(r.total_orders):,})",
     4: lambda: f"Night {inr(N.aov)}; Day {inr(D.aov)}",
     5: lambda: f"Night {N.on_time_pct:.2f}%; Day {D.on_time_pct:.2f}%",
     6: lambda: f"Night {inr(N.margin_per_order)}; Day {inr(D.margin_per_order)}",
     7: lambda: f"{r.city}, at {inr(r.margin_per_night_order)} per night order",
     8: lambda: f"{r.night_repeat_rate_pct}% ({int(r.repeat_customers):,} of {int(r.night_customers):,} customers)",
     9: lambda: f"Night {N.refund_rate_pct}%; Day {D.refund_rate_pct}%",
     10: lambda: f"{int(r.duplicate_rows_removed):,} rows",
     11: lambda: f"{int(r.utc_rows):,} rows ({r.pct_of_raw}% of raw)",
     12: lambda: f"Free delivery {r.free_per_user:.4f}; Control {r.control_per_user:.4f}; lift +{r.lift_pct}%"}[n]()

def data_quality(con):
    q = lambda s: con.execute(s).fetchone()[0]
    raw, ded = q("SELECT count(*) FROM raw_orders"), q("SELECT count(*) FROM deduped_orders")
    city = q("SELECT count(*) FROM raw_orders WHERE city NOT IN ('Bengaluru','Mumbai','Gurugram','Hyderabad')")
    utc = q("SELECT count(*) FROM raw_orders WHERE created_at LIKE '%Z'")
    dup_city = q("""SELECT count(*) FROM (SELECT order_id FROM raw_orders GROUP BY 1 HAVING count(*)>1 AND count(DISTINCT city)>1)""")
    exact = q("SELECT (SELECT count(*) FROM raw_orders)-(SELECT count(*) FROM (SELECT DISTINCT * FROM raw_orders))")
    test, tdup = q("SELECT count(*) FROM deduped_orders WHERE is_test"), q("SELECT count(*) FROM raw_orders WHERE is_test='True'")
    ref = q("SELECT count(*) FROM refunds"); refraw = q("SELECT count(*) FROM raw_orders WHERE status='REFUNDED'")
    flip = q("SELECT count(*) FROM refunds r JOIN deduped_orders o USING(order_id) WHERE (hour(r.refund_ts_ist)<4)<>(hour(o.ts_ist)<4)")
    can = q("SELECT count(*) FROM deduped_orders WHERE status='CANCELLED' AND NOT is_test")
    clean = q("SELECT count(*) FROM clean_orders")
    moved = q("""SELECT count(*) FROM clean_orders WHERE source_system='legacy_pos' AND (hour(ts_ist)<4)<>(hour(ts_ist - INTERVAL 330 MINUTE)<4)""")
    assert ded-test-ref-can == clean
    return pd.DataFrame([
     ("City spellings", city, "13 spellings (BLR, Bombay, Gurgaon, Hyd, lower case...) mapped to 4 cities; no row left unmapped, all match the store's city", raw, raw),
     ("UTC and IST mixed", utc, f"legacy_pos rows end in Z (UTC): added 5h30m. Left alone, {moved:,} delivered orders sit on the wrong side of the night window", raw, raw),
     ("Duplicate orders", raw-ded, f"Kept one row per order_id. Only {exact:,} are exact copies; the rest differ in city spelling ({dup_city:,}) or time format, and are identical once those are fixed", raw, ded),
     ("Test orders", test, f"is_test = True, all customer C_TEST_QA, GMV ₹1. {tdup} raw rows, {tdup-test} already gone as duplicates", ded, ded-test),
     ("Refunds as negative rows", ref, f"{refraw:,} raw rows. Moved to a refund_gmv column on the original order. Refund rows are stamped 6 hours after the order, so {flip:,} would fall in the wrong day/night bucket", ded-test, ded-test-ref),
     ("Cancelled orders", can, "Not delivered, so excluded from all metrics", ded-test-ref, clean)],
     columns=["issue", "rows_affected", "fix", "rows_before", "rows_after"])

def store_nights(con):
    """Profit of every night store on every night: the 896 windows on the home page."""
    return con.execute("""SELECT n.city, n.store_id, n.night_date, n.night_orders, round(coalesce(sum(f.margin_before_store),0)-n.store_cost,2) AS margin
        FROM store_nights n LEFT JOIN fact_orders f ON f.store_id=n.store_id AND f.order_date=n.night_date AND f.period='Night' AND f.since_launch
        GROUP BY n.city, n.store_id, n.night_date, n.night_orders, n.store_cost ORDER BY 2,3""").df()

def crosscheck(con, ans):
    """Second, independent calculation in pandas straight from the raw CSV. Any mismatch stops the build."""
    o = pd.read_csv('data/raw/orders.csv.gz', low_memory=False)
    utc = o.source_system.eq('legacy_pos'); n_utc = int(utc.sum()); raw = len(o)
    t = pd.to_datetime(o.created_at.str.slice(0, 19).str.replace('T', ' ')); o['t'] = t.where(~utc, t+pd.Timedelta('5h30min'))
    o['city'] = o.store_id.str[1:4].map(dict(BEN='Bengaluru', MUM='Mumbai', GUR='Gurugram', HYD='Hyderabad'))   # from store, not from text
    o = o.drop_duplicates('order_id'); dup = raw-len(o); o = o[~o.is_test]
    ref = o[o.gmv < 0]; ref = -ref.set_index(ref.order_id.str[:-2]).gmv
    d = o[o.status == 'DELIVERED'].copy(); d['ref'] = d.order_id.map(ref).fillna(0); d['night'] = d.t.dt.hour < 4
    s = d[d.t >= '2026-09-28'].copy(); cs = json.load(open('data/raw/cost_sheet.json'))
    rc = pd.read_csv('data/raw/cost_rider_by_hour.csv').set_index('hour').rider_cost_per_order
    s['m'] = cs['gross_margin_on_goods']*(s.gmv-s.discount)+s.delivery_fee-s.t.dt.hour.map(rc)-cs['packaging_cost_per_order']
    N, D = s[s.night], s[~s.night]; store = 2300*4*56; nc = N.groupby('customer_id').size()
    e = pd.read_csv('data/raw/experiment_assignment.csv').set_index('customer_id').experiment_group
    pu = N.customer_id.map(e).value_counts()/e.value_counts()
    city = ((N.groupby('city').m.sum()-store)/N.groupby('city').size()).sort_values()
    net = (s.gmv-s.ref).groupby(s.city).sum().sort_values(ascending=False)
    chk = {1: len(d), 2: list(net.round(2)), 3: round(100*s.night.mean(), 2), 4: [round(N.gmv.mean(), 2), round(D.gmv.mean(), 2)],
      5: [round(100*(x.delivered_minutes <= x.promised_minutes).mean(), 2) for x in (N, D)],
      6: [round((N.m.sum()-4*store)/len(N), 2), round(D.m.mean(), 2)], 7: [city.index[0], round(city.iloc[0], 2)],
      8: round(100*(nc > 1).mean(), 2), 9: [round(100*x.ref.sum()/x.gmv.sum(), 2) for x in (N, D)], 10: dup, 11: n_utc,
      12: [round(pu['free_delivery'], 4), round(pu['control'], 4), round(100*(pu['free_delivery']/pu['control']-1), 2)]}
    A = {k: v['df'] for k, v in ans.items()}
    sql = {1: A[1].iloc[0, 0], 2: [float(x) for x in A[2].net_gmv], 3: A[3].night_share_pct[0], 4: list(A[4].aov), 5: list(A[5].on_time_pct),
      6: list(A[6].margin_per_order), 7: [A[7].city[0], A[7].margin_per_night_order[0]], 8: A[8].night_repeat_rate_pct[0], 9: list(A[9].refund_rate_pct),
      10: A[10].duplicate_rows_removed[0], 11: A[11].utc_rows[0], 12: list(A[12][['free_per_user', 'control_per_user', 'lift_pct']].iloc[0])}
    def same(a, b):
        if isinstance(a, list): return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
        return a == b if isinstance(a, str) else abs(float(a)-float(b)) < 0.011
    bad = [k for k in chk if not same(chk[k], sql[k])]
    if bad: raise SystemExit(f"SQL and pandas disagree on {bad}: " + str({k: (chk[k], sql[k]) for k in bad}))

def main():
    if not Path('data/raw/orders.csv.gz').exists(): raise SystemExit("The raw files are missing from data/raw/.")
    con = duckdb.connect()
    for f in ('sql/01_clean.sql', 'sql/02_marts.sql'): con.execute(Path(f).read_text(encoding='utf-8'))
    ans = {}
    for n, q in QUESTIONS.items():
        sql = Path(f'sql/questions/q{n:02d}.sql').read_text(encoding='utf-8').strip(); d = con.execute(sql).df()
        ans[n] = dict(question=q, sql=sql, df=d, answer=headline(n, d))
    crosscheck(con, ans)
    dq = data_quality(con); exp, weekly, bycity, users = analysis.experiment(con); sc = analysis.scenarios(con)
    fc, hist, bt = analysis.forecast(con); exp['halo'] = analysis.day_halo(users)
    for t in ('fact_orders', 'store_nights', 'user_experiment'):
        con.execute(f"COPY (SELECT * FROM {t} ORDER BY ALL) TO 'data/processed/{t}.parquet' (FORMAT parquet, COMPRESSION zstd)")
    pd.DataFrame([dict(no=n, question=a['question'], answer=a['answer'], query=a['sql']) for n, a in ans.items()]).to_csv('reports/answer_table.csv', index=False, encoding='utf-8-sig')
    Path('reports/answer_table.md').write_text("# The 12 answers\n\nEvery answer was computed twice (SQL below, and separately in pandas inside `src/build.py`); the build fails if they differ.\n\n| # | Question | Answer |\n|---|---|---|\n" +
        "\n".join(f"| {n} | {a['question']} | **{a['answer']}** |" for n, a in ans.items()) + "\n\n" +
        "\n\n".join(f"## Q{n}. {a['question']}\n\n**{a['answer']}**\n\n{a['df'].to_markdown(index=False)}\n\n```sql\n{a['sql']}\n```" for n, a in ans.items()) + "\n", encoding='utf-8')
    json.dump({str(n): dict(question=a['question'], answer=a['answer'], sql=a['sql'], rows=json.loads(a['df'].to_json(orient='records'))) for n, a in ans.items()},
              open('data/processed/answers.json', 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    json.dump(exp, open('data/processed/experiment.json', 'w'), indent=1)
    for name, d in dict(scenario_base=simulator.base_table(con), store_night_margin=store_nights(con), data_quality=dq, experiment_weekly=weekly, experiment_by_city=bycity, scenarios=sc, forecast=fc, night_history=hist, forecast_backtest=bt).items():
        d.to_csv(f'data/processed/{name}.csv', index=False, encoding='utf-8')
    for n, a in ans.items(): print(f"Q{n:<3}{a['answer']}")
    print("\nSQL and pandas agree on all 12. Files written to data/processed/ and reports/.")

if __name__ == '__main__': main()
