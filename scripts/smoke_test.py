import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from forensics.loader import load, verify

namespace = load()
problems = verify(namespace)
for problem in problems:
    print("PROBLEM:", problem)

results = []


def check(name, passed):
    results.append((name, bool(passed)))
    print(("ok    " if passed else "FAIL  ") + name)


check("loader reported no problems", not problems)
check("no api key in the environment", namespace["GEMINI_API_KEY"] == "not-set")

trace = next(t for t in namespace["batch_traces"]("demo50", "v1") if t.doc_id == "d32_ocr_noise")
oracle = namespace["run_oracle"](trace, trace.metadata["checks"])
check("oracle fails the invented due date", oracle["verdict"] == "fail" and oracle["step"] == "summarization")

findings = namespace["hard_findings"](trace)
check("rule layer finds the invented date", bool(findings) and findings[0]["kind"] == "invented_dates")

diagnosis = namespace["analyze_trace"](trace, persist=False, force=True)
check("rules first diagnosis without a judge", diagnosis.judge_model == "rules" and diagnosis.root_cause_step == "summarization")

page = namespace["render_trace"](trace, diagnosis)
check("explorer html marks the root cause", "border-color:#d93025" in page)

table = namespace["headline"]()
v1 = table[(table["set"] == "demo50") & (table["version"] == "v1")]
check("headline reproduces 17 v1 failures", len(v1) == 1 and int(v1["oracle failures"].iloc[0]) == 17)

summary = namespace["reliability_summary"]("2026-11-24")
rates = dict(zip(summary["version"], summary["mean pass rate per case"]))
check("regression reproduces v1 near 0.04 and v2 at 1.0", rates.get("v2") == 1.0 and rates.get("v1", 1) <= 0.1)

failed = [name for name, passed in results if not passed]
print("SMOKE TEST PASSED" if not failed else "SMOKE TEST FAILED: " + ", ".join(failed))
sys.exit(1 if failed else 0)
