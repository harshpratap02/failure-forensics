def analyze_safely(trace: Trace, **kwargs) -> Optional[Diagnosis]:
    try:
        return analyze_trace(trace, **kwargs)
    except JudgeQuotaExhausted:
        raise
    except Exception as exc:
        print(f"\n{trace.doc_id}: analysis failed, {describe_exception(exc)}")
        return None


def analyze_batch(traces: List[Trace], limit: Optional[int] = None) -> int:
    finished = 0
    for trace in traces:
        if load_diagnosis(trace.trace_id) is not None:
            continue
        if limit is not None and finished >= limit:
            break
        try:
            diagnosis = analyze_safely(trace)
        except JudgeQuotaExhausted as exc:
            print(f"\nStopping, {exc}")
            break
        if diagnosis is not None:
            print_diagnosis(diagnosis)
            finished += 1
    return finished


def show_diagnoses(doc_ids: List[str]) -> None:
    for doc_id in doc_ids:
        diagnosis = load_diagnosis(latest_trace(doc_id).trace_id)
        if diagnosis is None:
            print(f"\n{doc_id}: not diagnosed yet")
        else:
            print_diagnosis(diagnosis)


def trace_inventory() -> pd.DataFrame:
    index = list_traces()
    index["diagnosed"] = index.trace_id.map(lambda trace_id: diagnosis_path(trace_id).exists())
    summary = index.groupby("doc_id").agg(
        traces=("trace_id", "count"),
        diagnosed=("diagnosed", "sum"),
        last_seen=("timestamp", "max"),
    )
    return summary.reset_index()


def tidy_traces(dry_run: bool = True) -> int:
    index = list_traces()
    trace_archive = TRACES_DIR / "_archive"
    diagnosis_archive = DIAG_DIR / "_archive"
    archived = 0
    for doc_id, group in index.groupby("doc_id"):
        trace_ids = list(group.trace_id)
        diagnosed = [trace_id for trace_id in trace_ids if diagnosis_path(trace_id).exists()]
        keep = (diagnosed or trace_ids)[-1]
        for trace_id in trace_ids:
            if trace_id == keep:
                continue
            archived += 1
            print(f"{'would archive' if dry_run else 'archiving'} {doc_id} {trace_id[:8]}")
            if dry_run:
                continue
            trace_archive.mkdir(exist_ok=True)
            trace_path(trace_id).rename(trace_archive / trace_path(trace_id).name)
            if diagnosis_path(trace_id).exists():
                diagnosis_archive.mkdir(exist_ok=True)
                diagnosis_path(trace_id).rename(diagnosis_archive / diagnosis_path(trace_id).name)
    if not dry_run:
        rebuild_index()
    return archived


print(trace_inventory().to_string(index=False))
print()
print("duplicates that would be archived:", tidy_traces(dry_run=True))
show_diagnoses(["doc_empty", "doc_003_invoice_mixed_currency", "doc_004_ambiguous_letter_contract"])
