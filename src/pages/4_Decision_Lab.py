"""Decision Lab: change the plan and see the 8 weeks replayed."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import *
import simulator as sim

page("Decision Lab")
st.title("Decision Lab"); st.markdown("Change the plan and see how the 8 weeks would have ended.")
base, S = sim.load(), st.session_state
FEES = {"As it was (half free)": 'today', "Everyone pays ₹25": 'paid', "Everyone free": 'free'}
DEF = dict(fee="As it was (half free)", cities=sim.CITIES, store=2300, rider=58, chg=0, ref="Leave out (cost sheet)")
def preset(**k): S.update({**DEF, **k})
for k, v in DEF.items(): S.setdefault(k, v)
for c, (label, k) in zip(st.columns(4), (("What happened", {}), ("Our recommendation", dict(fee="Everyone pays ₹25", cities=['Bengaluru', 'Mumbai'])), ("Bengaluru only", dict(fee="Everyone pays ₹25", cities=['Bengaluru'])), ("Free for everyone", dict(fee="Everyone free")))):
    c.button(label, on_click=preset, kwargs=k, width='stretch')
L, R = st.columns([2, 3], gap='large')
with L:
    st.radio("Night delivery fee", list(FEES), key='fee'); st.multiselect("Cities open at night", sim.CITIES, key='cities')
    st.slider("Night store cost, ₹ per store per night", 1000, 3500, step=50, key='store'); st.slider("Rider cost, ₹ per order", 30, 80, key='rider')
    st.slider("Change in night orders, %", -40, 60, step=5, key='chg', help="Your own assumption. The fee choice already includes the change in orders that the experiment measured."); st.selectbox("How refunds count", list(sim.REFUND), key='ref')
d = sim.simulate(base, FEES[S.fee], S.cities, S.store, S.rider, S.chg/100, sim.REFUND[S.ref]); v, hw = sim.total(d); now = sim.total(sim.simulate(base))[0]
with R:
    good = v > 0
    st.markdown(f"""<div class='verdict {'lit' if good else ''}'><div class=l>Night margin over 8 weeks</div><div class=big>{big(v)}</div>
<div class=s>{f'95% range {big(v-hw)} to {big(v+hw)}. ' if hw else ''}{'Same as what happened.' if abs(v-now) < 1 else f"{big(abs(v-now))} {'better' if v > now else 'worse'} than what happened."}</div></div>""", unsafe_allow_html=True)
    f = bars(d.city, d.margin, [LAMP if x > 0 else COST for x in d.margin], lambda x: big(x) if x else 'Closed'); lo, hi = min(d.margin.min(), 0), max(d.margin.max(), 0); pad = max(hi-lo, 1)*.16
    style(f, 300, "Night margin by city", False); f.update_yaxes(range=[lo-pad, hi+pad]); show(f)
    t = d[d.open]
    if len(t): st.dataframe(pd.DataFrame({'City': t.city, 'Orders per store per night': t.orders_per_store.map('{:.1f}'.format), 'Needed to break even': t.breakeven.map(lambda x: 'Never' if x == float('inf') else f"{x:.1f}"), 'Verdict': ['Clears it' if a >= b else 'Falls short' for a, b in zip(t.orders_per_store, t.breakeven)]}), hide_index=True, width='stretch')
    else: st.info("No city is open, so there is no night cost and no night margin.")
st.caption("Orders and margin under the paid and free options are scaled from the two randomised groups, so the effect of the fee is measured, not assumed. The range covers sampling error only. Closing a city removes its whole night store cost, which holds only if that cost really stops.")
report('decision', 'Decision plans')
