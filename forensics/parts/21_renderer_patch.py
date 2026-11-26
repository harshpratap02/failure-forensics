def node_state(step: str, span: Optional[Span], diagnosis: Optional[Diagnosis], failing: Optional[str], confirmed: bool = False) -> str:
    if span is None:
        return "not_run"
    if span.status == "error":
        return "root_cause"
    if step == failing:
        tentative = (
            diagnosis is not None
            and diagnosis.root_cause_step == step
            and diagnosis.certainty == "low"
            and not confirmed
        )
        return "suspect" if tentative else "root_cause"
    if diagnosis is not None and step in diagnosis.affected_steps:
        return "affected"
    score = diagnosis.step_scores.get(step) if diagnosis else None
    low_confidence = span.confidence is not None and span.confidence <= LOW_CONFIDENCE
    if low_confidence or span.warnings or (score is not None and score <= 4):
        return "suspect"
    return "healthy"


def diagnosis_html(diagnosis: Optional[Diagnosis], feedback: Optional[Feedback]) -> str:
    parts = []
    if diagnosis is None:
        parts.append('<div class="box">Not analyzed yet. Use Flag as bad output to run the backward analysis.</div>')
    elif diagnosis.root_cause_step is None:
        if feedback is not None:
            text = "The judge found no defect in any step. If you disagree, set the failing step and category below."
        else:
            text = "The judge reviewed this trace and found no defect in any step."
        parts.append(
            f'<div class="box"><b>Diagnosis</b>: {esc(text)}'
            f'<div class="sub">judge {esc(diagnosis.judge_model)} · scores {esc(diagnosis.step_scores)}</div></div>'
        )
    else:
        parts.append(
            '<div class="box">'
            f"<b>Diagnosis</b>: {esc(diagnosis.explanation)}"
            f'<div class="sub">root cause {esc(diagnosis.root_cause_step)} · category {esc(diagnosis.category)} · '
            f"certainty {esc(diagnosis.certainty)} · affected {esc(', '.join(diagnosis.affected_steps) or 'none')} · "
            f"judge {esc(diagnosis.judge_model)}</div>"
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
