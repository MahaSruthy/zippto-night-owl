import json, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).parents[1]; sys.path.insert(0, str(ROOT/'src'))
import ai_data_assistant as ag

@pytest.fixture(scope='module')
def a(): return ag.DataAgent()

def test_twelve_questions_return_checked_answers(a):
    for n, x in a.answers.items(): assert x['answer'] in a.ask(x['question']).text

def val(a, q): r = a.ask(q); return round(float(r.df[r.plan['metric']].iloc[0]), 2)

@pytest.mark.parametrize('q,v', [('night margin per order', -21.52), ('night margin in Hyderabad', -52.14), ('what is the day aov', 575.30),
    ('night on-time rate', 80.31), ('night refund rate', 2.72), ('night repeat rate', 85.72), ('total night margin', -631513.35)])
def test_free_form_matches_answer_table(a, q, v): assert val(a, q) == pytest.approx(v, abs=1)if 'total' in q else val(a, q) == v

def test_top_n_and_followup(a):
    assert len(a.ask('top 3 stores by gmv').df) == 3
    p = a.ask('night margin in Bengaluru').plan; assert a.ask('and Mumbai?', p).plan['filters']['city'] == 'Mumbai'

@pytest.mark.parametrize('q', ['Who is the CEO?', 'What is the weather in Mumbai?', 'margin in Delhi', 'orders in week 30'])
def test_refuses_what_it_cannot_answer(a, q): assert a.ask(q, dict(tool='query', metric='orders', by=[], filters={})).df is None

@pytest.mark.parametrize('s', ["DROP TABLE fact_orders", "SELECT 1; SELECT 2", "SELECT * FROM read_csv('/etc/passwd')", "COPY fact_orders TO 'x'"])
def test_sql_guard(a, s):
    with pytest.raises(Exception): a.run_sql(s)

def test_store_nights_and_cost_total(a):
    assert a.run_sql("SELECT count(*) n, sum(store_cost) c FROM store_nights").iloc[0].tolist() == [896, 2060800]

class Fake:
    """Stands in for an LLM endpoint: first asks for a tool, then words the reply."""
    def __init__(self, text): self.text, self.n = text, 0
    def __call__(self, *_, **__):
        self.n += 1
        m = {'role': 'assistant', 'tool_calls': [{'id': '1', 'function': {'name': 'query_metrics', 'arguments': json.dumps({'metric': 'margin', 'filters': {'period': 'Night'}})}}]} if self.n == 1 else {'role': 'assistant', 'content': self.text}
        return type('R', (), {'raise_for_status': lambda s: None, 'json': lambda s: {'choices': [{'message': m}]}})()

@pytest.mark.parametrize('text,kept', [('Each night order loses ₹21.52.', True), ('Each night order loses ₹35.10.', False)])
def test_llm_loop_and_number_guard(a, monkeypatch, text, kept):
    monkeypatch.setattr(ag.requests, 'post', Fake(text)); a.llm = dict(base_url='http://x', model='fake')
    r = a.ask('how bad are nights for margin'); a.llm = None
    assert (r.text == text) is kept and '21.52' in r.text

def test_llm_down_falls_back(a):
    a.llm = dict(base_url='http://127.0.0.1:9', model='none'); r = a.ask('night margin per order'); a.llm = None
    assert '-₹21.52' in r.text

def test_definitions(a):
    assert '22%' in a.ask('How is margin calculated?').text and '15 minutes' in a.ask('What does on-time mean?').text

@pytest.mark.parametrize('f', ['0_Home', '1_Analytics', '2_Reports', '3_AI_Assistant', '4_Decision_Lab'])
def test_pages_run(f):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT/'src/dashboard.py'), default_timeout=90).run().switch_page(f'pages/{f}.py').run()
    assert not at.exception and (at.title or at.subheader)

def test_simulator_matches_reported_figures():
    import simulator as sim, pandas as pd
    b = sim.load(); sc = pd.read_csv(ROOT/'data/processed/scenarios.csv').set_index('city')
    assert sim.total(sim.simulate(b))[0] == pytest.approx(-631513.43, abs=1)
    assert sim.simulate(b, 'paid').set_index('city').margin.to_dict() == pytest.approx(sc.fee_margin.to_dict(), abs=1)

@pytest.mark.parametrize('q,cities', [('What if we close Gurugram and Hyderabad?', ['Bengaluru', 'Mumbai']), ('What if everyone pays and we only keep Bengaluru?', ['Bengaluru']), ('What if we shut Gurugram and Hyderabad but keep Mumbai?', ['Bengaluru', 'Mumbai'])])
def test_what_if(a, q, cities): assert a.ask(q).plan['args']['cities'] == cities

@pytest.mark.parametrize('q,part', [('orders on 5 October', '3,135'), ('Why are nights losing money?', '₹70.23'), ('what is the break even orders', '37'), ('night orders with NIGHT15 promo', '5,317'),
    ('Which city is losing the most money at night?', 'Hyderabad'), ('What is contribution margin?', '22%'), ('how much did free delivery cost', '₹263,248'), ('hello', 'What if')])
def test_harder_questions(a, q, part): assert part in a.ask(q).text

@pytest.mark.parametrize('q', ['margin 500', 'orders on 45 october', 'orders in December', 'who are the top customers'])
def test_never_ignores_part_of_a_question(a, q): assert a.ask(q).df is None

def test_october_night_orders_match_store_nights(a):
    n = a.run_sql("SELECT sum(night_orders) n FROM store_nights WHERE night_date BETWEEN '2026-10-01' AND '2026-10-31'").n[0]
    assert a.ask('night orders in October').df.orders[0] == n

def test_per_day_is_a_split_by_date(a):
    r = a.ask('orders per day in october'); assert len(r.df) == 31 and 'period' not in r.plan['filters']
