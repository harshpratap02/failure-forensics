NODE_STYLES = {
    "healthy": ("#e6f4ea", "#1e8e3e", "Healthy"),
    "suspect": ("#fef7e0", "#f9ab00", "Suspect"),
    "affected": ("#fde8d7", "#e8710a", "Affected downstream"),
    "root_cause": ("#fce8e6", "#d93025", "Root cause"),
    "not_run": ("#f1f3f4", "#9aa0a6", "Did not run"),
}

EXPLORER_CSS = """
<style>
.ff{font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;background:#fff;color:#202124;border:1px solid #dadce0;border-radius:10px;padding:16px;max-width:1100px;line-height:1.45}
.ff input[type=radio]{display:none}
.ff h3{margin:0 0 4px 0;font-size:17px}
.ff .sub{color:#5f6368;font-size:13px;margin:4px 0}
.ff .badge{display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600;color:#fff;vertical-align:middle}
.ff .nodes{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:14px 0 8px 0}
.ff .node{display:block;cursor:pointer;min-width:150px;padding:10px 12px;border-radius:10px;border:2px solid;box-sizing:border-box;color:#202124}
.ff .node .num{font-size:11px;opacity:.7}
.ff .node .name{font-weight:600;font-size:15px}
.ff .node .meta{font-size:12px}
.ff .arrow{color:#80868b;font-size:20px}
.ff .legend{margin-bottom:10px}
.ff .legend span{display:inline-block;margin-right:14px;font-size:12px;color:#5f6368}
.ff .dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:4px}
.ff .panels .panel{display:none;border-top:1px solid #dadce0;padding-top:12px;margin-top:10px}
.ff .chip{display:inline-block;background:#f1f3f4;border-radius:6px;padding:2px 8px;margin:0 6px 6px 0;font-size:12px}
.ff .box{background:#f8f9fa;border:1px solid #dadce0;border-radius:8px;padding:10px 12px;margin:10px 0;font-size:14px}
.ff pre{background:#f8f9fa;color:#202124;border:1px solid #e8eaed;border-radius:6px;padding:8px;margin:6px 0;font-size:12px;white-space:pre-wrap;word-break:break-word;max-height:280px;overflow:auto}
.ff details.blk{margin:8px 0}
.ff summary{cursor:pointer;font-weight:600;font-size:14px}
.ff mark{background:#fff0a6;color:#202124}
.ff .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px}
.ff .dl{font-family:monospace;font-size:12px;padding:1px 6px;white-space:pre-wrap;word-break:break-word}
.ff .del{background:#fce8e6}
.ff .add{background:#e6f4ea}
.ff .same{color:#5f6368}
.ff .ev{font-size:13px;margin:3px 0}
.ff .tag{font-size:11px;padding:1px 6px;border-radius:4px;background:#e8eaed;margin-right:6px}
.ff .bad{color:#d93025;font-weight:600}
</style>
"""


def esc(value: Any) -> str:
    return html_lib.escape(str(value))


def pretty(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, indent=2, ensure_ascii=False)


def highlight(text: str, quotes: List[str]) -> str:
    safe = esc(text)
    for quote in sorted({q for q in quotes if len(q) >= 4}, key=len, reverse=True):
        target = esc(quote)
        if target in safe:
            safe = safe.replace(target, f"<mark>{target}</mark>", 1)
    return safe


def step_evidence(diagnosis: Optional[Diagnosis], step: str) -> List[Evidence]:
    return [item for item in diagnosis.evidence if item.step == step] if diagnosis else []


def evidence_html(items: List[Evidence]) -> str:
    rows = []
    for item in items:
        flag = ' <span class="bad">unverified</span>' if item.verified is False else ""
        rows.append(f'<div class="ev"><span class="tag">{esc(item.kind)}</span>{esc(clip(item.text, 240))}{flag}</div>')
    return "".join(rows)


def node_state(step: str, span: Optional[Span], diagnosis: Optional[Diagnosis], failing: Optional[str]) -> str:
    if span is None:
        return "not_run"
    if span.status == "error" or step == failing:
        return "root_cause"
    if diagnosis is not None and step in diagnosis.affected_steps:
        return "affected"
    score = diagnosis.step_scores.get(step) if diagnosis else None
    low_confidence = span.confidence is not None and span.confidence <= LOW_CONFIDENCE
    if low_confidence or span.warnings or (score is not None and score <= 4):
        return "suspect"
    return "healthy"


def node_meta(step: str, span: Optional[Span], diagnosis: Optional[Diagnosis]) -> str:
    if span is None:
        return "not run"
    parts = []
    if span.confidence is not None:
        parts.append(f"conf {span.confidence}")
    score = diagnosis.step_scores.get(step) if diagnosis else None
    if score is not None:
        parts.append(f"judge {score}/5")
    if span.status == "error":
        parts.append("error")
    return " · ".join(parts) or "ok"


