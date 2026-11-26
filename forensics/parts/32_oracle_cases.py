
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
    source: str = "human"
    checks: List[Dict[str, Any]] = Field(default_factory=list)


CHECK_CATEGORY = {
    "type": "misclassification",
    "entity_present": "context_loss",
    "field_unspecified": "prompt_failure",
    "field_date": "context_loss",
    "field_number": "context_loss",
    "no_invented_dates": "prompt_failure",
    "no_invented_amounts": "prompt_failure",
}


def seed_oracle_cases(version="v1", batch_id=BATCH_ID):
    created = 0
    for trace in batch_traces(batch_id, version):
        oracle = trace.metadata.get("oracle", {})
        if oracle.get("verdict") != "fail":
            continue
        case_id = f"oracle_{trace.trace_id[:8]}"
        if case_path(case_id).exists():
            continue
        step = oracle["step"]
        first = next(item for item in oracle["failures"] if item["step"] == step)
        checks = trace.metadata["checks"]
        accepted = []
        if step == "classification":
            accepted = next(check["accept"] for check in checks if check["kind"] == "type")
        case = EvalCase(
            case_id=case_id,
            trace_id=trace.trace_id,
            doc_id=trace.doc_id,
            input_text=get_span(trace, "intake").input["raw_text"],
            failing_step=step,
            category=CHECK_CATEGORY.get(first["check"], "prompt_failure"),
            bad_output=visible_dict(get_span(trace, step)),
            acceptable_types=accepted,
            note=first["message"],
            pipeline_version=version,
            source="oracle",
            checks=checks,
        )
        case_path(case_id).write_text(case.model_dump_json(indent=2), encoding="utf-8")
        created += 1
    return created


_base_evaluate_case = globals().get("_base_evaluate_case") or evaluate_case


def evaluate_case(case, trace):
    if not case.checks:
        return _base_evaluate_case(case, trace)
    if trace.error or any(span.status == "error" for span in trace.spans):
        return "error", trace.error or "a pipeline step raised an error"
    result = run_oracle(trace, case.checks)
    if result["verdict"] == "pass":
        return "pass", "all oracle checks pass"
    return "fail", "; ".join(item["message"] for item in result["failures"])


_base_run_regression = globals().get("_base_run_regression") or run_regression


def run_regression(label="", repeats=1, case_ids=None, version=None):
    if version is not None:
        set_pipeline_version(version)
    print("Running the eval dataset on pipeline", ACTIVE_VERSION)
    return _base_run_regression(label=label or ACTIVE_VERSION, repeats=repeats, case_ids=case_ids)
