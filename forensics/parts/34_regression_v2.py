
def run_regression(label="", repeats=1, case_ids=None, version=None):
    if version is not None:
        set_pipeline_version(version)
    cases = [case for case in load_cases() if case_ids is None or case.case_id in case_ids]
    if not cases:
        print("No eval cases yet. Save a review in the explorer first.")
        return pd.DataFrame()

    run_id = datetime.now(timezone.utc).strftime("run_%Y%m%d_%H%M%S")
    started = now_iso()
    print(f"Running {len(cases)} eval cases on pipeline {ACTIVE_VERSION}")
    results = []
    stopped = None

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
                if is_infrastructure_error(trace):
                    stopped = clip(trace.error or "service unavailable", 220)
                    break
                (RUN_TRACES_DIR / f"{trace.trace_id}.json").write_text(trace.model_dump_json(indent=2), encoding="utf-8")
                outcome, detail = evaluate_case(case, trace)
                outcomes.append(outcome)
                details.append(detail)
                trace_ids.append(trace.trace_id)
            if stopped:
                break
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
        stopped = "interrupted by the user"

    if not results:
        print("\nStopped before the first case finished:", stopped or "no results")
        return pd.DataFrame()

    summary = summarize_results(results)
    run = {
        "run_id": run_id,
        "label": label or ACTIVE_VERSION,
        "started_at": started,
        "pipeline_version": ACTIVE_VERSION,
        "pipeline_model": MODEL,
        "repeats": repeats,
        "complete": stopped is None,
        "stopped_reason": stopped,
        "cases_planned": len(cases),
        "summary": summary,
        "results": results,
    }
    (RUNS_DIR / f"{run_id}.json").write_text(json.dumps(run, indent=2, ensure_ascii=False), encoding="utf-8")

    if stopped:
        print(f"\nStopped after {len(results)} of {len(cases)} cases: {stopped}")
        print("This run is marked incomplete and is left out of the history and the chart. Run it again later.")
    print("\n", summary)
    return pd.DataFrame(results)[["case_id", "doc_id", "step", "category", "verdict", "runs", "detail"]]


def regression_history(include_incomplete=False):
    rows = []
    for path in sorted(RUNS_DIR.glob("run_*.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        complete = run.get("complete", run["summary"].get("errors", 0) == 0)
        if complete or include_incomplete:
            rows.append(
                {
                    "run_id": run["run_id"],
                    "started_at": run["started_at"],
                    "label": run["label"],
                    "version": run["pipeline_version"],
                    "complete": complete,
                    **run["summary"],
                }
            )
    return pd.DataFrame(rows)


def plot_regression_trend():
    history = regression_history()
    if history.empty:
        print("No complete regression runs yet.")
        return
    names = [
        f"{label or run_id} ({version}, {cases} cases)"
        for label, run_id, version, cases in zip(history["label"], history["run_id"], history["version"], history["cases"])
    ]
    figure = go.Figure()
    for column, title in (("resolved", "resolved"), ("still_failing", "still failing"), ("flaky", "flaky")):
        figure.add_trace(go.Scatter(x=names, y=(history[column] / history["cases"]).round(2), mode="lines+markers", name=title))
    figure.update_layout(
        title="Share of known issues by regression run (complete runs only)",
        yaxis=dict(title="share of eval cases", range=[0, 1.05]),
        height=400,
    )
    figure.show()