def expected_for(step: str, trace: Trace, feedback: Optional[Feedback]) -> tuple:
    if feedback and feedback.corrected_output and feedback.failing_step == step:
        return feedback.corrected_output, "human correction"
    reference = trace.metadata.get("expected_type")
    if step == "classification" and reference:
        return {"doc_type": reference}, "reference label"
    return None, ""


def diff_html(produced: Dict[str, Any], expected: Dict[str, Any]) -> str:
    left = pretty({key: produced[key] for key in expected if key in produced}).splitlines()
    right = pretty(expected).splitlines()
    if left == right:
        return '<div class="sub">The produced output matches the expected output.</div>'
    rows = []
    for line in difflib.ndiff(left, right):
        marker, text = line[:2], esc(line[2:])
        if marker == "- ":
            rows.append(f'<div class="dl del">- {text}</div>')
        elif marker == "+ ":
            rows.append(f'<div class="dl add">+ {text}</div>')
        elif marker == "  ":
            rows.append(f'<div class="dl same">&nbsp;&nbsp;{text}</div>')
    return "".join(rows)


def compare_block(trace: Trace, step: str, span: Span, feedback: Optional[Feedback]) -> str:
    expected, origin = expected_for(step, trace, feedback)
    if expected is None:
        third = '<div class="sub">No expected output yet. Flag the trace and add a correction to see the divergence.</div>'
        divergence = ""
    else:
        third = f"<pre>{esc(pretty(expected))}</pre>"
        divergence = f'<div class="sub">Divergence, produced against {esc(origin)}</div>' + diff_html(span.output or {}, expected)
    return (
        '<div class="grid">'
        f"<div><b>Received</b><pre>{esc(pretty(span.input))}</pre></div>"
        f"<div><b>Produced</b><pre>{esc(pretty(span.output))}</pre></div>"
        f"<div><b>Expected</b>{third}</div>"
        "</div>" + divergence
    )


def prompt_html(calls: List[LLMCall]) -> str:
    parts = []
    for number, call in enumerate(calls, start=1):
        parts.append(
            f'<div class="sub">Call {number}</div><b>System</b><pre>{esc(call.system)}</pre><b>User</b><pre>{esc(call.user)}</pre>'
        )
    return "".join(parts)


def raw_html(calls: List[LLMCall]) -> str:
    parts = []
    for number, call in enumerate(calls, start=1):
        body = call.raw_response or (f"(no response) {call.error}" if call.error else "(empty)")
        parts.append(f'<div class="sub">Call {number}</div><pre>{esc(body)}</pre>')
    return "".join(parts)


def block(title: str, body: str, opened: bool = False) -> str:
    return f'<details class="blk"{" open" if opened else ""}><summary>{esc(title)}</summary>{body}</details>'


def span_panel(trace: Trace, step: str, span: Optional[Span], state: str,
               diagnosis: Optional[Diagnosis], feedback: Optional[Feedback]) -> str:
    if span is None:
        return '<div class="box">This step did not run because an earlier step failed.</div>'

    calls = span.llm_calls
    tokens = sum(c.prompt_tokens + c.completion_tokens for c in calls)
    model_time = sum(c.latency_s for c in calls)
    score = diagnosis.step_scores.get(step) if diagnosis else None

    chips = [f"status {span.status}"]
    if calls:
        chips += [f"model time {model_time:.1f}s", f"{tokens} tokens", f"{len(calls)} model call(s)"]
    if span.confidence is not None:
        chips.append(f"self confidence {span.confidence}/5")
    if score is not None:
        chips.append(f"judge score {score}/5")

    parts = [
        f'<div class="sub"><b>{esc(NODE_STYLES[state][2])}</b></div>',
        "".join(f'<span class="chip">{esc(chip)}</span>' for chip in chips),
    ]
    if span.confidence_reason:
        parts.append(f'<div class="sub">The model said: {esc(span.confidence_reason)}</div>')
    if span.error:
        parts.append(f'<div class="box bad">{esc(span.error)}</div>')
    for warning in span.warnings:
        parts.append(f'<div class="ev"><span class="tag">warning</span>{esc(warning)}</div>')

    evidence = step_evidence(diagnosis, step)
    if evidence:
        parts.append(f'<div class="box"><b>Evidence for this step</b>{evidence_html(evidence)}</div>')

    quotes = [item.text for item in evidence if item.kind == "output"]
    parts.append(block("Output produced", f"<pre>{highlight(pretty(span.output), quotes)}</pre>", opened=True))
    parts.append(block("Received, produced and expected", compare_block(trace, step, span, feedback), opened=expected_for(step, trace, feedback)[0] is not None))
    parts.append(block("Input received", f"<pre>{esc(pretty(span.input))}</pre>"))
    if calls:
        parts.append(block("Prompt sent", prompt_html(calls)))
        parts.append(block("Raw model response", raw_html(calls)))
    return "".join(parts)


def source_text(trace: Trace) -> str:
    intake_span = get_span(trace, "intake")
    if intake_span is not None and intake_span.output:
        return intake_span.output["text"]
    if intake_span is not None and intake_span.input:
        return intake_span.input.get("raw_text", "")
    return ""


