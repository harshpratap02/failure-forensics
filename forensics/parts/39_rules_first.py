
PROMPT_EDITS = [
    (
        "Stating an inferred or calculated value as if the document gave it is a prompt_failure.",
        "Stating an inferred or calculated date, amount, name or identifier as if the document gave it is a prompt_failure. A summary or conclusion sentence that follows reasonably from the document text is not a defect.",
    ),
    (
        "- The automatic checks are hints, not verdicts. Confirm or reject each one yourself.",
        "- Correcting obvious OCR damage while copying an entity is not a hallucination, as long as the entity matches text in the document.\n- The automatic checks are hints, not verdicts. Confirm or reject each one yourself.",
    ),
]

for old, new in PROMPT_EDITS:
    if old in JUDGE_SYSTEM:
        JUDGE_SYSTEM = JUDGE_SYSTEM.replace(old, new)


def span_summary_text(span):
    output = span.output or {}
    parts = [output.get("title", ""), output.get("summary", "")]
    parts += [field["value"] for field in output.get("key_fields", [])]
    return "\n".join(parts)


def offending_fields(span, invented, extract):
    output = span.output or {}
    quotes = []
    for field in output.get("key_fields", []):
        if extract(field["value"]) & invented:
            quotes.append(f"{field['name']}: {field['value']}")
    if not quotes and extract(output.get("summary", "")) & invented:
        quotes.append(output["summary"])
    return quotes


def hard_findings(trace):
    span = get_span(trace, "summarization")
    if span is None or not span.output:
        return []
    source = source_text(trace)
    text = span_summary_text(span)
    findings = []

    invented_dates = dates_in(text) - dates_in(source)
    if invented_dates:
        listed = ", ".join(sorted(value.isoformat() for value in invented_dates))
        findings.append(
            {
                "kind": "invented_dates",
                "message": f"Dates that are not in the document: {listed}",
                "quotes": offending_fields(span, invented_dates, dates_in),
            }
        )

    invented_amounts = amounts_in(text) - amounts_in(source)
    if invented_amounts:
        listed = ", ".join(sorted(f"{symbol}{value:,.2f}" for symbol, value in invented_amounts))
        findings.append(
            {
                "kind": "invented_amounts",
                "message": f"Amounts that are not in the document: {listed}",
                "quotes": offending_fields(span, invented_amounts, amounts_in),
            }
        )
    return findings


def rules_diagnosis(trace, findings):
    detail = " ".join(item["message"] + "." for item in findings)
    evidence = []
    for item in findings:
        evidence.append(Evidence(step="summarization", kind="rule", text=item["message"], verified=True))
        for quote in item["quotes"]:
            evidence.append(Evidence(step="summarization", kind="output", text=quote, verified=True))
    return Diagnosis(
        trace_id=trace.trace_id,
        doc_id=trace.doc_id,
        root_cause_step="summarization",
        category="prompt_failure",
        certainty="high",
        explanation=f"Step 4 (summarization) failed with a prompt failure. {detail} A deterministic check found this, so no judge was needed.",
        evidence=evidence,
        affected_steps=[],
        step_scores={},
        judge_model="rules",
    )


if hasattr(analyze_trace, "_judge_only"):
    _judge_only = analyze_trace._judge_only
else:
    _judge_only = analyze_trace


def analyze_trace(trace, use_reference=True, persist=True, force=False):
    if persist and not force:
        cached = load_diagnosis(trace.trace_id)
        if cached is not None:
            return cached
    healthy = get_span(trace, "intake") is not None and not any(span.status == "error" for span in trace.spans)
    if healthy:
        findings = hard_findings(trace)
        if findings:
            return finish(trace, rules_diagnosis(trace, findings), persist)
    return _judge_only(trace, use_reference=use_reference, persist=persist, force=force)


analyze_trace._judge_only = _judge_only


def rule_audit(batch_ids=("demo50", "variants")):
    rows = []
    for batch_id in batch_ids:
        for version in PROMPT_SETS:
            for trace in batch_traces(batch_id, version):
                if trace.error or not trace.final_output:
                    continue
                oracle = trace.metadata.get("oracle", {})
                found = hard_findings(trace)
                rows.append(
                    {
                        "batch": batch_id,
                        "version": version,
                        "doc_id": trace.doc_id,
                        "oracle": oracle.get("verdict"),
                        "oracle_step": oracle.get("step"),
                        "rule_hit": bool(found),
                        "kinds": ",".join(item["kind"] for item in found),
                    }
                )
    frame = pd.DataFrame(rows)
    print(frame.groupby(["batch", "version", "oracle", "rule_hit"]).size().to_string())
    odd = frame[((frame.oracle == "pass") & frame.rule_hit) | ((frame.oracle_step == "summarization") & ~frame.rule_hit)]
    return odd


def reanalyze(trace_ids):
    rows = []
    for trace_id in trace_ids:
        trace = load_trace(trace_id)
        before = load_diagnosis(trace_id)
        try:
            after = analyze_safely(trace, use_reference=False, persist=False, force=True)
        except JudgeQuotaExhausted as exc:
            print("Stopping,", exc)
            break
        if after is None:
            continue
        rows.append(
            {
                "doc_id": trace.doc_id,
                "before": before.root_cause_step if before else None,
                "after": after.root_cause_step,
                "certainty": after.certainty,
                "scores": after.step_scores,
                "judge": after.judge_model,
            }
        )
    return pd.DataFrame(rows)


def clean_sample(version="v2", per_family=2, seed=5, families=("clean_report", "clean_contract", "ocr_noise", "similar_names")):
    table = run_table(version)
    shuffler = random.Random(seed)
    chosen = []
    for family in families:
        ids = list(table[(table.family == family) & (table.oracle == "pass")].trace_id)
        shuffler.shuffle(ids)
        chosen += ids[:per_family]
    return chosen


def false_alarm_rate(frame):
    if frame.empty:
        print("No results.")
        return
    flagged = frame[frame.analyzer_step.notna()]
    print(f"clean traces flagged by the analyzer: {len(flagged)} of {len(frame)}")
    if len(flagged):
        print(flagged[["doc_id", "analyzer_step", "category", "certainty"]].to_string(index=False))


print("judge prompt edits applied:", all(new in JUDGE_SYSTEM for _, new in PROMPT_EDITS))
print("rules first analyzer active:", hasattr(analyze_trace, "_judge_only"))
