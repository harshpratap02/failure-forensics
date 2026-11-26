# Failure Forensics for multi-step AI pipelines

When a multi-step LLM pipeline returns a bad answer, the final output rarely says which step broke. This project is an observability layer for a four-step document pipeline (intake, extraction, classification, summarization). It records every step, finds the step where a failure started, and turns human-confirmed failures into regression tests.

It is a portfolio project built in Google Colab on a free API tier. The benchmark is synthetic and written by the author, so read the numbers below as a demonstration of the method, not as real-world failure rates. The section "What this does not show" lists the limits.

## What it does

1. **Pipeline.** Typed Pydantic contracts between steps, with two prompt versions: v1 (baseline) and v2 (hardened).
2. **Tracing.** Each run is a trace with one span per step, holding the input, output, prompts, raw responses, tokens, latency, self-reported confidence and warnings. Traces are JSON files with a SQLite index.
3. **Backward analyzer.** Deterministic checks run first (dates and amounts in the summary that are not in the source document). An LLM judge reviews the steps the rules cannot judge. The result is a root-cause step, a failure category, a certainty level and an evidence chain with quotes checked against the text.
4. **Trace explorer.** Color-coded step nodes, a received/produced/expected diff, and a flag, confirm or override workflow.
5. **Feedback loop.** Confirmed reviews become eval cases. A regression runner replays them on a pipeline version, with repeats.

## Results

Measured on files in this repo (`results/metrics.json`, reproducible from `workspace/`).

| Measurement | Result |
|---|---|
| v1 on 50 generated documents | **17 fail** the ground-truth checks (34%) |
| v2 on the same documents | 0 fail |
| v1 / v2 on 10 hand-written variants | 2 / 0 fail |
| Document type accuracy, v1 / v2, generated set | 45/50 / 50/50. The v1 misses are all letters whose label depends on a labeling policy. |
| Trace status as a monitor, v1 failures | flagged **1 of 17** |
| Self-reported confidence of 4 or less as a monitor | 9 alerts, caught 3 of 17 |
| Deterministic rule layer | caught 12 of 17 at no model cost (it shares date parsing with the checker, so this is not independent evidence) |
| Regression, 19 cases x 3 repeats, v1 vs v2 | mean pass rate **0.04 vs 1.00** over 57 case runs each |
| LLM judge alone, hand-picked sample | located 5 of 9 real failures at the right step, blamed another step for 1 and missed 3 |
| Judge false alarms on clean traces | 0 of 3 (v1 sample), 1 of 8 (v2 sample) |

The main finding: status and self-reported confidence missed almost every real failure, so tracing plus deterministic checks is what found them.

## Screenshots

![Trace explorer on an OCR-damaged invoice. The trace status is degraded, and the red node marks the invented due date found by a deterministic rule.](docs/images/explorer.png)
*Trace explorer on an OCR-damaged invoice. The trace status is degraded, and the red node marks the invented due date found by a deterministic rule.*

![Failures by version and family, and what flagged the v1 failures.](docs/images/dashboard.png)
*Failures by version and family, and what flagged the v1 failures.*

![Share of known issues per regression run (3 repeats per case).](docs/images/regression.png)
*Share of known issues per regression run (3 repeats per case).*

## Run it

Reproduce the numbers from the saved traces (no API key needed):

```bash
git clone https://github.com/harshpratap02/failure-forensics.git
cd failure-forensics
pip install -r requirements.txt
python scripts/smoke_test.py
pip install -r requirements-app.txt
streamlit run app/streamlit_app.py
```

Run the pipeline on a new document (needs a Gemini API key and free-tier quota):

```bash
export GEMINI_API_KEY="your key"
python -c "from forensics import load; ns = load(); t = ns['run_traced']('demo', 'INVOICE 1 ...'); print(t.status)"
```

Docker (written but not built or run by the author, treat as untested):

```bash
docker build -t failure-forensics .
docker run -p 8501:8501 failure-forensics
```

## Repository layout

```text
forensics/parts/   the 45 numbered code parts, loaded in order into one namespace
forensics/loader.py  loads the parts and verifies the result
scripts/smoke_test.py  fresh-process check against the shipped data
workspace/         traces, diagnoses, reviews, eval cases, regression runs
results/metrics.json  every number in the table above
app/streamlit_app.py  read-only trace explorer and results viewer
docs/architecture.md  design, diagrams and limitations
```

## What this does not show

- **The benchmark is synthetic and I built it.** About a third of the generated documents were designed to hit v1's known weak spots, so the failure rates are illustrative.
- **v2 is not independently validated.** I wrote its rules after seeing v1's failures. It passed 10 hand-written variants (including three over-correction checks), but the same author wrote both sides. Documents from someone else would be the fair test.
- **The ground-truth checker is my encoding of the truth.** It once missed failures that the rule layer found, and I corrected it. The rules and the checker share date-parsing code.
- **The judge numbers come from small, hand-picked samples,** and some diagnoses were cached under earlier judge prompts. The judge also cannot enforce a labeling policy it was never given, such as treating a signed letter as correspondence.
- **Outputs vary at temperature 0.** Two cases passed once in 11 v1 runs, so a single run cannot prove a fix. This is why the regression runs use repeats.
- **One model family.** The pipeline and the judge are both Gemini models, so they may share blind spots.
- **No time-saved claim.** There is no manual-debugging baseline, so nothing here shows how much faster diagnosis is.
- **Departures from a typical production stack:** spans use OpenTelemetry-style IDs but not the OpenTelemetry SDK, the explorer is notebook HTML rather than a React app, and Docker and Streamlit were not run in the build environment.
- **Free-tier limits** (daily request caps and overload errors) shaped how the runs were done.

## License

MIT