def status_color(status: str) -> str:
    return {"success": "#1e8e3e", "degraded": "#e37400", "failure": "#d93025"}.get(status, "#5f6368")


def header_html(trace: Trace) -> str:
    meta = trace.metadata
    facts = [f"trace {trace.trace_id[:8]}", f"{trace.duration_s:.1f}s total", f"{trace.total_tokens()} tokens"]
    if meta.get("failure_mode"):
        facts.append(f"test case mode {meta['failure_mode']}")
    if meta.get("expected_type"):
        facts.append(f"expected type {meta['expected_type']}, predicted {predicted_type(trace) or 'n/a'}")
    if trace.final_score is not None:
        facts.append(f"final score {trace.final_score}")
    badge = f'<span class="badge" style="background:{status_color(trace.status)}">{esc(trace.status.upper())}</span>'
    return f"<h3>{esc(trace.doc_id)} {badge}</h3><div class='sub'>{esc(' · '.join(facts))}</div>"


def diagnosis_html(diagnosis: Optional[Diagnosis], feedback: Optional[Feedback]) -> str:
    parts = []
    if diagnosis is None:
        parts.append('<div class="box">No diagnosis yet. Use Flag as bad output to run the backward analysis.</div>')
    else:
        found = diagnosis.root_cause_step or "none found"
        parts.append(
            '<div class="box">'
            f"<b>Diagnosis</b>: {esc(diagnosis.explanation)}"
            f'<div class="sub">root cause {esc(found)} · category {esc(diagnosis.category or "none")} · certainty {esc(diagnosis.certainty)} · '
            f"affected {esc(', '.join(diagnosis.affected_steps) or 'none')} · judge {esc(diagnosis.judge_model)}</div>"
            f"{evidence_html(diagnosis.evidence)}"
            "</div>"
        )
    if feedback is not None and feedback.status != "flagged":
        note = f" Note: {esc(feedback.note)}" if feedback.note else ""
        parts.append(
            f'<div class="box"><b>Human review</b>: {esc(feedback.status)}, failing step {esc(feedback.failing_step)}, '
            f"category {esc(feedback.category)}.{note}</div>"
        )
    elif feedback is not None:
        parts.append('<div class="box"><b>Flagged</b>, waiting for a human review.</div>')
    return "".join(parts)


def legend_html() -> str:
    items = "".join(
        f'<span><span class="dot" style="background:{border}"></span>{esc(label)}</span>'
        for _, border, label in NODE_STYLES.values()
    )
    return f'<div class="legend">{items}</div>'


def render_trace(trace: Trace, diagnosis: Optional[Diagnosis] = None, feedback: Optional[Feedback] = None) -> str:
    uid = uuid.uuid4().hex[:6]
    failing = None
    if feedback is not None and feedback.failing_step:
        failing = feedback.failing_step
    elif diagnosis is not None and diagnosis.root_cause_step:
        failing = diagnosis.root_cause_step

    spans = {step: get_span(trace, step) for step in STEPS}
    confirmed = feedback is not None and feedback.status in ("confirmed", "overridden")
    states = {step: node_state(step, spans[step], diagnosis, failing, confirmed) for step in STEPS}
    default = STEPS.index(failing) if failing in STEPS else 0

    radios, nodes, panels, rules = [], [], [], []
    for index, step in enumerate(STEPS):
        rid = f"n{uid}x{index}"
        bg, border, _ = NODE_STYLES[states[step]]
        checked = " checked" if index == default else ""
        radios.append(f'<input type="radio" name="sel{uid}" id="{rid}"{checked}>')
        nodes.append(
            f'<label class="node" for="{rid}" style="background:{bg};border-color:{border}">'
            f'<div class="num">Step {index + 1}</div><div class="name">{esc(step)}</div>'
            f'<div class="meta">{esc(node_meta(step, spans[step], diagnosis))}</div></label>'
        )
        if index < len(STEPS) - 1:
            nodes.append('<div class="arrow">→</div>')
        panels.append(f'<div class="panel p{index}">{span_panel(trace, step, spans[step], states[step], diagnosis, feedback)}</div>')
        rules.append(f"#{rid}:checked ~ .panels .p{index}{{display:block}}")
        rules.append(f'#{rid}:checked ~ .nodes label[for="{rid}"]{{box-shadow:0 0 0 3px #1a73e8}}')

    source = block("Original document", f"<pre>{esc(source_text(trace))}</pre>")
    return (
        EXPLORER_CSS
        + f"<style>{''.join(rules)}</style>"
        + '<div class="ff">'
        + header_html(trace)
        + "".join(radios)
        + '<div class="nodes">' + "".join(nodes) + "</div>"
        + legend_html()
        + diagnosis_html(diagnosis, feedback)
        + source
        + '<div class="panels">' + "".join(panels) + "</div>"
        + "</div>"
    )
