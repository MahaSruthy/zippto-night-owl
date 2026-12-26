"""Ask-the-data agent.

How it works: question -> plan -> tool call -> answer. Numbers only ever come from a tool (SQL on the cleaned
tables, or the checked outputs of build.py), never from a language model.
  * Built-in planner: rules, no model or key needed. If it can't map a question it says so.
  * Optional LLM planner: any OpenAI-compatible endpoint with tool calling (Ollama, Groq, OpenAI...). The model picks the
    tools and words the reply; a guard rejects the wording if it holds a number that no tool returned.
"""
import json, os, re, threading
from dataclasses import dataclass, field
from pathlib import Path
import duckdb, pandas as pd, requests
import simulator as sim

ROOT = Path(__file__).resolve().parents[1]
CITIES = {'bengaluru': 'Bengaluru', 'bangalore': 'Bengaluru', 'blr': 'Bengaluru', 'mumbai': 'Mumbai', 'bombay': 'Mumbai',
          'gurugram': 'Gurugram', 'gurgaon': 'Gurugram', 'hyderabad': 'Hyderabad', 'hyd': 'Hyderabad'}
# name -> (label, SQL, unit, phrases that mean it). Longer phrases win.
METRICS = {
 'orders': ('Delivered orders', "count(*)", '', ['orders', 'order count', 'order volume', 'how many orders', 'volume', 'demand']),
 'night_share': ('Night share of orders', "100.0*count(*) FILTER (period='Night')/count(*)", '%', ['night share', 'share of orders', 'night order share', 'share of night']),
 'gmv': ('GMV', "sum(gmv)", '₹', ['gmv', 'gross merchandise', 'sales']),
 'net_gmv': ('Net GMV', "sum(gmv-refund_gmv)", '₹', ['net gmv', 'gmv after refunds', 'gmv minus refunds']),
 'aov': ('Average order value', "avg(gmv)", '₹', ['aov', 'average order value', 'basket', 'order value', 'average order']),
 'margin': ('Contribution margin per order', "avg(margin)", '₹', ['margin', 'contribution', 'profit', 'profitable', 'margin per order', 'contribution margin', 'unit economics', 'losing money', 'making money', 'loss', 'losing', 'lose', 'loses', 'lost money', 'loses money', 'earn', 'earns']),
 'total_margin': ('Total contribution margin', "sum(margin)", '₹', ['total margin', 'total contribution', 'total profit', 'total loss', 'overall margin']),
 'margin_before_store': ('Margin per order before store cost', "avg(margin_before_store)", '₹', ['before store cost', 'variable margin', 'margin before store']),
 'net_revenue': ('Net revenue per order', "avg(net_revenue)", '₹', ['net revenue', 'revenue']),
 'rider_cost': ('Rider cost per order', "avg(rider_cost)", '₹', ['rider cost', 'delivery cost']),
 'store_cost': ('Night store cost per order', "avg(store_cost)", '₹', ['store cost']),
 'discount': ('Discount per order', "avg(discount)", '₹', ['discount', 'promo cost']),
 'on_time': ('On-time rate', "100.0*avg(on_time::INT)", '%', ['on-time', 'on time', 'ontime', 'punctual']),
 'late': ('Late deliveries', "100.0*avg((NOT on_time)::INT)", '%', ['late', 'late deliveries', 'late orders', 'delayed', 'delays', 'delay']),
 'refund_orders': ('Orders with a refund', "count(*) FILTER (refund_gmv>0)", '', ['how many refunds', 'number of refunds', 'refund count', 'refunded orders', 'how many orders were refunded']),
 'minutes': ('Average delivery minutes', "avg(delivered_minutes)", ' min', ['delivery time', 'minutes', 'how fast', 'how long']),
 'refund_rate': ('Refund rate', "100.0*sum(refund_gmv)/sum(gmv)", '%', ['refund', 'refund rate', 'refunds']),
 'customers': ('Customers', "count(DISTINCT customer_id)", '', ['customers', 'users', 'buyers', 'how many customers']),
 'repeat_rate': ('Repeat rate (2+ orders)', "100.0*(count(DISTINCT customer_id) FILTER (cust_n>=2))/count(DISTINCT customer_id)", '%', ['repeat', 'repeat rate', 'come back', 'came back', 'customers came back', 'customers come back', 'ordered again', 'returning', 'retention', 'loyal']),
}
DIMS = {'city': ('City', ['city', 'cities']), 'store_id': ('Store', ['store', 'stores']), 'hour_ist': ('Hour', ['hour', 'hourly']),
        'hour_band': ('Hour band', ['hour band', 'time of day', 'band']), 'week': ('Week', ['week', 'weekly', 'trend', 'over time']),
        'order_date': ('Date', ['day by day', 'daily', 'date', 'each day']), 'weekday': ('Weekday', ['weekday', 'day of week', 'day of the week']),
        'period': ('Period', ['night vs day', 'day vs night', 'night versus day', 'night and day', 'day and night', 'night or day']),
        'experiment_group': ('Experiment group', ['experiment group', 'group', 'free delivery vs control', 'free vs control', 'treatment vs control', 'arm']),
        'promo_code': ('Promo code', ['promo', 'promo code', 'coupon'])}
VALID = {'city': set(CITIES.values()), 'period': {'Night', 'Day'}, 'experiment_group': {'free_delivery', 'control'}}

@dataclass
class Reply:
    text: str
    df: pd.DataFrame | None = None
    sql: str | None = None
    steps: list = field(default_factory=list)
    plan: dict | None = None
    chart: tuple | None = None      # (x, y, unit)
    engine: str = 'Built-in planner'

def money(v): return f"{'-' if v < 0 else ''}₹{abs(v):,.0f}" if abs(v) >= 10000 else f"{'-' if v < 0 else ''}₹{abs(v):,.2f}"
def fmt(v, unit):
    if v is None or pd.isna(v): return 'n/a'
    return money(v) if unit == '₹' else f"{v:,.2f}{unit}" if unit else f"{int(v):,}"
def has(q, phrase): return re.search(rf"(?<![a-z]){re.escape(phrase)}(?![a-z])", q) is not None

