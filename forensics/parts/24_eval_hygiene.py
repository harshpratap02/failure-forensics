def case_issues(case: EvalCase) -> List[str]:
    issues = []
    bad = case.bad_output or {}
    fixed = case.corrected_output or {}

    if fixed and all(bad.get(key) == value for key, value in fixed.items()):
        issues.append("the correction is identical to the pipeline output, so it corrects nothing")

    if case.failing_step == "classification":
        produced = bad.get("doc_type")
        if not case.acceptable_types:
            issues.append("no accepted document type is recorded")
        elif case.category == "misclassification" and produced in case.acceptable_types:
            issues.append(f"the accepted types include {produced!r}, which the pipeline already produced, so this case cannot fail")

    if case.failing_step == "summarization" and fixed.get("key_fields"):
        known = [field["name"] for field in bad.get("key_fields", [])]
        for field in fixed["key_fields"]:
            if not any(field_covers(field["name"], name) for name in known):
                issues.append(f"corrected field name {field['name']!r} is not a field in the original output")
    return issues


def audit_cases() -> pd.DataFrame:
    rows = []
    for case in load_cases():
        issues = case_issues(case)
        rows.append(
            {
                "case_id": case.case_id,
                "doc_id": case.doc_id,
                "step": case.failing_step,
                "category": case.category,
                "analyzer_agreed": case.diagnosis_agreed,
                "ok": not issues,
                "issues": " | ".join(issues),
            }
        )
    return pd.DataFrame(rows)


def repair_case(case_id: str, corrected_output: Optional[Dict[str, Any]] = None, acceptable_types: Optional[List[str]] = None) -> None:
    case = load_case(case_id)
    if case is None:
        raise KeyError(case_id)
    feedback = load_feedback(case.trace_id)

    if corrected_output is not None:
        case.corrected_output = corrected_output
        if feedback is not None:
            feedback.corrected_output = corrected_output
    if acceptable_types is not None:
        invalid = [item for item in acceptable_types if item not in get_args(DocType)]
        if invalid:
            raise ValueError(f"unknown document types {invalid}, choose from {list(get_args(DocType))}")
        case.acceptable_types = acceptable_types

    case_path(case_id).write_text(case.model_dump_json(indent=2), encoding="utf-8")
    if feedback is not None:
        feedback_path(case.trace_id).write_text(feedback.model_dump_json(indent=2), encoding="utf-8")
    print(f"{case_id} updated. Remaining issues:", case_issues(case) or "none")


def retract_review(case_id: str) -> None:
    case = load_case(case_id)
    if case is None:
        raise KeyError(case_id)
    for folder, path in ((CASES_DIR, case_path(case_id)), (FEEDBACK_DIR, feedback_path(case.trace_id))):
        if path.exists():
            archive = folder / "_archive"
            archive.mkdir(exist_ok=True)
            path.rename(archive / path.name)
    print(f"{case_id} retracted. Files moved to _archive.")


def backfill_case_dates() -> int:
    changed = 0
    for case in load_cases():
        feedback = load_feedback(case.trace_id)
        stamp = (feedback.reviewed_at or feedback.flagged_at) if feedback else None
        if stamp and stamp != case.created_at:
            case.created_at = stamp
            case_path(case.case_id).write_text(case.model_dump_json(indent=2), encoding="utf-8")
            changed += 1
    return changed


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
    else:
        case.created_at = feedback.reviewed_at or case.created_at
    case_path(case.case_id).write_text(case.model_dump_json(indent=2), encoding="utf-8")
    return case


pd.set_option("display.max_colwidth", None)
audit_cases()
