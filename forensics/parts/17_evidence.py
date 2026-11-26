def squash(text: str) -> str:
    return re.sub(r"[^\w€$£¥₹%]+", "", text.lower())


def quote_found(quote: str, text: str) -> bool:
    needle = squash(quote)
    return bool(needle) and needle in squash(text)


def collect_evidence(span: Span, verdict: StepVerdict, source: str, rules: List[str]) -> List[Evidence]:
    shown = visible_output(span)
    items = []
    for issue in verdict.issues:
        if issue.output_quote:
            items.append(
                Evidence(step=span.name, kind="output", text=issue.output_quote, verified=quote_found(issue.output_quote, shown))
            )
        if issue.source_quote:
            items.append(
                Evidence(step=span.name, kind="source", text=issue.source_quote, verified=quote_found(issue.source_quote, source))
            )
    for finding in rules:
        items.append(Evidence(step=span.name, kind="rule", text=finding, verified=True))
    return items


print(quote_found('"doc_type": "report"', json.dumps({"doc_type": "report"}, indent=2)))
print(quote_found("€2,400", "Freight: $2,400"))
