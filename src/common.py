"""Shared by every page: theme, data loading, chart style."""
import json
from pathlib import Path
import duckdb, pandas as pd, plotly.graph_objects as go, streamlit as st

ROOT = Path(__file__).resolve().parents[1]; OUT = ROOT/'data/processed'; REPORTS = ROOT/'reports'
NIGHT, DAY, FREE, CTRL, GOOD, BAD, COST, INK, MUTED, GRID = '#f0a43a', '#4a90d9', '#f0a43a', '#8fa9c4', '#f0a43a', '#d9605a', '#5b7894', '#f8f1e3', '#afc6d5', '#294764'
OWL_ICON = str(Path(__file__).resolve().parent/'assets/owl.png')
CITY = ['Bengaluru', 'Mumbai', 'Gurugram', 'Hyderabad']
BANDS = ['00-04 Night', '04-08 Early', '08-12 Morning', '12-16 Afternoon', '16-20 Evening', '20-24 Late']
LAMP, DARK = '#ffb547', '#2b4763'      # a lit window made money, a dark one lost it
GROUPS = {'Free delivery': 'free_delivery', 'Control': 'control'}

MENU = [('0_Home', 'Home', ':material/home:'), ('1_Analytics', 'Analytics', ':material/bar_chart:'), ('4_Decision_Lab', 'Decision Lab', ':material/tune:'), ('2_Reports', 'Reports', ':material/description:'), ('3_AI_Assistant', 'AI Assistant', ':material/forum:')]

def page(title):
    st.set_page_config(page_title=f"NightOwl IQ | {title}", page_icon=OWL_ICON, layout="wide")
    st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;12..96,800&display=swap');
