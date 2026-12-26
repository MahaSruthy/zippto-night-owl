"""Reports: the 12 answers, data quality and downloads."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import *

page("Reports")
st.title("Reports")
ans = out('answers.json')
PDF = 'application/pdf'
downloads((("Executive summary", 'CFO_memo.pdf', PDF), ("Detailed analytics", 'Analytics.pdf', PDF), ("Full report", 'Report.pdf', PDF), ("Answer table (CSV)", 'answer_table.csv', 'text/csv')))
tabs = st.tabs(["12 answers", "Data quality"])

with tabs[0]:
    st.subheader("The 12 questions"); st.markdown("Each answer was computed twice, in SQL and separately in pandas. The build stops if they differ.")
    st.markdown("| # | Question | Answer |\n|---|---|---|\n"+"\n".join(f"| {n} | {a['question']} | **{a['answer'].replace('; ', '<br>')}** |" for n, a in ans.items()), unsafe_allow_html=True); st.write("")
    n = st.selectbox("Show the query for", list(ans), format_func=lambda n: f"{n}. {ans[n]['question']}"); st.markdown(f"**{ans[n]['answer']}**"); st.dataframe(pd.DataFrame(ans[n]['rows']), hide_index=True); st.code(ans[n]['sql'], language='sql')

with tabs[1]:
    D = out('data_quality'); st.subheader(f"From {D.rows_before.iloc[0]:,} raw rows to {D.rows_after.iloc[-1]:,} delivered orders")
    f = go.Figure(go.Waterfall(orientation='h', y=['Raw rows', 'Duplicates', 'Test orders', 'Refund rows', 'Cancelled', 'Clean orders'], measure=['absolute']+['relative']*4+['total'], x=[D.rows_before.iloc[0], *[-(r.rows_before-r.rows_after) for r in D.iloc[2:].itertuples()], 0],
        text=[f"{D.rows_before.iloc[0]:,}", *[f"-{r.rows_before-r.rows_after:,}" for r in D.iloc[2:].itertuples()], f"{D.rows_after.iloc[-1]:,}"], textposition='outside', textfont_color=INK, cliponaxis=False, decreasing_marker_color=COST, increasing_marker_color=DAY, totals_marker_color=DAY, connector_line_color=GRID))
    style(f, 320, "Rows removed at each step (axis starts at 300,000)", False); f.update_yaxes(autorange='reversed', gridcolor='rgba(0,0,0,0)'); f.update_xaxes(range=[300000, 347000]); show(f)
    st.dataframe(D, hide_index=True, width='stretch', row_height=70, height=460, column_config={'issue': 'Issue', 'rows_affected': st.column_config.NumberColumn('Rows affected', format='localized'), 'fix': st.column_config.TextColumn('What was wrong and the fix', width='large'), 'rows_before': st.column_config.NumberColumn('Rows before', format='localized'), 'rows_after': st.column_config.NumberColumn('Rows after', format='localized')})
    report('data_quality', 'Data quality')
