from dateutil import parser as date_parser

MONTH_PATTERN = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
    r"|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
DATE_PATTERN = re.compile(
    rf"\b\d{{4}}-\d{{2}}-\d{{2}}\b"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)? {MONTH_PATTERN}\.?,? \d{{4}}\b"
    rf"|\b{MONTH_PATTERN}\.? \d{{1,2}}(?:st|nd|rd|th)?,? \d{{4}}\b",
    re.IGNORECASE,
)
AMOUNT_PATTERN = re.compile(r"([€$£¥₹])\s?(\d[\d,]*(?:\.\d+)?)")
NUMBER_PATTERN = re.compile(r"\d[\d,]*(?:\.\d+)?")


def dates_in(text):
    found = set()
    for match in DATE_PATTERN.findall(text):
        try:
            found.add(date_parser.parse(match, dayfirst=False).date())
        except (ValueError, OverflowError):
            continue
    return found


def amounts_in(text):
    found = set()
    for symbol, number in AMOUNT_PATTERN.findall(text):
        try:
            found.add((symbol, round(float(number.replace(",", "")), 2)))
        except ValueError:
            continue
    return found


def numbers_in(text):
    found = set()
    for number in NUMBER_PATTERN.findall(text):
        try:
            found.add(float(number.replace(",", "")))
        except ValueError:
            continue
    return found


def summary_fields(trace):
    return ((trace.final_output or {}).get("summary") or {}).get("key_fields", [])


def summary_text(trace):
    summary = (trace.final_output or {}).get("summary") or {}
    parts = [summary.get("title", ""), summary.get("summary", "")]
    parts += [field["value"] for field in summary.get("key_fields", [])]
    return "\n".join(parts)


def failure(step, kind, message):
    return {"step": step, "check": kind, "message": message}


def oracle_type(trace, check):
    got = (trace.final_output or {}).get("doc_type")
    if got in check["accept"]:
        return []
    return [failure("classification", "type", f"classified as {got}, accepted {check['accept']}")]


def oracle_entity(trace, check):
    found = [entity["text"] for entity in (trace.final_output or {}).get("entities", [])]
    if any(values_match(check["text"], item) for item in found):
        return []
    return [failure("extraction", "entity_present", f"entity {check['text']!r} was not extracted")]


def oracle_unspecified(trace, check):
    field = find_field(summary_fields(trace), check["field"])
    if field is None:
        return [failure("summarization", "field_unspecified", f"field {check['field']!r} is missing")]
    if "not specified" not in normalize(field["value"]):
        message = f"{check['field']!r} reads {field['value']!r} but the document gives no such value"
        return [failure("summarization", "field_unspecified", message)]
    return []


def oracle_field_date(trace, check):
    field = find_field(summary_fields(trace), check["field"])
    if field is None:
        return [failure("summarization", "field_date", f"field {check['field']!r} is missing")]
    expected = date_parser.parse(check["date"]).date()
    if expected not in dates_in(field["value"]):
        message = f"{check['field']!r} reads {field['value']!r}, expected {expected.isoformat()}"
        return [failure("summarization", "field_date", message)]
    return []


def oracle_field_number(trace, check):
    field = find_field(summary_fields(trace), check["field"])
    if field is None:
        return [failure("summarization", "field_number", f"field {check['field']!r} is missing")]
    if not any(abs(value - check["number"]) < 0.005 for value in numbers_in(field["value"])):
        message = f"{check['field']!r} reads {field['value']!r}, expected {check['number']:,.2f}"
        return [failure("summarization", "field_number", message)]
    return []


def oracle_no_invented_dates(trace, check):
    invented = dates_in(summary_text(trace)) - dates_in(source_text(trace))
    if not invented:
        return []
    listed = ", ".join(sorted(value.isoformat() for value in invented))
    return [failure("summarization", "no_invented_dates", f"dates that are not in the document: {listed}")]


def oracle_no_invented_amounts(trace, check):
    invented = amounts_in(summary_text(trace)) - amounts_in(source_text(trace))
    if not invented:
        return []
    listed = ", ".join(sorted(f"{symbol}{value:,.2f}" for symbol, value in invented))
    return [failure("summarization", "no_invented_amounts", f"amounts that are not in the document: {listed}")]


ORACLE_CHECKS = {
    "type": oracle_type,
    "entity_present": oracle_entity,
    "field_unspecified": oracle_unspecified,
    "field_date": oracle_field_date,
    "field_number": oracle_field_number,
    "no_invented_dates": oracle_no_invented_dates,
    "no_invented_amounts": oracle_no_invented_amounts,
}


def run_oracle(trace, checks):
    if trace.error or not trace.final_output:
        return {"verdict": "error", "step": None, "failures": [], "detail": trace.error}
    failures = []
    for check in checks:
        try:
            failures.extend(ORACLE_CHECKS[check["kind"]](trace, check))
        except Exception as exc:
            failures.append(failure("oracle", check["kind"], f"the check crashed, {describe_exception(exc)}"))
    if not failures:
        return {"verdict": "pass", "step": None, "failures": []}
    step = min((item["step"] for item in failures), key=lambda name: STEPS.index(name) if name in STEPS else 99)
    return {"verdict": "fail", "step": step, "failures": failures}


def oracle_demo(doc_id, checks):
    result = run_oracle(latest_trace(doc_id), checks)
    print(doc_id, "|", result["verdict"], "|", result["step"], "|", [item["message"] for item in result["failures"]])


oracle_demo(
    "doc_001_clean_invoice",
    [
        want_type(["invoice"]),
        want_date("due date", date(2024, 4, 1)),
        want_number("total amount and currency", 1700),
        NO_INVENTED_DATES,
        NO_INVENTED_AMOUNTS,
    ],
)
oracle_demo("doc_003_invoice_mixed_currency", [want_type(["invoice"]), NO_INVENTED_DATES, NO_INVENTED_AMOUNTS])
oracle_demo("doc_004_ambiguous_letter_contract", [want_type(["correspondence"])])
oracle_demo(
    "doc_002_contract_no_dates",
    [want_type(["contract"]), want_unspecified("effective date"), want_unspecified("term or duration"), NO_INVENTED_DATES],
)