STOP = set('''the our all each every which what week weeks night nights midnight late day days daytime launch since before after free delivery control
experiment treatment users group arm orders order most least highest lowest time average zippto city store hour hours top best worst total overall period now
both one two these those this that them last first morning evening afternoon customers india whole entire'''.split())

class DataAgent:
    def __init__(self, llm=None):
        self.con = duckdb.connect(); self.lock = threading.Lock()
        for t in ('fact_orders', 'store_nights', 'user_experiment'):
            self.con.execute(f"CREATE TABLE {t} AS SELECT * FROM read_parquet('{(ROOT/'data/processed'/t).as_posix()}.parquet')")
        self.con.execute("SET enable_external_access=false"); self.con.execute("SET lock_configuration=true")
        out = ROOT/'data/processed'; rd = lambda f: json.loads((out/f).read_text(encoding='utf-8'))
        self.answers, self.exp = rd('answers.json'), rd('experiment.json')
        self.base = sim.load()
        self.csv = {n: pd.read_csv(out/f'{n}.csv') for n in ('scenarios', 'forecast', 'data_quality', 'experiment_weekly')}
        self.rules = [(h.split('|')[0].strip(), [k.strip() for k in h.split('|')[1].split(',')], t.strip()) for h, t in
                      (x.split('\n', 1) for x in (ROOT/'data/documents/nightowl_business_rules.txt').read_text(encoding='utf-8').split('## ')[1:])]
        self.llm = llm

    # ---------- tools ----------
    def query_metrics(self, metric, by=None, filters=None, sort=None, limit=None):
        """Builds SQL from a fixed catalogue, so a metric always has one definition."""
        if metric not in METRICS: raise ValueError(f"Unknown metric {metric}. Use one of {list(METRICS)}")
        by = [by] if isinstance(by, str) else list(by or [])[:2]
        for d in by:
            if d not in DIMS: raise ValueError(f"Unknown dimension {d}. Use one of {list(DIMS)}")
        f = {'scope': 'since_launch', **(filters or {})}; where = []
        weeks = [int(w) for w in ([f['week']] if isinstance(f.get('week'), (int, str)) else f.get('week') or [])]
        if weeks:
            if not all(1 <= w <= 16 for w in weeks): raise ValueError("Weeks run from 1 to 16 (launch is week 9).")
            where.append(f"week IN ({','.join(map(str, weeks))})")
        elif f['scope'] == 'since_launch': where.append("since_launch")
        elif f['scope'] == 'before_launch': where.append("NOT since_launch")
        for k, ok in VALID.items():
            if f.get(k):
                vals = [f[k]] if isinstance(f[k], str) else list(f[k])
                if not set(vals) <= ok: raise ValueError(f"{k} must be one of {sorted(ok)}")
                where.append(f"{k} IN ({','.join(repr(v) for v in vals)})")
        for k, op in (('date_from', '>='), ('date_to', '<=')):
            if f.get(k): where.append(f"order_date {op} DATE '{pd.Timestamp(f[k]).date()}'")
        if f.get('promo_code'):
            if f['promo_code'] not in ('SAVE15', 'NIGHT15'): raise ValueError("Promo codes are SAVE15 and NIGHT15.")
            where.append(f"promo_code = '{f['promo_code']}'")
        if f.get('store_id'):
            if not re.fullmatch(r'S[A-Z]{3}\d\d', str(f['store_id'])): raise ValueError("Store ids look like SBEN00")
            where.append(f"store_id = '{f['store_id']}'")
        if f.get('hour_ist') is not None: where.append(f"hour_ist = {int(f['hour_ist'])}")
        label, expr, unit, _ = METRICS[metric]
        col = {'weekday': "dayname(order_date)", 'promo_code': "coalesce(promo_code,'No code')"}
        dims = [f"{col.get(d, d)} AS {d}" for d in by]
        src = "fact_orders"; w = (" WHERE " + " AND ".join(where)) if where else ""
        if metric == 'repeat_rate':   # orders per customer counted inside each slice
            part = ", ".join(['customer_id']+[col.get(d, d) for d in by])
            src = f"(SELECT *, count(*) OVER (PARTITION BY {part}) AS cust_n FROM fact_orders{w})"; w = ""
        time_like = by and by[0] in ('week', 'order_date', 'hour_ist', 'hour_band')
        order = (f" ORDER BY {metric} {'ASC' if sort == 'asc' else 'DESC'}" if sort or not time_like else " ORDER BY " + ", ".join(by)) if by else ""
        extra = ", count(*) AS orders" if metric != 'orders' else ""
        sql = f"SELECT {', '.join(dims + [f'{expr} AS {metric}'])}{extra}\nFROM {src}{w}" + (f"\nGROUP BY ALL{order}" if by else "") + (f"\nLIMIT {int(limit)}" if limit else "")
        return self._run(sql), sql, label, unit, by

    def run_sql(self, sql):
        """Free SQL for the LLM planner: one read-only SELECT, no files or settings, 200 rows at most."""
        s = sql.strip().rstrip(';')
        if ';' in s or not re.match(r'(?is)^(select|with)\b', s) or re.search(r'(?i)\b(insert|update|delete|drop|alter|create|copy|attach|install|load|pragma|set|call|export|import)\b', s):
            raise ValueError("Only a single SELECT is allowed.")
        return self._run(f"SELECT * FROM ({s}) LIMIT 200")

    def _run(self, sql):
        with self.lock: return self.con.execute(sql).df()

    def verified(self, n):
        a = self.answers[str(n)]
        return Reply(f"**{a['answer']}**\n\nThis is question {n} of the brief, taken from the checked answer table.", pd.DataFrame(a['rows']), a['sql'], [f"Matched brief question {n}", "Read the checked answer"])

    def experiment(self, topic='summary'):
        e, c, nv = self.exp['effects'], self.exp['cost'], self.exp['novelty']; o = e['night_orders_per_user']; wk = self.csv['experiment_weekly']
        T = {
         'randomisation': f"The randomisation looks sound. {self.exp['checks']['srm']['free']:,} users got free delivery and {self.exp['checks']['srm']['control']:,} are control (sample-ratio p = {self.exp['checks']['srm']['p']:.2f}). City mix, pre-launch orders and pre-launch GMV are all balanced. Account age differs by about {abs(self.exp['checks']['tenure_days']['diff']):.0f} days, too small to matter, and adjusting for it does not change the result.",
         'novelty': f"Yes, there is a clear novelty effect. The lift was +{wk.lift[0]:.0f}% in week 9 and {abs(wk.lift.iloc[-1]):.0f}% in week 16 (95% CI {wk.lift_lo.iloc[-1]:+.0f}% to {wk.lift_hi.iloc[-1]:+.0f}%). The decline is significant (p < 0.001).",
         'conversion': f"Free delivery did not bring in more night customers: {100*e['conversion']['free']:.1f}% of free users ordered at night against {100*e['conversion']['control']:.1f}% of control (p = {e['conversion']['p']:.2f}). It made existing night customers order more often: {e['orders_per_night_customer']['free']:.2f} against {e['orders_per_night_customer']['control']:.2f} orders each.",
         'margin': f"Free delivery loses money. Night margin before store cost is {money(e['margin_per_night_order']['free'])} per order for free users and {money(e['margin_per_night_order']['control'])} for control. Over 8 weeks it cost {money(c['margin_lost'])} in margin for about {c['extra_orders']:,.0f} extra orders, or {money(c['cost_per_extra_order'])} per extra order.",
         'day': f"No sign of a spill-over into the day: {e['day_orders_per_user']['free']:.2f} day orders per free user against {e['day_orders_per_user']['control']:.2f} for control (p = {e['day_orders_per_user']['p']:.2f})."}
        T['summary'] = f"Free delivery raised night orders per user from {o['control']:.4f} to {o['free']:.4f}, a lift of **+{o['lift']:.2f}%** (95% CI +{o['lift_lo']:.1f}% to +{o['lift_hi']:.1f}%). But the lift faded from +{wk.lift[0]:.0f}% in week 9 to about zero in week 16, and it cost {money(c['margin_lost'])} in margin."
        d = wk[['week', 'free', 'control', 'lift', 'lift_lo', 'lift_hi']] if topic in ('summary', 'novelty') else pd.DataFrame([{'measure': k.replace('_', ' '), **{x: v.get(x) for x in ('free', 'control', 'diff', 'lo', 'hi', 'p')}} for k, v in e.items()])
        return Reply(T.get(topic, T['summary']), d, None, ["Opened the experiment readout", f"Topic: {topic}"], chart=('week', 'lift', '%') if topic in ('summary', 'novelty') else None)

    def decision(self):
        s = self.csv['scenarios'].set_index('city'); now, fee = s.actual_margin.sum(), s.fee_margin
        d = s.reset_index()[['city', 'actual_density', 'breakeven_density_paid', 'actual_margin', 'fee_margin', 'fee_lo', 'fee_hi']]
        return Reply(f"**Nights lose money today: {money(now)} over 8 weeks.** Recommended: end free night delivery, keep Bengaluru, give Mumbai 4 weeks to prove itself, and pause Gurugram and Hyderabad.\n\n"
            f"With everyone paying the ₹25 fee, the estimate for 8 weeks is {money(fee['Bengaluru'])} in Bengaluru, {money(fee['Mumbai'])} in Mumbai, {money(fee['Gurugram'])} in Gurugram and {money(fee['Hyderabad'])} in Hyderabad. "
            f"A store needs about {s.breakeven_density_paid.mean():.0f} paid orders a night to cover its ₹2,300 cost.", d, None, ["Opened the decision scenarios", "Compared today with a paid-fee case estimated from the control group"], chart=('city', 'fee_margin', '₹'))

    def forecast(self, city='All cities'):
        d = self.csv['forecast']; d = d[d.city == city][['date', 'forecast', 'lo', 'hi']].reset_index(drop=True)
        return Reply(f"The forecast for {city} is about **{d.forecast.sum():,.0f} night orders** over the next 4 weeks, or {d.forecast.mean():,.0f} a night ({d.date.iloc[0]} to {d.date.iloc[-1]}). It assumes today's mix of free and paid delivery continues.", d, None, ["Opened the 28-day forecast"], chart=('date', 'forecast', ''))

    def quality(self):
        d = self.csv['data_quality']
        return Reply(f"The raw file has {d.rows_before.iloc[0]:,} rows and the clean one has {d.rows_after.iloc[-1]:,} delivered orders. Each issue and its fix is below.", d, None, ["Opened the data quality log"])

    # ---------- built-in planner ----------
    def plan(self, question, prev=None):
        q = ' '+re.sub(r'\s+', ' ', question.lower().replace('–', '-').replace('?', ' '))+' '
        n = re.search(r'\b(?:top|bottom|best|worst|lowest|highest) (\d{1,2})\b', q)
        if n: q = q.replace(n[0], n[0].rsplit(' ', 1)[0])      # "top 3 stores" -> "top stores", limit 3
        q = re.sub(r'\b(per|each|every) day\b', 'daily', q)           # "orders per day" is a split by date, not daytime orders
        any_ = lambda *p: any(has(q, x) for x in p)
        if any_('what if', 'what happens if', 'if we', 'suppose', 'simulate'): return self.plan_whatif(q)
        cities = list(dict.fromkeys(v for k, v in CITIES.items() if has(q, k)))
        words = re.findall(r'[a-z0-9]+', q)
        if re.fullmatch(r"\s*(hi|hii+|hello|hey|vanakkam|good (morning|evening|afternoon))\W*(there)?\W*", q) or any_('what can you do', 'help', 'who are you'): return dict(tool='help')
        if re.fullmatch(r"\s*(thanks|thank you|nandri|ok|okay|super|great|nice)\W*(a lot|so much)?\W*", q): return dict(tool='thanks')
        # a brief question, typed or pasted: compare the words
        best = max(((len(set(words) & set(t))/len(set(words) | set(t)), n) for n, t in ((n, re.findall(r'[a-z0-9]+', a['question'].lower())) for n, a in self.answers.items())))
        if best[0] >= .75: return dict(tool='verified', n=int(best[1]))
        if re.search(r'\b(calculated?|defined?|definition|formula|meaning|mean|means|worked out)\b', q):      # "how is margin calculated?"
            hit = max(((len(k), i) for i, (_, ks, _) in enumerate(self.rules) for k in ks if has(q, k)), default=None)
            if hit: return dict(tool='rule', i=hit[1])
        hit = next((i for i, (_, ks, _) in enumerate(self.rules) for k in ks if re.fullmatch(rf'\s*what (?:is|are) {re.escape(k)}\s*', q)), None)
        if hit is not None: return dict(tool='rule', i=hit)      # "what is contribution margin" asks for the meaning; "what is THE margin" for the number
        m = re.search(r'\b(?:q|question)\s?(\d{1,2})\b', q)
        if m and 1 <= int(m[1]) <= 12: return dict(tool='verified', n=int(m[1]))
        if any_('predict', 'forecast', 'next month', 'next 4 weeks', 'next week', 'tomorrow'): return dict(tool='forecast', city=cities[0] if cities else 'All cities')
        if any_('duplicate', 'duplicates'): return dict(tool='verified', n=10)
        if any_('utc'): return dict(tool='verified', n=11)
        if any_('data quality', 'cleaning', 'data issues', 'test orders', 'cleaned', 'dirty'): return dict(tool='quality')
        if any_('why', 'reason', 'reasons', 'how come', 'yen') and (cities or any_(*METRICS['margin'][3], 'money', 'nights', 'night')) and not any_('refund', 'refunds', 'late'): return dict(tool='why', city=cities[0] if len(cities) == 1 else None)
        if any_('confidence interval', 'p-value', 'p value', 'significant', 'significance'): return dict(tool='experiment', topic='summary')
        if any_('free delivery', 'free-delivery', 'waiver') and re.search(r'\b(cost|costs|costing|spend|spent|losing|loses?|profitable)\b', q) and not any_('rider', 'store'): return dict(tool='experiment', topic='margin')
        if any_('who') and any_('customers', 'customer', 'users'): return dict(tool='unknown', words=['individual customers'])
        if any_('break even', 'breakeven', 'break-even'): return dict(tool='breakeven')
        if any_('should we', 'should zippto', 'recommend', 'recommendation', 'decision', 'what to do', 'shut', 'burn cash', 'burning cash', 'cfo'): return dict(tool='decision')
        if any_('novelty', 'wear off', 'fade', 'fading'): return dict(tool='experiment', topic='novelty')
        if any_('randomisation', 'randomization', 'randomised', 'randomized', 'srm', 'balanced'): return dict(tool='experiment', topic='randomisation')
        exp = any_('experiment', 'free delivery', 'free-delivery', 'control', 'a/b', 'ab test', 'lift', 'treatment', 'waiver', 'waived')
        if any_('during the day', 'day too', 'daytime', 'in the day') and any_('night users', 'night customers', 'night buyers', 'also order', 'order more'): return dict(tool='halo')
        found = sorted(((len(p), k) for k, v in METRICS.items() for p in v[3] if has(q, p)), reverse=True)
        metric = found[0][1] if found else None
        if metric == 'orders' and any(k in ('margin', 'refund_rate', 'on_time', 'repeat_rate') for _, k in found): metric = next(k for _, k in found if k in ('margin', 'refund_rate', 'on_time', 'repeat_rate'))
        if metric in ('margin', 'gmv', 'total_margin') and any_('total', 'overall') and metric == 'margin': metric = 'total_margin'
        if not metric and any_('best', 'worst', 'strongest', 'weakest') and any_('store', 'stores', 'city', 'cities', 'hour', 'week', 'weekday'): metric = 'margin'
        by = []
        for d, (_, ph) in DIMS.items():
            if any(has(q, f'{pre}{p}') for p in ph for pre in ('by ', 'per ', 'each ', 'across ', 'which ', 'what ', 'every ', 'worst ', 'best ', 'and ', 'top ', 'bottom ', 'lowest ', 'highest ')) or (d in ('week', 'order_date', 'weekday', 'hour_ist') and any(has(q, p) for p in ph if p.endswith('ly') or p in ('trend', 'over time'))): by.append(d)
        if 'hour_band' in by and 'hour_ist' in by: by.remove('hour_ist')
        if 'weekday' in by and not any_('week', 'weekly') and 'week' in by: by.remove('week')
        night, day = any_('night', 'nights', 'midnight', 'late-night', 'late night'), any_('day', 'days', 'daytime')
        f = {}
        if night and day and 'weekday' not in by: by.append('period') if 'period' not in by else None
        elif night and metric != 'night_share': f['period'] = 'Night'
        elif day and 'weekday' not in by: f['period'] = 'Day'
        if metric == 'store_cost': f['period'] = 'Night'
        if len(cities) == 1: f['city'] = cities[0]
        elif len(cities) > 1: f['city'] = cities; by = ['city']+[b for b in by if b != 'city']
        s = re.search(r'\b(s(?:ben|mum|gur|hyd)\d\d)\b', q)
        if s: f['store_id'] = s[1].upper(); by = [b for b in by if b != 'store_id']
        w = re.search(r'\bweeks? (\d{1,2})(?:\s?(?:-|to|and)\s?(\d{1,2}))?\b', q)
        if w: f['week'] = list(range(int(w[1]), int(w[2] or w[1])+1)); by = [b for b in by if b != 'week'] if not w[2] else by
        if any_('before launch', 'pre-launch', 'prelaunch'): f['scope'] = 'before_launch'
        elif any_('all 16 weeks', 'all weeks', 'all time', '16 weeks', 'whole period', 'entire period'): f['scope'] = 'all'
        h = re.search(r'\b(?:at|hour) (\d{1,2})\s?(am|pm)?\b', q)
        if h and int(h[1]) < 24: f['hour_ist'] = (int(h[1]) % 12+(12 if h[2] == 'pm' else 0)) if h[2] else int(h[1])
        pc = re.search(r'\b(save15|night15)\b', q)
        if pc: f['promo_code'] = pc[1].upper(); by = [b for b in by if b != 'promo_code']
        dt = self._dates(q)
        if dt: f.update(date_from=dt[0], date_to=dt[1], scope='all'); by = [b for b in by if b != 'order_date' or dt[0] != dt[1]]
        free, ctrl = any_('free delivery', 'free-delivery', 'treatment', 'free users'), any_('control')
        if exp:
            generic = any_('new customers', 'more customers', 'new users', 'work', 'worked', 'result', 'results', 'effect', 'lift', 'impact', 'habit', 'readout')
            if not metric or generic or (free and ctrl and metric == 'orders'):
                return dict(tool='experiment', topic='margin' if metric in ('margin', 'total_margin') or any_('cost', 'worth') else 'conversion' if any_('conversion', 'convert', 'new customers', 'more customers', 'new users') else 'day' if day and not night else 'summary')
            if 'experiment_group' not in by:
                if free and not ctrl: f['experiment_group'] = 'free_delivery'
                elif ctrl and not free: f['experiment_group'] = 'control'
                else: by.append('experiment_group')
        if any_('habit') and not metric: return dict(tool='halo')
        if any_('conversion'): return dict(tool='experiment', topic='conversion')
        if metric in ('margin', 'total_margin') and re.search(r'\b(losing|loses?|loss|lost)\b', q) and any_('most', 'biggest', 'highest', 'largest', 'maximum'): q = re.sub(r'\b(most|biggest|highest|largest|maximum)\b', 'lowest', q)
        sort = 'asc' if any_('lowest', 'worst', 'least', 'smallest', 'most negative', 'bottom', 'fewest', 'slowest') else 'desc' if any_('highest', 'best', 'most', 'top', 'largest', 'biggest') else None
        if sort and metric in ('refund_rate', 'refund_orders', 'late', 'discount', 'rider_cost', 'store_cost', 'minutes') and any_('worst', 'best', 'slowest'): sort = 'desc' if any_('worst', 'slowest') else 'asc'
        if not metric and prev and prev.get('tool') == 'query' and (f or by) and (len(words) <= 3 or re.match(r' (and|what about|how about|only|just|now|same)\b', q)):   # follow-up: "and Mumbai?"
            p = json.loads(json.dumps(prev)); p['filters'].update(f)
            if by: p['by'] = by
            p['by'] = [b for b in p['by'] if not isinstance(f.get(b), str)]; return p
        if not metric and night and any_('money', 'worth it', 'working'): return dict(tool='decision')
        if not metric: return None
        known = {w for v in METRICS.values() for p in v[3] for w in re.findall(r'[a-z]+', p)} | {w for v in DIMS.values() for p in v[1] for w in re.findall(r'[a-z]+', p)} | set(CITIES) | STOP
        odd = [w for w in re.findall(r"\b(?:in|for|from|at|near|on) (?:the |our |a )?([a-z]{3,})", q) if w not in known]
        used = {str(x) for x in f.get('week', [])} | {str(f.get('hour_ist')), '15', '16', '2026', str(int(n[1])) if n else ''} | set(re.findall(r'\d+', h[0]) if h else [])
        left = [] if dt or s else [x for x in re.findall(r'(?<![a-z\d])\d+(?![a-z\d])', q) if x not in used]
        if left: return dict(tool='unclear', words=left)       # a number that no filter used would silently change the meaning
        if dt: odd = [w for w in odd if not re.fullmatch('aug(ust)?|sept?(ember)?|oct(ober)?|nov(ember)?', w)]
        if odd: return dict(tool='unknown', words=odd)         # e.g. "margin in Delhi": say so, don't answer for everywhere
        return dict(tool='query', metric=metric, by=by[:2], filters=f, sort=sort, limit=int(n[1]) if n else None)

    @staticmethod
    def _dates(q):
        """'5 October', 'october 5', '2026-10-05' or a whole month, inside the data's range."""
        M = {m: i for i, ms in enumerate(('august aug', 'september sept sep', 'october oct', 'november nov'), 8) for m in ms.split()}; mm = '|'.join(M)
        m = re.search(r'\b2026-(\d\d)-(\d\d)\b', q)
        try:
            if m: d = pd.Timestamp(2026, int(m[1]), int(m[2])); return str(d.date()), str(d.date())
            m = re.search(rf'\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({mm})\b', q); m2 = re.search(rf'\b({mm}) (\d{{1,2}})(?:st|nd|rd|th)?\b', q)
            if m or m2: d = pd.Timestamp(2026, M[m[2] if m else m2[1]], int(m[1] if m else m2[2])); return str(d.date()), str(d.date())
        except ValueError: return None
        m = re.search(rf'\b({mm})\b', q)
        if m: d = pd.Timestamp(2026, M[m[1]], 1); return str(d.date()), str((d+pd.offsets.MonthEnd(0)).date())

    def why(self, city=None):
        """Explain the night margin as a build-up, against the best city or the day."""
        d, sql = self._run(w := f"""SELECT city, count(*) AS orders, avg(net_revenue) AS net_revenue, -avg(rider_cost) AS rider, -avg(packaging_cost) AS packaging, -avg(store_cost) AS night_store, avg(margin) AS margin
FROM fact_orders WHERE since_launch AND period='Night' GROUP BY {'GROUPING SETS ((city), ())'} ORDER BY margin"""), w
        d['city'] = d.city.fillna('All cities'); r = d[d.city == (city or 'All cities')].iloc[0]; per = r.orders/((4 if city else 16)*56); left = r.net_revenue+r.rider+r.packaging
        t = f"The night store cost is the reason. In {r.city if city else 'the four cities'}, a night order brings in {money(r.net_revenue)}. The rider takes {money(-r.rider)} and packaging {money(-r.packaging)}, which leaves {money(left)}. The ₹2,300 store cost then works out at {money(-r.night_store)} per order, so each order ends at **{money(r.margin)}**.\n\nEach store gets about {per:.0f} orders a night and needs about {2300/left:.0f} to cover that cost."
        return Reply(t, d, sql, ["Split the night margin into its parts", "Ran SQL on the cleaned orders"], chart=('city', 'margin', '₹'))

    def breakeven(self):
        s = self.csv['scenarios']; d = s[['city', 'actual_density', 'breakeven_density_now', 'fee_density', 'breakeven_density_paid']]
        return Reply(f"A store needs about **{2300*s.sn.sum()/(s.all_margin.sum()/s.all_orders.sum())/s.sn.sum():.0f} night orders** to break even with today's half-free mix, or about **{s.breakeven_density_paid.mean():.0f}** if everyone pays ₹25. The averages are "
            + ', '.join(f"{r.city} {r.actual_density:.0f}" for r in s.sort_values('actual_density', ascending=False).itertuples()) + ".", d, None, ["Opened the decision scenarios"], chart=('city', 'actual_density', ''))

    def plan_whatif(self, q):
        """Turn a what-if question into simulator settings. Anything not mentioned stays as it was in the 8 weeks."""
        a, keep, shut, mode = {}, [], [], None
        if re.search(r'\b(pay|pays|paid|charge|charged|end free|stop free|remove free|no free)\b', q): a['fee'] = 'paid'
        elif re.search(r'\b(free|waive|waived)\b', q): a['fee'] = 'free'
        for w in re.findall(r'[a-z]+', q):                     # walk the words: a city belongs to the last verb before it
            if w in ('keep', 'only', 'just', 'open'): mode = keep
            elif re.fullmatch(r'(clos|shut|paus|stop|drop)\w*|without', w): mode = shut
            elif w in CITIES and mode is not None and CITIES[w] not in mode: mode.append(CITIES[w])
        if shut: a['cities'] = [c for c in sim.CITIES if c not in shut]
        elif keep: a['cities'] = [c for c in sim.CITIES if c in keep]
        for w, k, base in (('store cost', 'store_cost', sim.STORE), ('rider cost', 'rider_cost', sim.RIDER)):
            m = re.search(rf'{w}([^0-9]*)([\d,]+)\s?(%?)', q)
            if m:
                v = float(m[2].replace(',', '')); down = re.search(r'drop|fall|cut|less|lower|decrease|reduc', m[1])
                a[k] = base*(1+(-v if down else v)/100) if m[3] else v
        m = re.search(r'orders?\b([^0-9]*)(\d{1,3})\s?%', q)
        if m and re.search(r'drop|fall|decrease|grow|rise|increase|less|fewer|more', m[1]+q[m.end():m.end()+6]):
            a['order_change'] = (-1 if re.search(r'drop|fall|decrease|less|fewer', m[1]+q[m.end():m.end()+6]) else 1)*int(m[2])/100
        if 'refund' in q: a['refund_share'] = 1.0 if 'full' in q else .22
        return dict(tool='whatif', args=a) if a else dict(tool='whatif_help')

    def execute(self, p):
        t = p['tool']
        if t == 'verified': return self.verified(p['n'])
        if t == 'experiment': return self.experiment(p.get('topic', 'summary'))
        if t == 'decision': return self.decision()
        if t == 'forecast': return self.forecast(p.get('city', 'All cities'))
        if t == 'quality': return self.quality()
        if t == 'whatif_help': return Reply("Tell me what to change. I can change the fee, which cities stay open, the store cost, the rider cost, the order volume and how refunds are counted.\n\nTry: *What if everyone pays and we only keep Bengaluru?*", steps=["No setting found in the question"])
        if t == 'whatif':
            a = p['args']; d = sim.simulate(self.base, **a); now = sim.total(sim.simulate(self.base))[0]; v, hw = sim.total(d); b = []
            if 'fee' in a: b.append({'paid': 'everyone pays ₹25', 'free': 'everyone gets free delivery'}[a['fee']])
            if 'cities' in a: b.append(f"nights run only in {', '.join(a['cities']) or 'no city'}")
            if 'store_cost' in a: b.append(f"store cost is ₹{a['store_cost']:,.0f} a night")
            if 'rider_cost' in a: b.append(f"rider cost is ₹{a['rider_cost']:,.0f} an order")
            if 'order_change' in a: b.append(f"orders change by {a['order_change']:+.0%}")
            if 'refund_share' in a: b.append('refunds are lost in full' if a['refund_share'] == 1 else 'the 22% margin is lost on refunds')
            rng = f" (95% range {money(v-hw)} to {money(v+hw)})" if hw else ''
            return Reply(f"If {' and '.join(b)}, nights would have {'made' if v >= 0 else 'lost'} **{money(abs(v))}** over the 8 weeks{rng}. The actual result was {money(now)}, so that is {money(abs(v-now))} {'better' if v >= now else 'worse'}.",
                d[['city', 'open', 'orders_per_store', 'breakeven', 'margin']], None, ["Read the settings: "+'; '.join(b), "Ran the Decision Lab simulator" + (", with demand scaled from the experiment group that " + ("paid the fee" if a['fee'] == 'paid' else "had free delivery") if 'fee' in a else '')], chart=('city', 'margin', '₹'))
        if t == 'rule': h, _, x = self.rules[p['i']]; return Reply(f"**{h}.** {x}", steps=["Looked up the business rules document"])
        if t == 'help': return Reply("I answer questions about Zippto's night delivery, using SQL on the cleaned orders. You can ask about:\n\n- **Numbers:** orders, GMV, order value, margin, on-time, refunds, repeat rate, by city, store, hour, week or date\n- **Reasons:** why are nights losing money?\n- **The experiment:** did free delivery work?\n- **What if:** what if everyone pays and we only keep Bengaluru?\n- **Next steps:** the 4-week forecast and the recommendation", steps=["Listed what the assistant can do"])
        if t == 'thanks': return Reply("Happy to help. Ask me another one any time.", steps=["No data needed"])
        if t == 'why': return self.why(p.get('city'))
        if t == 'breakeven': return self.breakeven()
        if t == 'unclear': return Reply(f"I'm not sure what \"{', '.join(p['words'])}\" refers to, so I won't guess. Try naming it, such as *week 12*, *at 2 am* or *5 October*.", steps=["A number in the question didn't match a week, hour or date"])
        if t == 'unknown': return Reply(f"I don't have data for \"{', '.join(p['words'])}\", so I won't guess. The data covers Bengaluru, Mumbai, Gurugram and Hyderabad, from 3 August to 22 November 2026.", steps=["Part of the question is outside the data"])
        if t == 'halo':
            h = self.exp['halo']
            return Reply(f"No. Night customers placed {h['night_pre']:.2f} day orders each in the 8 weeks before launch and {h['night_post']:.2f} in the 8 weeks after. For everyone else it went from {h['other_pre']:.2f} to {h['other_post']:.2f}. The gap between those changes is {h['did']['diff']:+.2f} orders (95% CI {h['did']['lo']:+.2f} to {h['did']['hi']:+.2f}), so nights add orders at night but do not lift daytime orders.", None, None, ["Compared night customers with their own pre-launch orders"])
        d, sql, label, unit, by = self.query_metrics(p['metric'], p.get('by'), p.get('filters'), p.get('sort'), p.get('limit'))
        f = p.get('filters') or {}; bits = []
        if f.get('period'): bits.append(f"{f['period'].lower()} orders")
        if f.get('city'): bits.append(f['city'] if isinstance(f['city'], str) else ', '.join(f['city']))
        if f.get('store_id'): bits.append(f"store {f['store_id']}")
        if f.get('experiment_group'): bits.append({'free_delivery': 'free-delivery users', 'control': 'control users'}[f['experiment_group']])
        if f.get('promo_code'): bits.append(f"code {f['promo_code']}")
        if f.get('hour_ist') is not None: bits.append(f"hour {f['hour_ist']}:00")
        dd = [pd.Timestamp(f[x]).strftime('%-d %B' if os.name != 'nt' else '%#d %B') for x in ('date_from', 'date_to') if f.get(x)]
        wk = f.get('week'); bits.append((dd[0] if dd[0] == dd[-1] else ' to '.join(dd)) if dd else f"week{'s' if len(wk) > 1 else ''} {wk[0]}{f' to {wk[-1]}' if len(wk) > 1 else ''}" if wk else {'before_launch': 'weeks 1 to 8', 'all': 'all 16 weeks'}.get(f.get('scope'), 'since launch'))
        ctx, m = ', '.join(bits), p['metric']
        steps = [f"Metric: {label}", f"Scope: {ctx}"+(f"; split by {', '.join(DIMS[b][0].lower() for b in by)}" if by else ''), "Ran SQL on the cleaned orders"]
        if d.empty or d[m].isna().all() or (not by and m != 'orders' and d['orders'].iloc[0] == 0): return Reply(f"There are no delivered orders for that selection ({ctx}).", None, sql, steps, p)
        name = lambda r: ', '.join(str(r[b])[:10] if b == 'order_date' else f"{'Week ' if b == 'week' else 'Hour ' if b == 'hour_ist' else ''}{int(r[b]) if b in ('week', 'hour_ist') else r[b]}" for b in by)
        if not by: text = f"{label} ({ctx}): **{fmt(d[m].iloc[0], unit)}**" + (f", from {int(d['orders'].iloc[0]):,} orders." if m != 'orders' else '.')
        elif len(d) <= 4: text = f"{label} ({ctx}):\n\n" + '\n'.join(f"- {name(r)}: **{fmt(r[m], unit)}**" for _, r in d.iterrows())
        else:
            hi, lo = d.loc[d[m].idxmax()], d.loc[d[m].idxmin()]; a, b = ("Lowest", "highest") if p.get('sort') == 'asc' else ("Highest", "lowest")
            x, y = (lo, hi) if p.get('sort') == 'asc' else (hi, lo)
            text = f"{label} ({ctx}). {a}: **{name(x)} at {fmt(x[m], unit)}**; {b}: {name(y)} at {fmt(y[m], unit)}."
        return Reply(text, d, sql, steps, p, (by[0], m, unit) if len(by) == 1 and len(d) > 1 else None)

    # ---------- LLM planner ----------
    TOOLS = [
      ('query_metrics', "Get one metric from cleaned delivered orders. Defaults to since launch.", {'metric': {'type': 'string', 'enum': list(METRICS)}, 'by': {'type': 'array', 'items': {'type': 'string', 'enum': list(DIMS)}}, 'filters': {'type': 'object', 'description': "Optional keys: city, period (Night|Day), experiment_group (free_delivery|control), week (list of 1-16; launch = 9), store_id, hour_ist, promo_code (SAVE15|NIGHT15), date_from and date_to (YYYY-MM-DD, with scope all), scope (since_launch|before_launch|all)"}, 'sort': {'type': 'string', 'enum': ['asc', 'desc']}, 'limit': {'type': 'integer'}}, ['metric']),
      ('brief_answer', "Checked answer to one of the 12 brief questions, by number.", {'n': {'type': 'integer'}}, ['n']),
      ('experiment_readout', "Statistics for the free-delivery experiment.", {'topic': {'type': 'string', 'enum': ['summary', 'randomisation', 'novelty', 'conversion', 'margin', 'day']}}, ['topic']),
      ('decision', "Recommendation and per-city scenario if everyone pays the fee.", {}, []),
      ('business_rule', "Definition or formula from the business rules document.", {'term': {'type': 'string'}}, ['term']),
      ('what_if', "Simulate the 8 weeks under other choices. Leave out what is unchanged.", {'fee': {'type': 'string', 'enum': ['paid', 'free']}, 'cities': {'type': 'array', 'items': {'type': 'string', 'enum': sim.CITIES}, 'description': 'cities kept open'}, 'store_cost': {'type': 'number'}, 'rider_cost': {'type': 'number'}, 'order_change': {'type': 'number', 'description': 'fraction, -0.1 = 10% fewer'}, 'refund_share': {'type': 'number', 'enum': [0, 0.22, 1]}}, []),
      ('why_losing_money', "Break the night margin into its parts, for one city or all.", {'city': {'type': 'string', 'enum': sorted(VALID['city'])}}, []),
      ('break_even', "Orders a store needs per night to break even.", {}, []),
      ('forecast', "28-day night order forecast.", {'city': {'type': 'string', 'enum': ['All cities', *sorted(VALID['city'])]}}, []),
      ('run_sql', "Last resort: one read-only DuckDB SELECT. Tables: fact_orders(order_id, customer_id, store_id, city, ts_ist, week, period, hour_ist, hour_band, since_launch, gmv, discount, delivery_fee, refund_gmv, promo_code, delivered_minutes, promised_minutes, on_time, experiment_group, net_revenue, rider_cost, packaging_cost, store_cost, margin_before_store, margin), store_nights(store_id, city, night_date, store_cost, night_orders), user_experiment(customer_id, city, experiment_group, night_orders, day_orders, pre_orders).", {'sql': {'type': 'string'}}, ['sql'])]

    def _call(self, name, a):
        if name == 'query_metrics': return self.execute(dict(tool='query', metric=a['metric'], by=a.get('by') or [], filters=a.get('filters') or {}, sort=a.get('sort'), limit=a.get('limit')))
        if name == 'brief_answer': return self.verified(int(a['n']))
        if name == 'experiment_readout': return self.experiment(a.get('topic', 'summary'))
        if name == 'decision': return self.decision()
        if name == 'why_losing_money': return self.why(a.get('city'))
        if name == 'break_even': return self.breakeven()
        if name == 'what_if': return self.execute(dict(tool='whatif', args={k: v for k, v in a.items() if v is not None}))
        if name == 'business_rule':
            q = ' '+str(a['term']).lower()+' '; hit = max(((len(k), i) for i, (_, ks, _) in enumerate(self.rules) for k in ks if has(q, k)), default=None)
            if not hit: raise ValueError("No rule for that term.")
            return self.execute(dict(tool='rule', i=hit[1]))
        if name == 'forecast': return self.forecast(a.get('city', 'All cities'))
        if name == 'run_sql': return Reply('Query result below.', self.run_sql(a['sql']), a['sql'], ["Ran a custom read-only query"])
        raise ValueError(f"No tool called {name}")

    def _ask_llm(self, question, history):
        brief = '\n'.join(f"{n}. {a['question']}" for n, a in self.answers.items())
        msgs = [{'role': 'system', 'content': "You answer questions about Zippto's night grocery delivery. Always call a tool; never state a number a tool did not return, and never do your own arithmetic. "
                 "Night = 00:00-04:00 IST. Answer in 1 to 3 plain sentences. If the data can't answer, say so.\nBrief questions:\n"+brief}, *history[-6:], {'role': 'user', 'content': question}]
        tools = [{'type': 'function', 'function': {'name': n, 'description': d, 'parameters': {'type': 'object', 'properties': p, 'required': r}}} for n, d, p, r in self.TOOLS]
        last, seen, steps = None, question, []
        for _ in range(5):
            r = requests.post(self.llm['base_url'].rstrip('/')+'/chat/completions', timeout=90, headers={'Authorization': f"Bearer {self.llm.get('api_key') or 'none'}"},
                              json={'model': self.llm['model'], 'messages': msgs, 'tools': tools, 'temperature': 0}); r.raise_for_status()
            m = r.json()['choices'][0]['message']; calls = m.get('tool_calls') or []
            if not calls:
                if last is None: return None                       # the model skipped the tools: do not trust it
                text = (m.get('content') or '').strip()
                last.steps = steps; last.engine = self.llm['model']
                if text and self.grounded(text, seen): last.text = text
                else: steps.append("Model wording held a number no tool returned, so the tool's own answer is shown")
                return last
            msgs.append(m)
            for c in calls:
                try:
                    a = c['function'].get('arguments') or {}; rep = self._call(c['function']['name'], json.loads(a) if isinstance(a, str) else a); last = rep
                    steps += rep.steps; res = rep.text+('\n'+rep.df.head(30).to_csv(index=False) if rep.df is not None else '')
                except Exception as e: res = f"Error: {e}"; steps.append(f"{c['function']['name']} failed, trying again")
                seen += '\n'+res; msgs.append({'role': 'tool', 'tool_call_id': c.get('id', ''), 'content': res[:6000]})
        if last: last.steps = steps; last.engine = self.llm['model']
        return last

    @staticmethod
    def grounded(text, seen):
        nums = lambda s: [float(x.replace(',', '')) for x in re.findall(r'\d[\d,]*\.?\d*', s) if x.strip(',.')]
        pool = nums(seen)
        def ok(x, raw):
            dp = len(raw.split('.')[1]) if '.' in raw else 0
            return any(abs(round(y, dp)-x) < 1e-6 for y in pool) or x in (4, 8, 16, 24)
        return all(ok(float(t.replace(',', '')), t.replace(',', '')) for t in re.findall(r'\d[\d,]*(?:\.\d+)?', text) if t.strip(','))

    def ask(self, question, prev=None, history=None):
        """prev: plan of the previous reply (for follow-ups). history: chat messages for the LLM."""
        p = self.plan(question, prev)
        if self.llm and not (p and p['tool'] == 'verified'):       # brief questions always use the checked answers
            try:
                r = self._ask_llm(question, history or [])
                if r: return r
                note = "The model did not use a tool, so the built-in planner answered"
            except Exception as e: note = f"Model unavailable ({type(e).__name__}), so the built-in planner answered"
        else: note = None
        if not p:
            r = Reply("I can't map that to this data, so I won't guess. I can answer on orders, GMV, order value, margin, on-time, refunds, repeat rate and customers, split by city, store, hour, week, night or day, and experiment group. I can also cover the experiment, the forecast and the decision.\n\nTry: *Which store has the lowest night margin?*", steps=["No matching metric or topic found"])
        else:
            try: r = self.execute(p)
            except ValueError as e: r = Reply(str(e), steps=["The request was out of range"])
            r.plan = p
        if note: r.steps = r.steps+[note]
        return r

def llm_from_env(get=os.environ.get):
    """LLM_BASE_URL + LLM_MODEL (+ LLM_API_KEY) turn on the LLM planner. Local Ollama: http://localhost:11434/v1"""
    b, m = get('LLM_BASE_URL'), get('LLM_MODEL')
    return dict(base_url=b, model=m, api_key=get('LLM_API_KEY')) if b and m else None

if __name__ == '__main__':
    a, prev = DataAgent(llm_from_env()), None
    while (q := input('\nAsk (blank to quit): ').strip()):
        r = a.ask(q, prev); prev = r.plan or prev; print(r.text)
