def values_match(a: Any, b: Any) -> bool:
    x, y = normalize(str(a)), normalize(str(b))
    if x == y:
        return True
    return min(len(x), len(y)) >= 4 and (x in y or y in x)


def find_field(fields: List[Dict[str, Any]], name: str) -> Optional[Dict[str, Any]]:
    for field in fields:
        if field_covers(name, field["name"]):
            return field
    return None


def check_classification(case: EvalCase, produced: Dict[str, Any], trace: Trace) -> tuple:
    if not case.acceptable_types:
        return "unscored", "no accepted document type recorded for this case"
    got = produced.get("doc_type")
    if got in case.acceptable_types:
        return "pass", f"classified as {got}"
    return "fail", f"classified as {got}, accepted {case.acceptable_types}"


def check_extraction(case: EvalCase, produced: Dict[str, Any], trace: Trace) -> tuple:
    found = [normalize(entity["text"]) for entity in produced.get("entities", [])]

    def present(text: str) -> bool:
        return any(values_match(text, item) for item in found)

    expected = (case.corrected_output or {}).get("entities") or []
    expected_texts = [normalize(entity["text"]) for entity in expected]
    forbidden = [
        entity["text"]
        for entity in (case.bad_output or {}).get("entities", [])
        if normalize(entity["text"]) not in expected_texts and not is_grounded(entity["text"], case.input_text)
    ]
    if not expected and not forbidden:
        return "unscored", "no corrected entities and no ungrounded entities to check against"

    problems = [f"missing entity {entity['text']!r}" for entity in expected if not present(entity["text"])]
    problems += [f"hallucinated entity returned again: {text!r}" for text in forbidden if present(text)]
    return ("fail", "; ".join(problems)) if problems else ("pass", "corrected entities present, hallucinations absent")


def check_summarization(case: EvalCase, produced: Dict[str, Any], trace: Trace) -> tuple:
    fields = produced.get("key_fields", [])
    expected = (case.corrected_output or {}).get("key_fields")
    if expected:
        problems = []
        for item in expected:
            match = find_field(fields, item["name"])
            if match is None:
                problems.append(f"missing field {item['name']!r}")
            elif not values_match(item["value"], match["value"]):
                problems.append(f"{item['name']!r} is {match['value']!r}, expected {item['value']!r}")
        return ("fail", "; ".join(problems)) if problems else ("pass", "all corrected fields match")

    doc_type = (trace.final_output or {}).get("doc_type")
    if case.category == "context_loss" and doc_type in SUMMARY_FOCUS and doc_type != "other":
        gaps = missing_focus_items(doc_type, [field["name"] for field in fields])
        return ("fail", f"required items still missing: {', '.join(gaps)}") if gaps else ("pass", "required items covered")
    return "unscored", "no corrected key_fields to compare against"


CHECKS = {
    "extraction": check_extraction,
    "classification": check_classification,
    "summarization": check_summarization,
}


def evaluate_case(case: EvalCase, trace: Trace) -> tuple:
    if case.failing_step not in CHECKS:
        return "unscored", f"no automatic check for step {case.failing_step}"
    if trace.error or any(span.status == "error" for span in trace.spans):
        return "error", trace.error or "a pipeline step raised an error"
    produced = visible_dict(get_span(trace, case.failing_step))
    if produced is None:
        return "unscored", "the step produced no output"
    try:
        return CHECKS[case.failing_step](case, produced, trace)
    except Exception as exc:
        return "unscored", f"check failed, {describe_exception(exc)}"


def combine_outcomes(outcomes: List[str]) -> str:
    scored = [item for item in outcomes if item in ("pass", "fail")]
    if not scored:
        return "unscored" if "unscored" in outcomes else "error"
    if all(item == "pass" for item in scored):
        return "pass"
    if all(item == "fail" for item in scored):
        return "fail"
    return "flaky"


def summarize_results(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    counts = pd.Series([item["verdict"] for item in results]).value_counts().to_dict()
    passed, failed, flaky = counts.get("pass", 0), counts.get("fail", 0), counts.get("flaky", 0)
    scored = passed + failed + flaky
    return {
        "cases": len(results),
        "resolved": passed,
        "still_failing": failed,
        "flaky": flaky,
        "unscored": counts.get("unscored", 0),
        "errors": counts.get("error", 0),
        "resolved_rate": round(passed / scored, 2) if scored else None,
    }


def run_regression(label: str = "", repeats: int = 1, case_ids: Optional[List[str]] = None) -> pd.DataFrame:
    cases = [case for case in load_cases() if case_ids is None or case.case_id in case_ids]
    if not cases:
        print("No eval cases yet. Save a review in the explorer first.")
        return pd.DataFrame()

    run_id = datetime.now(timezone.utc).strftime("run_%Y%m%d_%H%M%S")
    started = now_iso()
    results: List[Dict[str, Any]] = []
    try:
        for case in cases:
            outcomes, details, trace_ids = [], [], []
            for _ in range(repeats):
                trace = run_traced(
                    case.doc_id,
                    case.input_text,
                    metadata={"source": "eval_run", "eval_run_id": run_id, "case_id": case.case_id},
                    persist=False,
                )
                (RUN_TRACES_DIR / f"{trace.trace_id}.json").write_text(trace.model_dump_json(indent=2), encoding="utf-8")
                outcome, detail = evaluate_case(case, trace)
                outcomes.append(outcome)
                details.append(detail)
                trace_ids.append(trace.trace_id)
            results.append(
                {
                    "case_id": case.case_id,
                    "doc_id": case.doc_id,
                    "step": case.failing_step,
                    "category": case.category,
                    "verdict": combine_outcomes(outcomes),
                    "runs": outcomes,
                    "detail": " | ".join(dict.fromkeys(details)),
                    "trace_ids": trace_ids,
                }
            )
            print(f"{case.case_id}  {case.doc_id}: {results[-1]['verdict']}")
    except KeyboardInterrupt:
        print("Interrupted, saving the cases finished so far.")

    if not results:
        return pd.DataFrame()

    summary = summarize_results(results)
    run = {
        "run_id": run_id,
        "label": label,
        "started_at": started,
        "pipeline_version": PIPELINE_VERSION,
        "pipeline_model": MODEL,
        "repeats": repeats,
        "summary": summary,
        "results": results,
    }
    (RUNS_DIR / f"{run_id}.json").write_text(json.dumps(run, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n", summary)
    return pd.DataFrame(results)[["case_id", "doc_id", "step", "category", "verdict", "runs", "detail"]]


def regression_history() -> pd.DataFrame:
    rows = []
    for path in sorted(RUNS_DIR.glob("run_*.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        rows.append(
            {
                "run_id": run["run_id"],
                "started_at": run["started_at"],
                "label": run["label"],
                "version": run["pipeline_version"],
                **run["summary"],
            }
        )
    return pd.DataFrame(rows)


def plot_regression_trend() -> None:
    history = regression_history()
    if history.empty:
        print("No regression runs yet.")
        return
    names = [label or run_id for label, run_id in zip(history["label"], history["run_id"])]
    figure = go.Figure()
    figure.add_trace(go.Scatter(x=names, y=history["resolved"], mode="lines+markers", name="resolved"))
    figure.add_trace(go.Scatter(x=names, y=history["still_failing"], mode="lines+markers", name="still failing"))
    figure.add_trace(go.Scatter(x=names, y=history["flaky"], mode="lines+markers", name="flaky"))
    figure.update_layout(title="Known issues over regression runs", yaxis_title="eval cases", height=380)
    figure.show()
