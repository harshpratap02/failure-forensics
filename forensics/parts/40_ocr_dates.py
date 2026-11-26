
OCR_LOOKALIKES = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "S": "5", "s": "5"})
DAMAGED_DATE_PATTERN = re.compile(r"\b[\dOolIsS]{1,2}[ ]+[A-Za-z0Oo1lI5sS]{3,10}[ ]+[\dOolIsS]{4}\b")
DAMAGED_ISO_PATTERN = re.compile(r"\b[\dOolIsS]{4}-[\dOolIsS]{2}-[\dOolIsS]{2}\b")
MONTH_LOOKALIKES = str.maketrans({"0": "o", "1": "l", "5": "s"})


def repair_damaged_dates(text):
    def fix_iso(match):
        return match.group(0).translate(OCR_LOOKALIKES)

    def fix_long(match):
        day, month, year = match.group(0).split()
        return f"{day.translate(OCR_LOOKALIKES)} {month.translate(MONTH_LOOKALIKES)} {year.translate(OCR_LOOKALIKES)}"

    text = DAMAGED_ISO_PATTERN.sub(fix_iso, text)
    return DAMAGED_DATE_PATTERN.sub(fix_long, text)


def source_dates(text):
    return dates_in(text) | dates_in(repair_damaged_dates(text))


def hard_findings(trace):
    span = get_span(trace, "summarization")
    if span is None or not span.output:
        return []
    source = source_text(trace)
    text = span_summary_text(span)
    findings = []

    invented_dates = dates_in(text) - source_dates(source)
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


def oracle_no_invented_dates(trace, check):
    invented = dates_in(summary_text(trace)) - source_dates(source_text(trace))
    if not invented:
        return []
    listed = ", ".join(sorted(value.isoformat() for value in invented))
    return [failure("summarization", "no_invented_dates", f"dates that are not in the document: {listed}")]


ORACLE_CHECKS["no_invented_dates"] = oracle_no_invented_dates


def extend_ocr_checks():
    extras = [NO_INVENTED_DATES, NO_INVENTED_AMOUNTS]
    changed = 0
    for doc in DOCS_50:
        if doc["family"] == "ocr_noise" and not any(check["kind"] == "no_invented_dates" for check in doc["checks"]):
            doc["checks"] = doc["checks"] + extras
            changed += 1
    DOCS_FILE.write_text(json.dumps(DOCS_50, indent=2, ensure_ascii=False), encoding="utf-8")
    return changed


def rescore_batch(batch_id="demo50", docs=None):
    docs = docs or DOCS_50
    by_id = {doc["doc_id"]: doc["checks"] for doc in docs}
    changed = []
    for path in sorted(TRACES_DIR.glob("*.json")):
        trace = Trace.model_validate_json(path.read_text(encoding="utf-8"))
        if trace.metadata.get("batch_id") != batch_id or trace.doc_id not in by_id or not trace.final_output:
            continue
        before = trace.metadata.get("oracle", {}).get("verdict")
        trace.metadata["checks"] = by_id[trace.doc_id]
        trace.metadata["oracle"] = run_oracle(trace, by_id[trace.doc_id])
        after = trace.metadata["oracle"]["verdict"]
        if before != after:
            changed.append((trace.doc_id, trace.metadata.get("pipeline_version"), before, after))
        path.write_text(trace.model_dump_json(indent=2), encoding="utf-8")
    return changed


for case in ("2024-10-07", "26 April 2024", "7 0ct0ber 2024", "2O24-O7-l5"):
    print(repr(case), "->", sorted(source_dates(case)))
