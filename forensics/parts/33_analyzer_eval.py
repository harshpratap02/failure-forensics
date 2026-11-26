
def pick_sample(version="v1", fail_counts=None, seed=3):
    fail_counts = fail_counts or {"net_terms": 3, "letter_binding": 3, "mixed_currency": 2}
    table = run_table(version)
    shuffler = random.Random(seed)
    chosen = []
    for family, count in fail_counts.items():
        ids = list(table[(table.family == family) & (table.oracle == "fail")].trace_id)
        shuffler.shuffle(ids)
        chosen += ids[:count]
    for family in ("clean_invoice", "injection", "ocr_noise", "similar_names"):
        ids = list(table[(table.family == family) & (table.oracle == "pass")].trace_id)
        shuffler.shuffle(ids)
        chosen += ids[:1]
    return chosen


def analyzer_vs_oracle(trace_ids):
    rows = []
    for trace_id in trace_ids:
        trace = load_trace(trace_id)
        oracle = trace.metadata.get("oracle", {})
        try:
            diagnosis = analyze_safely(trace, use_reference=False)
        except JudgeQuotaExhausted as exc:
            print("Stopping,", exc)
            break
        if diagnosis is None:
            continue
        rows.append(
            {
                "doc_id": trace.doc_id,
                "family": trace.metadata.get("family"),
                "oracle": oracle.get("verdict"),
                "oracle_step": oracle.get("step"),
                "analyzer_step": diagnosis.root_cause_step,
                "category": diagnosis.category,
                "certainty": diagnosis.certainty,
                "scores": diagnosis.step_scores,
                "judge": diagnosis.judge_model,
            }
        )
        print(f"{len(rows)}/{len(trace_ids)}  {trace.doc_id}: oracle {oracle.get('step')}, analyzer {diagnosis.root_cause_step}")
    return pd.DataFrame(rows)


def score_analyzer(frame):
    if frame.empty:
        print("No results.")
        return
    failing = frame[frame.oracle == "fail"]
    passing = frame[frame.oracle == "pass"]
    right = int((failing.analyzer_step == failing.oracle_step).sum())
    missed = int(failing.analyzer_step.isna().sum())
    print(f"real failures located at the right step: {right} of {len(failing)}")
    print(f"real failures blamed on a different step: {len(failing) - right - missed}")
    print(f"real failures the analyzer missed: {missed}")
    print(f"clean traces flagged by the analyzer: {int(passing.analyzer_step.notna().sum())} of {len(passing)}")
    hits = failing.assign(hit=failing.analyzer_step == failing.oracle_step)
    print(hits.groupby("family").hit.agg(["sum", "count"]).rename(columns={"sum": "found", "count": "failures"}))
