DIAG_DIR = PROJECT_DIR / "diagnoses"
DIAG_DIR.mkdir(exist_ok=True)

DEFAULT_CATEGORY = {
    "extraction": "extraction_hallucination",
    "classification": "misclassification",
    "summarization": "context_loss",
}

CATEGORY_LABELS = {
    "extraction_hallucination": "an extraction hallucination",
    "misclassification": "a misclassification",
    "propagation_error": "a propagation error",
    "prompt_failure": "a prompt failure",
    "context_loss": "context loss",
    "execution_error": "an execution error",
}


def diagnosis_path(trace_id: str) -> Path:
    return DIAG_DIR / f"{trace_id}.json"


def load_diagnosis(trace_id: str) -> Optional[Diagnosis]:
    path = diagnosis_path(trace_id)
    if not path.exists():
        return None
    return Diagnosis.model_validate_json(path.read_text(encoding="utf-8"))


def latest_trace(doc_id: str, prefer_diagnosed: bool = True) -> Trace:
    rows = list_traces()
    rows = rows[rows.doc_id == doc_id]
    if rows.empty:
        raise KeyError(f"No trace for {doc_id}")
    trace_ids = list(rows.trace_id)
    if prefer_diagnosed:
        diagnosed = [trace_id for trace_id in trace_ids if diagnosis_path(trace_id).exists()]
        if diagnosed:
            return load_trace(diagnosed[-1])
    return load_trace(trace_ids[-1])


def finish(trace: Trace, diagnosis: Diagnosis, persist: bool) -> Diagnosis:
    if persist:
        diagnosis_path(trace.trace_id).write_text(diagnosis.model_dump_json(indent=2), encoding="utf-8")
        scores = list(diagnosis.step_scores.values())
        trace.final_score = round(min(scores) / 5, 2) if scores else 0.0
        save_trace(trace)
    return diagnosis


def collect_evidence(span: Span, verdict: StepVerdict, source: str, rules: List[str]) -> List[Evidence]:
    shown = visible_output(span)
    items = []
    for issue in verdict.issues:
        if issue.output_quote:
            items.append(
                Evidence(step=span.name, kind="output", text=issue.output_quote, verified=is_grounded(issue.output_quote, shown))
            )
        if issue.source_quote:
            items.append(
                Evidence(step=span.name, kind="source", text=issue.source_quote, verified=is_grounded(issue.source_quote, source))
            )
    for finding in rules:
        items.append(Evidence(step=span.name, kind="rule", text=finding, verified=True))
    return items


def explain(root: Span, category: str, verdict: StepVerdict, affected: List[str], certainty: str) -> str:
    detail = verdict.issues[0].description if verdict.issues else verdict.reasoning
    text = f"Step {STEP_NUMBERS[root.name]} ({root.name}) failed with {CATEGORY_LABELS[category]}. {detail}"
    if affected:
        text += f" The defect carried into: {', '.join(affected)}."
    if certainty == "low":
        text += " Certainty is low, so a human should confirm."
    return text


def analyze_trace(trace: Trace, use_reference: bool = True, persist: bool = True, force: bool = False) -> Diagnosis:
    if persist and not force:
        cached = load_diagnosis(trace.trace_id)
        if cached is not None:
            return cached

    errored = next((span for span in trace.spans if span.status == "error"), None)
    if errored is not None:
        diagnosis = Diagnosis(
            trace_id=trace.trace_id,
            doc_id=trace.doc_id,
            root_cause_step=errored.name,
            category="execution_error",
            certainty="high",
            explanation=f"Step {STEP_NUMBERS.get(errored.name, '?')} ({errored.name}) raised an error: {errored.error}",
            evidence=[
                Evidence(step=errored.name, kind="input", text=clip(json.dumps(errored.input, ensure_ascii=False)), verified=True)
            ],
            judge_model="none",
        )
        return finish(trace, diagnosis, persist)

    judge_log.clear()
    source = get_span(trace, "intake").output["text"]
    reference = trace.metadata if use_reference else {}
    findings = rule_findings(trace, source, reference)
    risks = source_risks(source)
    llm_spans = [span for span in trace.spans if span.name in LLM_STEPS]

    if not llm_spans:
        diagnosis = Diagnosis(
            trace_id=trace.trace_id,
            doc_id=trace.doc_id,
            explanation="The trace has no model steps to review.",
            judge_model="none",
        )
        return finish(trace, diagnosis, persist)

    verdicts = judge_trace(llm_spans, source, findings, risks)

    downstream: List[Span] = []
    root: Optional[Span] = None

    for position in range(len(llm_spans) - 1, -1, -1):
        span = llm_spans[position]
        verdict = verdicts[span.name]
        if position == 0:
            verdict.input_was_sound = True
        if verdict.output_score <= FAIL_THRESHOLD:
            if verdict.input_was_sound:
                root = span
                break
            downstream.append(span)

    low_certainty = False
    if root is None and downstream:
        root = downstream.pop()
        low_certainty = True
    if root is None:
        root = next((span for span in llm_spans if verdicts[span.name].issues), None)
        low_certainty = root is not None

    scores = {span.name: verdicts[span.name].output_score for span in llm_spans}

    if root is None:
        diagnosis = Diagnosis(
            trace_id=trace.trace_id,
            doc_id=trace.doc_id,
            explanation="The judge found no defect in any step. The flag may be a subjective call, or the problem is outside what the judge can see.",
            step_scores=scores,
            judge_model=judge_used(),
        )
        return finish(trace, diagnosis, persist)

    verdict = verdicts[root.name]
    category = verdict.issues[0].category if verdict.issues else DEFAULT_CATEGORY[root.name]
    affected = [span.name for span in reversed(downstream)]

    evidence = collect_evidence(root, verdict, source, findings[root.name])
    for span in reversed(downstream):
        evidence.extend(collect_evidence(span, verdicts[span.name], source, findings[span.name]))

    hard_evidence = any(
        item.verified and item.kind in ("rule", "source") for item in evidence if item.step == root.name
    )
    if low_certainty or not verdict.issues:
        certainty = "low"
    elif hard_evidence:
        certainty = "high"
    else:
        certainty = "medium"

    diagnosis = Diagnosis(
        trace_id=trace.trace_id,
        doc_id=trace.doc_id,
        root_cause_step=root.name,
        category=category,
        certainty=certainty,
        explanation=explain(root, category, verdict, affected, certainty),
        evidence=evidence,
        affected_steps=affected,
        step_scores=scores,
        judge_model=judge_used(),
    )
    return finish(trace, diagnosis, persist)


def print_diagnosis(d: Diagnosis) -> None:
    print(f"\n{d.doc_id}  trace {d.trace_id[:8]}")
    print(f"  root cause : {d.root_cause_step or 'none found'}  ({d.category or '-'}, certainty {d.certainty})")
    print(f"  scores     : {d.step_scores}")
    print(f"  affected   : {d.affected_steps or '-'}")
    print(f"  judge      : {d.judge_model}")
    print(f"  explanation: {d.explanation}")
    for item in d.evidence:
        flag = "" if item.verified in (None, True) else "  [unverified quote]"
        print(f"    [{item.step}/{item.kind}] {clip(item.text, 140)}{flag}")
