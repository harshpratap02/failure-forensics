import plotly.graph_objects as go
from plotly.subplots import make_subplots

CASES_DIR = EVAL_DIR / "cases"
RUNS_DIR = EVAL_DIR / "runs"
RUN_TRACES_DIR = EVAL_DIR / "run_traces"
for directory in (CASES_DIR, RUNS_DIR, RUN_TRACES_DIR):
    directory.mkdir(parents=True, exist_ok=True)

PIPELINE_VERSION = "v1"


def run_traced(doc_id: str, raw_text: str, metadata: Optional[Dict[str, Any]] = None, persist: bool = True) -> Trace:
    trace = Trace(
        trace_id=new_trace_id(),
        root_span_id=new_span_id(),
        doc_id=doc_id,
        started_at=now_iso(),
        metadata={"pipeline_version": PIPELINE_VERSION, **(metadata or {})},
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
        if persist:
            save_trace(trace)
    return trace


class EvalCase(BaseModel):
    case_id: str
    trace_id: str
    doc_id: str
    created_at: str = Field(default_factory=now_iso)
    input_text: str
    failing_step: str
    category: str
    bad_output: Optional[Dict[str, Any]] = None
    corrected_output: Optional[Dict[str, Any]] = None
    acceptable_types: List[str] = Field(default_factory=list)
    diagnosis_agreed: bool = False
    note: str = ""
    pipeline_version: str = "v1"


def case_id_for(trace_id: str) -> str:
    return f"case_{trace_id[:8]}"


def case_path(case_id: str) -> Path:
    return CASES_DIR / f"{case_id}.json"


def load_case(case_id: str) -> Optional[EvalCase]:
    path = case_path(case_id)
    if not path.exists():
        return None
    return EvalCase.model_validate_json(path.read_text(encoding="utf-8"))


def load_cases() -> List[EvalCase]:
    return [EvalCase.model_validate_json(p.read_text(encoding="utf-8")) for p in sorted(CASES_DIR.glob("*.json"))]


def visible_dict(span: Optional[Span]) -> Optional[Dict[str, Any]]:
    if span is None or span.output is None:
        return None
    return {key: value for key, value in span.output.items() if key not in HIDDEN_FIELDS}


def build_case(feedback: Feedback) -> Optional[EvalCase]:
    reviewed = feedback.status in ("confirmed", "overridden")
    if not reviewed or not feedback.failing_step or not feedback.category:
        return None

    trace = load_trace(feedback.trace_id)
    intake_span = get_span(trace, "intake")
    raw = (intake_span.input or {}).get("raw_text") if intake_span is not None else None
    text = raw if raw is not None else source_text(trace)

    accepted: List[str] = []
    if feedback.failing_step == "classification":
        corrected_type = (feedback.corrected_output or {}).get("doc_type")
        reference = trace.metadata.get("expected_type")
        accepted = [corrected_type] if corrected_type else ([reference] if reference else [])

    return EvalCase(
        case_id=case_id_for(feedback.trace_id),
        trace_id=feedback.trace_id,
        doc_id=feedback.doc_id,
        input_text=text,
        failing_step=feedback.failing_step,
        category=feedback.category,
        bad_output=visible_dict(get_span(trace, feedback.failing_step)),
        corrected_output=feedback.corrected_output,
        acceptable_types=accepted,
        diagnosis_agreed=feedback.status == "confirmed",
        note=feedback.note,
        pipeline_version=trace.metadata.get("pipeline_version", "v1"),
    )


def upsert_eval_case(trace_id: str) -> Optional[EvalCase]:
    feedback = load_feedback(trace_id)
    if feedback is None:
        return None
    case = build_case(feedback)
    if case is None:
        return None
    existing = load_case(case.case_id)
    if existing is not None:
        case.created_at = existing.created_at
        case.acceptable_types = sorted(set(case.acceptable_types) | set(existing.acceptable_types))
    case_path(case.case_id).write_text(case.model_dump_json(indent=2), encoding="utf-8")
    return case


def save_feedback(feedback: Feedback) -> None:
    feedback_path(feedback.trace_id).write_text(feedback.model_dump_json(indent=2), encoding="utf-8")
    if feedback.status in ("confirmed", "overridden"):
        try:
            upsert_eval_case(feedback.trace_id)
        except Exception as exc:
            print("Eval case not created:", describe_exception(exc))


def sync_eval_cases() -> int:
    created = 0
    for path in sorted(FEEDBACK_DIR.glob("*.json")):
        feedback = Feedback.model_validate_json(path.read_text(encoding="utf-8"))
        if feedback.status in ("confirmed", "overridden") and not case_path(case_id_for(feedback.trace_id)).exists():
            if upsert_eval_case(feedback.trace_id) is not None:
                created += 1
    return created


def add_acceptable_type(case_id: str, doc_type: str) -> None:
    case = load_case(case_id)
    if case is None:
        raise KeyError(case_id)
    if doc_type not in get_args(DocType):
        raise ValueError(f"doc_type must be one of {list(get_args(DocType))}")
    case.acceptable_types = sorted(set(case.acceptable_types) | {doc_type})
    case_path(case_id).write_text(case.model_dump_json(indent=2), encoding="utf-8")


def eval_table() -> pd.DataFrame:
    rows = [
        {
            "case_id": case.case_id,
            "doc_id": case.doc_id,
            "failing_step": case.failing_step,
            "category": case.category,
            "analyzer_agreed": case.diagnosis_agreed,
            "has_correction": case.corrected_output is not None,
            "accepted_types": case.acceptable_types,
            "created_at": case.created_at,
        }
        for case in load_cases()
    ]
    return pd.DataFrame(rows)


def export_eval_dataset() -> Path:
    path = EVAL_DIR / "dataset.jsonl"
    lines = [case.model_dump_json() for case in load_cases()]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return path


print("Eval cases created from existing reviews:", sync_eval_cases())
eval_table()
