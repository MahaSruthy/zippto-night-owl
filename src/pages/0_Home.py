"""Home: the verdict, the skyline of 896 store-nights, and the decision for each city."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import *

page("Home")
ans, wk, w, sc = out('answers.json'), out('experiment_weekly'), out('store_night_margin'), out('scenarios').set_index('city')
m = {r['period']: r for r in ans['6']['rows']}; lit = w[w.margin > 0]

@st.cache_data
def skyline():
    """16 buildings = 16 stores. Each has 56 windows = 56 nights (a row is a week, Monday to Sunday). Lit = made money."""
    s, x = [], 24
    roofs = ('<path d="M4 0V-14H22V0Z"/>', '<path d="M31 0V-26" stroke="#1d3c5c" stroke-width="3"/>', '<path d="M8 0L31 -16L54 0Z"/>', '<path d="M36 0V-10H56V0Z"/>')
    for c in CITY:
        x0 = x
        for i, sid in enumerate(sorted(w[w.city == c].store_id.unique())):
            d = w[w.store_id == sid].sort_values('night_date').reset_index(drop=True); top = 96
            s.append(f'<g transform="translate({x} {top})" fill="#1d3c5c">{roofs[i]}<rect width="62" height="196" rx="2" fill="#132c47"/>')
            for j, r in d.iterrows():
                on = r.margin > 0; cls = ' class="tw"' if on and j % 5 == 0 else ''
                s.append(f'<rect{cls} x="{6+(j%7)*7.4:.1f}" y="{10+(j//7)*21}" width="5.4" height="12" rx="1" fill="{LAMP if on else "#24435f"}"><title>{sid}, {r.night_date}: {r.night_orders} orders, {rs(r.margin, 0)}</title></rect>')
            s.append(f'<path d="M25 196V180H37V196Z" fill="#0b1d33"/></g>'); x += 68
        n = int((lit.city == c).sum()); mid = (x0+x-6)/2
        s.append(f'<text x="{mid}" y="322" text-anchor="middle" fill="#f8f1e3" font-size="17" font-weight="700">{c}</text><text x="{mid}" y="343" text-anchor="middle" fill="{LAMP if n > 1 else MUTED}" font-size="14">{n} of 224 nights lit</text>'); x += 26
    stars = ''.join(f'<circle cx="{(k*173)%1180+10}" cy="{(k*59)%74+6}" r="{1+k%3*.4:.1f}" fill="#c9d6e2" opacity="{.35+k%4*.15:.2f}"/>' for k in range(34))
    return f'''<svg viewBox="0 0 1200 352" width="100%" role="img" aria-label="Skyline of 16 night stores. {len(lit)} of {len(w)} windows are lit."><style>.tw{{animation:tw 5s ease-in-out infinite}}@keyframes tw{{50%{{opacity:.72}}}}@media(prefers-reduced-motion:reduce){{.tw{{animation:none}}}}</style>{stars}<circle cx="1140" cy="40" r="22" fill="#f8f1e3"/><circle cx="1131" cy="34" r="19" fill="#0c1f36"/>{''.join(s)}<path d="M0 292H1200" stroke="#294764" stroke-width="3"/></svg>'''

st.markdown(f"""<style>.sky{{background:linear-gradient(180deg,#0a1a2f,#123050);border:1px solid #294764;border-radius:18px;padding:14px 16px 8px;overflow-x:auto}}.sky svg{{min-width:760px;display:block}}
.city{{background:#142d46;border:1px solid #294764;border-top:4px solid var(--c);border-radius:14px;padding:16px 18px;margin-bottom:12px;min-height:232px}}.city .t{{display:flex;justify-content:space-between;align-items:center;gap:8px;font-weight:700;font-size:1.15rem}}
.tag{{background:var(--c);color:#071426;border-radius:20px;padding:2px 11px;font-size:.82rem;font-weight:700;white-space:nowrap}}.city .n{{font-size:1.7rem;font-weight:700;margin:10px 0 0}}.city small{{color:#afc6d5;font-size:.88rem}}.track{{height:9px;background:#0b1d33;border-radius:6px;margin:14px 0 6px;position:relative}}.track i{{display:block;height:9px;border-radius:6px;background:var(--c)}}.track b{{position:absolute;top:-4px;width:2px;height:17px;background:#f8f1e3}}
.city{{min-height:214px}}.step{{background:#142d46;border:1px solid #294764;border-radius:14px;padding:16px 18px;min-height:158px;margin-bottom:12px}}.step .n{{color:{LAMP};font-weight:700;font-size:1.6rem}}.step p{{margin:6px 0 0;color:#c9d6e2}}</style>""", unsafe_allow_html=True)

a, b = st.columns([5, 1], vertical_alignment='center')
a.markdown(f"""<div class=eyebrow>NightOwl IQ &nbsp;/&nbsp; Zippto night delivery, midnight to 4 AM</div>
<div class=big>Are nights worth it? Not yet.</div>
<p class=lead>Zippto lost <b>{big(-w.margin.sum())}</b> on night delivery in 8 weeks. Charging everyone the ₹25 fee and running only Bengaluru and Mumbai would have turned that into a small profit.</p>""", unsafe_allow_html=True)
b.markdown(OWL.replace('<circle cx="160" cy="34" r="17" fill="#f8f1e3"/><circle cx="153" cy="29" r="15" fill="#102844"/>\n', ''), unsafe_allow_html=True)
r8, r12 = ans['8']['rows'][0], ans['12']['rows'][0]
kpis([("Night margin per order", rs(m['Night']['margin_per_order']), f"day: {rs(m['Day']['margin_per_order'])}", 1), ("Night share of orders", f"{ans['3']['rows'][0]['night_share_pct']}%", f"{ans['3']['rows'][0]['night_orders']:,} night orders", 0),
      ("Night repeat rate", f"{r8['night_repeat_rate_pct']}%", "ordered 2+ times", 0), ("Free-delivery lift", f"+{r12['lift_pct']}%", f"down to {abs(wk.lift.iloc[-1]):.0f}% by week 16", 0)])

st.subheader(f"Only {len(lit)} of {len(w)} store-nights made money")
st.markdown(f"<div class=sky>{skyline()}</div>", unsafe_allow_html=True)
st.caption("Each building is a store and each window is one night, 28 September to 22 November 2026. A lit window made money. Hover over a window to see that night.")

st.subheader("What to do in each city")
PLAN = {'Bengaluru': ('Keep', LAMP), 'Mumbai': ('4-week trial', '#8fc1ea'), 'Gurugram': ('Pause', '#e58079'), 'Hyderabad': ('Pause', '#e58079')}
for col, c in zip(st.columns(4), CITY):
    r = sc.loc[c]; tag, colr = PLAN[c]; top = 50
    col.markdown(f"""<div class=city style="--c:{colr}"><div class=t>{c}<span class=tag>{tag}</span></div><div class=n>{rs(r.actual_margin/r.all_orders)}</div><small>margin per night order today</small>
<div class=track><i style="width:{min(r.fee_density/top, 1)*100:.0f}%"></i><b style="left:{r.breakeven_density_paid/top*100:.0f}%"></b></div><small>{r.fee_density:.1f} orders, needs {r.breakeven_density_paid:.1f}</small><br><small>8 weeks with fee: <b>{big(r.fee_margin)}</b></small></div>""", unsafe_allow_html=True)
st.caption("The bar is orders per store per night if everyone pays ₹25, and the white mark is break-even. Orders and the fee result are estimates for the same 8 weeks, scaled from the randomised group that paid ₹25.")

st.subheader("Why")
for col, (n, t) in zip(st.columns(3), ((rs(m['Night']['store_per_order']), "store cost on each night order. The order itself earns "+rs(m['Night']['margin_per_order']+m['Night']['store_per_order'])+" before that."), (rs(out('experiment.json')['cost']['cost_per_extra_order'], 0), "lost for every extra order that free delivery brought in, and the effect faded to zero."), ("37 orders", "a night is what a store needs once everyone pays. Gurugram and Hyderabad get about 21."))):
    col.markdown(f"<div class=step><div class=n>{n}</div><p>{t}</p></div>", unsafe_allow_html=True)
c1, c2, c3 = st.columns(3)
c1.page_link('pages/4_Decision_Lab.py', label="Try your own plan", icon=":material/tune:", width='stretch'); c2.page_link('pages/1_Analytics.py', label="See the analysis", icon=":material/bar_chart:", width='stretch'); c3.page_link('pages/3_AI_Assistant.py', label="Ask a question", icon=":material/forum:", width='stretch')
st.html('<style>svg[aria-label^=Owl]{max-width:170px}</style>')
