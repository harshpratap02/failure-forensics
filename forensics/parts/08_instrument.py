intake = traced("intake")(intake)
extract = traced("extraction", validator=check_extraction)(extract)
classify = traced("classification", validator=check_classification)(classify)
summarize = traced("summarization", validator=check_summary)(summarize)


def compute_status(trace: Trace) -> str:
    if trace.error or any(span.status == "error" for span in trace.spans):
        return "failure"
    for span in trace.spans:
        low_confidence = span.confidence is not None and span.confidence <= LOW_CONFIDENCE
        if low_confidence or span.warnings:
            return "degraded"
    return "success"


def run_traced(doc_id: str, raw_text: str, metadata: Optional[Dict[str, Any]] = None) -> Trace:
    trace = Trace(
        trace_id=new_trace_id(),
        root_span_id=new_span_id(),
        doc_id=doc_id,
        started_at=now_iso(),
        metadata=metadata or {},
    )
    token = _current_trace.set(trace)
    started = time.perf_counter()
    try:
        result = run_pipeline(doc_id, raw_text)
        trace.final_output = result.model_dump(mode="json")
    except Exception as exc:
        trace.error = describe_exception(exc)
    finally:
        _current_trace.reset(token)
        trace.ended_at = now_iso()
        trace.duration_s = round(time.perf_counter() - started, 3)
        trace.status = compute_status(trace)
        save_trace(trace)
    return trace


def doc_metadata(doc: Dict[str, Any]) -> Dict[str, Any]:
    return {"expected_type": doc["expected_type"], "failure_mode": doc["failure_mode"]}


def get_span(trace: Trace, name: str) -> Optional[Span]:
    return next((span for span in trace.spans if span.name == name), None)


def print_trace(trace: Trace) -> None:
    print(
        f"\ntrace {trace.trace_id[:8]}  {trace.doc_id}  {trace.status.upper()}  "
        f"{trace.duration_s:.1f}s  {trace.total_tokens()} tokens"
    )
    for span in trace.spans:
        conf = f"conf={span.confidence}" if span.confidence is not None else "conf=n/a"
        print(f"  {span.name:<15} {span.status:<6} {span.latency_s:>6.1f}s  {conf}")
        for warning in span.warnings:
            print(f"      warning: {warning}")
        if span.error:
            print(f"      error: {span.error}")
    if trace.error:
        print("  trace error:", trace.error)
