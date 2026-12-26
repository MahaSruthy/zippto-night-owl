# NightOwl IQ: Zippto night delivery

Are late-night grocery orders making or losing money? **Losing: ₹21.52 per night order, ₹6.32 lakh over 8 weeks.** Bengaluru can turn a profit if everyone pays the ₹25 fee. Mumbai is close. Gurugram and Hyderabad are not.

- **Live dashboard:** [zippto-night-owl-iq.streamlit.app](https://zippto-night-owl-iq.streamlit.app)
- **Report:** [reports/Report.pdf](reports/Report.pdf)
- **CFO memo (1 page):** [reports/CFO_memo.pdf](reports/CFO_memo.pdf)
- **Detailed analytics (all charts and tables):** [reports/Analytics.pdf](reports/Analytics.pdf)
- **The 12 answers with their queries:** [reports/answer_table.md](reports/answer_table.md)

![Home page](reports/dashboard.png)

## What makes it different

- **A skyline made of data.** On the home page each building is a store and each window is one night, lit if it made money. Only 141 of 896 are lit, and Gurugram and Hyderabad have one between them.
- **Decision Lab.** Change the fee, open cities, costs or refund treatment and see the 8 weeks replayed. The effect of the fee comes from the randomised experiment, not a guess.
- **An assistant that answers "what if".** For example, "What if everyone pays and we only keep Bengaluru?"

## Tech stack

| Layer | Tools |
|---|---|
| Language | Python 3.13, SQL |
| Data cleaning and SQL | DuckDB, pandas |
| Storage | Parquet, CSV, JSON |
| Statistics and experiment | SciPy, statsmodels, NumPy |
| Forecast | Weekday pattern model in pandas, tested against Holt-Winters (statsmodels) |
| Dashboard | Streamlit, Plotly, custom CSS and SVG |
| AI assistant | Rule-based planner in Python with DuckDB tools; optional LLM through any OpenAI-compatible API |
| Testing | pytest |
| Hosting | GitHub, Streamlit Community Cloud |

## Project structure

```text
zippto-night-owl/
├── data/
│   ├── raw/                 dataset as given, never edited (orders.csv is zipped to fit GitHub's 25 MB upload limit)
│   ├── processed/           cleaned tables and results written by src/build.py
│   └── documents/           business rules the AI assistant reads for definitions
├── reports/                 report, CFO memo, detailed analytics, answer table; analysis/ has one PDF per analysis
├── sql/                     cleaning, unit economics and the 12 question queries
├── src/
│   ├── dashboard.py         start here, opens the home page
│   ├── pages/               0_Home, 1_Analytics, 2_Reports, 3_AI_Assistant, 4_Decision_Lab
│   ├── simulator.py         what-if engine behind the Decision Lab
│   ├── ai_data_assistant.py the agent
│   ├── experiment_analysis.py  experiment, scenarios, forecast
│   ├── build.py             raw data to all results
│   └── common.py            theme and chart style
├── tests/
└── requirements.txt
```

## Run it

```
pip install -r requirements.txt
streamlit run src/dashboard.py
```

To rebuild everything from the raw data, and to test:

```
python src/build.py
python -m pytest
```

## Where to find each requirement

| Brief | File |
|---|---|
| M1 Data quality | `sql/01_clean.sql`, `data/processed/data_quality.csv` |
| M2 Unit economics | `sql/02_marts.sql` |
| M3 The 12 questions | `sql/questions/`, `reports/answer_table.csv` |
| M4 Experiment | `src/experiment_analysis.py`, `data/processed/experiment.json` |
| M5 Dashboard | `src/dashboard.py`, `src/pages/` |
| M6 CFO memo | `reports/CFO_memo.pdf` |
| M7 AI judgment | `reports/Report.pdf`, section 6 |
| Bonus: day orders, forecast, chat, simulator | `src/experiment_analysis.py`, `src/ai_data_assistant.py`, `src/simulator.py` |

## Choices that affect the numbers

- Night is 00:00 up to, not including, 04:00 IST, by the time of the order.
- Refunds belong to the original order. Refund rows are stamped 6 hours later.
- Margin follows the cost sheet: 22% of (GMV minus discount), plus delivery fee, minus rider, packaging and night store cost. Refunds are not in it; the report shows the effect of adding them.
- Night store cost covers all 16 night stores on all 56 nights.

## The AI assistant

A question becomes a plan, the plan calls a tool, and the tool runs SQL on the cleaned data. Each reply shows how it was worked out. The built-in planner needs no key and says so when it can't answer.

To use a language model for planning, create `.streamlit/secrets.toml` with `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY`. Any OpenAI-compatible endpoint with tool calling works, including Ollama. If the model writes a number that no tool returned, its wording is dropped and the tool's own answer is shown.
