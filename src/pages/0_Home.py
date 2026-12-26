"""Home: the verdict, and 896 store-nights drawn as windows."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import *

page("Home")
ans, wk, w = out('answers.json'), out('experiment_weekly'), out('store_night_margin')
m = {r['period']: r for r in ans['6']['rows']}; lit = w[w.margin > 0]; far = lit[lit.city.isin(['Gurugram', 'Hyderabad'])]
a, b = st.columns([4, 1], vertical_alignment='center')
a.markdown(f"""<div class=eyebrow>NightOwl IQ &nbsp;/&nbsp; Zippto night delivery, midnight to 4 AM</div>
<div class=big>Only {len(lit)} of {len(w)} store-nights made money.</div>
<p class=lead>Each night order loses <b>{rs(-m['Night']['margin_per_order'])}</b>, or <b>{big(-w.margin.sum())}</b> over 8 weeks. End free delivery, keep Bengaluru, give Mumbai 4 weeks to prove itself, and pause Gurugram and Hyderabad.</p>""", unsafe_allow_html=True)
b.markdown(OWL, unsafe_allow_html=True)

st.subheader("Every store, every night")
st.markdown(f"<span class=key style='background:{LAMP}'></span> Lit: the store made money that night &nbsp;&nbsp; <span class=key style='background:{DARK}'></span> Dark: it lost money", unsafe_allow_html=True)
order = [s for c in CITY for s in sorted(w[w.city == c].store_id.unique())]; ypos, y = {}, 0
for i, s in enumerate(order): y += 1 if i % 4 else 1.7; ypos[s] = y
w['y'] = w.store_id.map(ypos); f = go.Figure()
for on, col, name in ((False, DARK, 'Lost money'), (True, LAMP, 'Made money')):
    d = w[(w.margin > 0) == on]
    f.add_scatter(x=d.night_date, y=d.y, mode='markers', name=name, marker=dict(symbol='square', size=13, color=col, line_width=0), customdata=[[s, c, n, rs(v, 0)] for s, c, n, v in zip(d.store_id, d.city, d.night_orders, d.margin)],
                  hovertemplate='%{customdata[0]}, %{customdata[1]}<br>%{x|%d %b}: %{customdata[2]} orders<br>Margin %{customdata[3]}<extra></extra>')
style(f, 470, legend=False); f.update_layout(margin=dict(l=8, r=8, t=8, b=8))
f.update_yaxes(autorange='reversed', showgrid=False, zeroline=False, tickvals=[sum(ypos[s] for s in order[i*4:i*4+4])/4 for i in range(4)], ticktext=[f"<b>{c}</b><br>{int((lit.city == c).sum())} of 224 lit" for c in CITY], tickfont=dict(size=13, color=INK))
f.update_xaxes(range=['2026-09-27', '2026-11-23'], dtick=14*86400000, tick0='2026-09-28', tickformat='%d %b', linecolor='rgba(0,0,0,0)'); show(f)
st.caption(f"Each window is one store on one night, 28 September to 22 November 2026. Gurugram and Hyderabad together had {len(far)} profitable night in 448. Hover over a window for details.")

r8, r12 = ans['8']['rows'][0], ans['12']['rows'][0]
kpis([("Night margin per order", rs(m['Night']['margin_per_order']), f"day: {rs(m['Day']['margin_per_order'])}", 1), ("Night share of orders", f"{ans['3']['rows'][0]['night_share_pct']}%", "since 28 September", 0),
      ("Night repeat rate", f"{r8['night_repeat_rate_pct']}%", "2+ night orders", 0), ("Free-delivery lift", f"+{r12['lift_pct']}%", f"{abs(wk.lift.iloc[-1]):.0f}% by week 16", 0)])
st.write("")
c1, c2 = st.columns(2)
c1.page_link('pages/4_Decision_Lab.py', label="Try your own plan in the Decision Lab", icon=":material/tune:", width='stretch'); c2.page_link('pages/3_AI_Assistant.py', label="Ask the data a question", icon=":material/forum:", width='stretch')
