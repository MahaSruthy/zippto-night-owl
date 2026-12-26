"""AI Assistant: ask the data in plain English."""
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import *
import ai_data_assistant as ag

page("AI Assistant")
st.title("AI Assistant")

@st.cache_resource
def data_agent(base, model, key): return ag.DataAgent(dict(base_url=base, model=model, api_key=key) if base and model else None)

EXAMPLES = ["Why are nights losing money?", "Did the free delivery lift fade?", "What if everyone pays and we only keep Bengaluru?", "How is margin calculated?", "Should we shut Gurugram at night?", "Which store has the lowest night margin?"]
def secret(k):
    try: return st.secrets.get(k) or os.environ.get(k)
    except Exception: return os.environ.get(k)
def chart(c, d):
    x, y, u = c; c_ = d[d[y].notna()]; lab = [ag.fmt(v, u) if not (y == 'forecast') else f"{v:,.0f}" for v in c_[y]]
    if x in ('week', 'date', 'order_date') and len(c_) > 2: f = go.Figure(go.Scatter(x=c_[x], y=c_[y], mode='lines+markers', line=dict(color=NIGHT, width=2.5), marker_size=7, text=lab, hovertemplate='%{x}: %{text}<extra></extra>'))
    else: f = bars(c_[x].astype(str), c_[y], [BAD if v < 0 else DAY for v in c_[y]], lambda v: ag.fmt(v, u)); f.update_xaxes(type='category')
    return style(f, 300, legend=False)
base, model, key = (secret(k) for k in ('LLM_BASE_URL', 'LLM_MODEL', 'LLM_API_KEY'))
A = data_agent(base, model, key)
st.caption(f"Planner: {model}. " if A.llm else "Planner: built-in, no API key needed. ")
st.markdown("Every number comes from a query on the cleaned data. Open **How I got this** under a reply to check it.")
S = st.session_state; S.setdefault('chat', []); S.setdefault('plan', None); ask = None
for row in (EXAMPLES[:3], EXAMPLES[3:]):
    for c, x in zip(st.columns(3), row):
        if c.button(x, width='stretch', key=x): ask = x
typed = st.chat_input("Ask about orders, margin, refunds, on-time, the experiment..."); ask = typed or ask
if ask:
    with st.spinner("Checking the data..."): r = A.ask(ask, S.plan, [{'role': m['role'], 'content': m['text']} for m in S.chat])
    S.plan = r.plan or S.plan; S.chat += [dict(role='user', text=ask), dict(role='assistant', text=r.text, r=r)]
for i, m in enumerate(reversed([S.chat[j:j+2] for j in range(0, len(S.chat), 2)])):
    with st.chat_message('user', avatar=':material/person:'): st.write(m[0]['text'])
    with st.chat_message('assistant', avatar=OWL_ICON):
        r = m[1]['r']; st.markdown(r.text)
        if r.chart and r.df is not None: show(chart(r.chart, r.df), key=f"ch{len(S.chat)-i}")
        with st.expander("How I got this"):
            st.markdown('\n'.join(f"{n}. {s}" for n, s in enumerate(r.steps, 1)))
            if r.sql: st.code(r.sql, language='sql')
            if r.df is not None: st.dataframe(r.df, hide_index=True)
if S.chat and st.button("Clear chat"): S.chat, S.plan = [], None; st.rerun()
