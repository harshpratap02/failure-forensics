
import time as _time

QUOTA_MARKERS = ("RESOURCE_EXHAUSTED", "429", "quota")
RETRY_WAITS = (30, 90, 240)
PROGRESS_FILE = EVAL_DIR / "regression_progress.json"


def is_quota_error(trace):
    text = trace.error or " ".join(span.error or "" for span in trace.spans)
    return any(marker in text for marker in QUOTA_MARKERS)


def run_case_with_retries(case):
    for wait in (0,) + RETRY_WAITS:
        if wait:
            print(f"    service busy, waiting {wait}s before retrying")
            _time.sleep(wait)
        trace = run_traced(
            case.doc_id,
            case.input_text,
            metadata={"source": "eval_run", "case_id": case.case_id},
            persist=False,
        )
        if not is_infrastructure_error(trace):
            return trace, None
        if is_quota_error(trace):
            return None, "quota"
    return None, "busy"


def load_progress(key):
    if not PROGRESS_FILE.exists():
        return {}
    data = json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
    return data if data.get("key") == key else {}


def save_progress(key, done):
    PROGRESS_FILE.write_text(json.dumps({"key": key, "done": done}, ensure_ascii=False), encoding="utf-8")


def run_regression(label="", repeats=1, case_ids=None, version=None, resume=True):
    if version is not None:
        set_pipeline_version(version)
    cases = [case for case in load_cases() if case_ids is None or case.case_id in case_ids]
    if not cases:
        print("No eval cases yet.")
        return pd.DataFrame()

    key = f"{ACTIVE_VERSION}|{repeats}|{len(cases)}|{label}"
    progress = load_progress(key) if resume else {}
    done = progress.get("done", {})
    run_id = datetime.now(timezone.utc).strftime("run_%Y%m%d_%H%M%S")
    started = now_iso()
    print(f"Running {len(cases)} eval cases on pipeline {ACTIVE_VERSION}, {len(done)} already finished")
    stopped = None

    try:
        for case in cases:
            if case.case_id in done:
                continue
            outcomes, details, trace_ids = [], [], []
            for _ in range(repeats):
                trace, problem = run_case_with_retries(case)
                if problem:
                    stopped = "the daily quota is used up" if problem == "quota" else "the service stayed overloaded after 3 retries"
                    break
                (RUN_TRACES_DIR / f"{trace.trace_id}.json").write_text(trace.model_dump_json(indent=2), encoding="utf-8")
                outcome, detail = evaluate_case(case, trace)
                outcomes.append(outcome)
                details.append(detail)
                trace_ids.append(trace.trace_id)
            if stopped:
                break
            done[case.case_id] = {
                "case_id": case.case_id,
                "doc_id": case.doc_id,
                "step": case.failing_step,
                "category": case.category,
                "verdict": combine_outcomes(outcomes),
                "runs": outcomes,
                "detail": " | ".join(dict.fromkeys(details)),
                "trace_ids": trace_ids,
            }
            save_progress(key, done)
            print(f"{case.case_id}  {case.doc_id}: {done[case.case_id]['verdict']}")
    except KeyboardInterrupt:
        stopped = "interrupted by the user"

    results = [done[case.case_id] for case in cases if case.case_id in done]
    if stopped:
        print(f"\nStopped after {len(results)} of {len(cases)} cases: {stopped}.")
        print("Progress is saved. Run the same command again later and it continues from here.")
        return pd.DataFrame(results)[["case_id", "doc_id", "step", "verdict", "runs", "detail"]] if results else pd.DataFrame()

    summary = summarize_results(results)
    run = {
        "run_id": run_id,
        "label": label or ACTIVE_VERSION,
        "started_at": started,
        "pipeline_version": ACTIVE_VERSION,
        "pipeline_model": MODEL,
        "repeats": repeats,
        "complete": True,
        "stopped_reason": None,
        "cases_planned": len(cases),
        "summary": summary,
        "results": results,
    }
    (RUNS_DIR / f"{run_id}.json").write_text(json.dumps(run, indent=2, ensure_ascii=False), encoding="utf-8")
    PROGRESS_FILE.unlink(missing_ok=True)
    print("\n", summary)
    return pd.DataFrame(results)[["case_id", "doc_id", "step", "category", "verdict", "runs", "detail"]]