h1,h2,h3,.big{font-family:'Bricolage Grotesque','Source Sans Pro',sans-serif!important;letter-spacing:-.01em}
.block-container{padding-top:4rem;max-width:1360px}
.hero{background:linear-gradient(110deg,#163252 0%,#142d46 60%,#3a2618 100%);border:1px solid #294764;border-radius:16px;padding:22px 26px;margin-bottom:14px}
.hero h1{font-size:1.75rem;margin:0 0 6px;padding:0}.hero p{color:#b9c3da;margin:0;font-size:1rem;max-width:900px}
.kpi{background:#142d46;border:1px solid #294764;border-radius:12px;padding:16px 20px;min-height:118px;margin-bottom:14px}
.kpi .l{color:#c9d6e2;font-size:.98rem}.kpi .v{font-size:clamp(1.5rem,2.4vw,2.1rem);line-height:1.2;font-weight:700;margin:4px 0 3px;white-space:nowrap}.kpi .s{color:#afc6d5;font-size:.9rem}
.neg{color:#ff8a8a}
.stTabs [data-baseweb=tab]{font-size:.98rem;padding:8px 4px}.stTabs [data-baseweb=tab-list]{gap:20px}
.stApp{background:linear-gradient(135deg,#071426,#102844)}
[data-testid=stSidebar]{background:linear-gradient(180deg,#102844,#071426);border-right:1px solid #294563}
[data-testid=stSidebarNav] a:hover{background:#1c3b5a}
.card{background:#142d46;border:1px solid #294764;border-radius:15px;padding:18px 22px;min-height:128px;margin-bottom:8px}.card h3{margin:0 0 6px;padding:0;font-size:1.2rem}.card p{color:#b9c8d8;margin:0}
[data-testid=stChatMessage]{background:#142d46;border:1px solid #294764;border-radius:12px;padding:14px}
[data-testid=stBaseButton-primary],[data-testid=stBaseButton-primary] *,[data-tag],[data-tag] *,[data-baseweb=tag],[data-baseweb=tag] *{color:#071426!important}
.eyebrow{color:#afc6d5;font-size:.95rem;margin-bottom:6px}.big{font-size:clamp(2rem,4.2vw,3.3rem);font-weight:800;line-height:1.05;color:#f8f1e3;margin-bottom:12px}.lead{color:#c9d6e2;font-size:1.08rem;max-width:760px}
.key{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:4px}
.verdict{background:#142d46;border:1px solid #294764;border-radius:14px;padding:18px 22px;margin-bottom:10px}.verdict .l,.verdict .s{color:#afc6d5}.verdict .big{margin:4px 0 6px}.verdict.lit{background:#33280f;border-color:#ffb547}.verdict.lit .big{color:#ffb547}
[data-testid=stMain] [data-testid=stPageLink] a{background:#142d46;border:1px solid #294764;border-radius:10px;padding:12px 16px}[data-testid=stMain] [data-testid=stPageLink] a:hover{border-color:#ffb547}
h1{font-size:2.5rem!important}[data-testid=stExpander] details{background:#142d46;border-color:#294764;border-radius:12px}[data-testid=stExpander] img{border-radius:6px}
[data-testid=stDownloadButton] button,[data-testid=stButton] button{border-radius:10px;min-height:44px}[data-testid=stChatMessage] img{border-radius:8px}
</style>""", unsafe_allow_html=True)
    with st.sidebar:
        for f, name, ic in MENU: st.page_link(f'pages/{f}.py', label=name, icon=ic, width='stretch')

@st.cache_resource
def db():
    c = duckdb.connect()
    for t in ('fact_orders', 'store_nights'): c.execute(f"CREATE TABLE {t} AS SELECT * FROM read_parquet('{(ROOT/'data/processed'/t).as_posix()}.parquet')")
    return c
@st.cache_data
def q(sql): return db().cursor().execute(sql).df()
@st.cache_data
def out(n): return pd.read_csv(OUT/f'{n}.csv') if '.' not in n else json.loads((OUT/n).read_text(encoding='utf-8'))
def rs(v, d=2): return 'n/a' if pd.isna(v) else f"{'-' if v < 0 else ''}₹{abs(v):,.{d}f}"
def big(v): return f"{'-' if v < 0 else ''}₹{abs(v)/1e7:,.2f} Cr" if abs(v) >= 1e7 else f"{'-' if v < 0 else ''}₹{abs(v)/1e5:,.2f} L" if abs(v) >= 1e5 else rs(v, 0)
def style(f, h=340, title=None, legend=True, y=None, x=None):
    f.update_layout(height=h, title=dict(text=title or '', font=dict(size=15, color=INK), x=0, xanchor='left'), paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)', font=dict(color=MUTED, size=12.5),
        margin=dict(l=8, r=12, t=74 if legend else 44, b=8), showlegend=legend, legend=dict(orientation='h', y=1.0, yanchor='bottom', x=0), bargap=.38, bargroupgap=.08, hoverlabel=dict(bgcolor='#071426', font_color=INK))
    f.update_xaxes(showgrid=False, linecolor=GRID, title=x, automargin=True); f.update_yaxes(gridcolor=GRID, zerolinecolor='#5a678a', title=y, automargin=True)
    return f
def show(f, **k): return st.plotly_chart(f, width='stretch', config={'displayModeBar': False}, **k)
OWL = '''<svg viewBox="0 0 200 190" width="100%" role="img" aria-label="Owl on a wire at night"><style>.lid{animation:b 6s infinite;transform-origin:center;transform-box:fill-box}@keyframes b{0%,92%,100%{transform:scaleY(0)}95%{transform:scaleY(1)}}@media(prefers-reduced-motion:reduce){.lid{animation:none;transform:scaleY(0)}}</style>
<circle cx="160" cy="34" r="17" fill="#f8f1e3"/><circle cx="153" cy="29" r="15" fill="#102844"/>
<path d="M52 62 L62 30 L84 48 Q100 43 116 48 L138 30 L148 62 Q158 100 146 134 Q132 166 100 168 Q68 166 54 134 Q42 100 52 62Z" fill="#294764"/><path d="M74 118 Q100 104 126 118 Q128 150 100 160 Q72 150 74 118Z" fill="#1c3b5a"/>
<g stroke="#4a6b8c" stroke-width="3" fill="none" stroke-linecap="round"><path d="M88 126q6 6 12 0q6 6 12 0"/><path d="M92 139q4 5 8 0q4 5 8 0"/></g>
<circle cx="79" cy="82" r="21" fill="#071426"/><circle cx="121" cy="82" r="21" fill="#071426"/><circle cx="79" cy="82" r="15" fill="#ffb547"/><circle cx="121" cy="82" r="15" fill="#ffb547"/><circle cx="81" cy="83" r="7" fill="#071426"/><circle cx="119" cy="83" r="7" fill="#071426"/>
<g fill="#294764"><rect class="lid" x="57" y="60" width="44" height="44" rx="22"/><rect class="lid" x="99" y="60" width="44" height="44" rx="22"/></g><path d="M94 97 L106 97 L100 109Z" fill="#e76624"/>
<path d="M6 172 Q100 180 194 170" stroke="#afc6d5" stroke-width="2.5" fill="none"/><g stroke="#e76624" stroke-width="4" stroke-linecap="round"><path d="M84 166v9M92 167v9M108 167v9M116 166v9"/></g></svg>'''
def kpis(items, per_row=4):
    for i in range(0, len(items), per_row):
        for c, (l, v, s, neg) in zip(st.columns(per_row), items[i:i+per_row]): c.markdown(f"<div class=kpi><div class=l>{l}</div><div class='v{' neg' if neg else ''}'>{v}</div><div class=s>{s}</div></div>", unsafe_allow_html=True)
def report(name, title):
    """Show one analysis as a PDF on the page (its pages as pictures, so it works in every browser) with a download button."""
    f = REPORTS/'analysis'/f'{name}.pdf'; st.divider(); a, b = st.columns([3, 1], vertical_alignment='center')
    a.subheader(f"{title}: PDF report"); b.download_button("Download PDF", f.read_bytes(), f"NightOwl_{name}.pdf", 'application/pdf', width='stretch', key=f'pdf_{name}', type='primary', icon=':material/download:')
    with st.expander("View the PDF here", icon=':material/visibility:'):
        for img in sorted(f.parent.glob(f'{name}-*.png')): st.image(img.read_bytes(), width='stretch')
def downloads(files):
    for c, (label, f, mime) in zip(st.columns(len(files)), files): c.download_button(label, (REPORTS/f).read_bytes(), f, mime, width='stretch', icon=':material/download:')
def bars(x, y, colors, fmt, **k):
    return go.Figure(go.Bar(x=x, y=y, marker=dict(color=colors, cornerradius=4), text=[fmt(v) for v in y], textposition='outside', textfont_color=INK, cliponaxis=False, hovertemplate='%{x}: %{text}<extra></extra>', **k))

