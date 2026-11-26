TAXONOMY = {
    "extraction_hallucination": "An extraction step produced entities that do not exist in the source document.",
    "misclassification": "The document was assigned the wrong type.",
    "propagation_error": "The step received correct upstream output, but its own output misstates, contradicts or misuses the document or that input.",
    "prompt_failure": "The step ignored its instructions, followed instructions hidden in the document, or stated an inferred value as if the document gave it instead of 'not specified'.",
    "context_loss": "Required information from the document or from earlier steps is missing from the output.",
    "execution_error": "The step crashed or returned nothing usable.",
}

TAXONOMY_TEXT = "\n".join(f"- {name}: {meaning}" for name, meaning in TAXONOMY.items())

ALLOWED_CATEGORIES = {
    "extraction": ["extraction_hallucination", "context_loss", "prompt_failure"],
    "classification": ["misclassification", "prompt_failure", "propagation_error"],
    "summarization": ["propagation_error", "context_loss", "prompt_failure"],
}

ALLOWED_TEXT = "\n".join(f"- {step}: {', '.join(names)}" for step, names in ALLOWED_CATEGORIES.items())

STOPWORDS = {"and", "or", "the", "of", "a"}


def name_tokens(text: str) -> set:
    words = re.sub(r"[_\W]+", " ", text.lower()).split()
    return {word for word in words if word not in STOPWORDS}


def field_covers(focus_item: str, field_name: str) -> bool:
    focus, field = name_tokens(focus_item), name_tokens(field_name)
    if not focus or not field:
        return False
    smaller, larger = (focus, field) if len(focus) <= len(field) else (field, focus)
    return smaller <= larger


def missing_focus_items(doc_type: str, field_names: List[str]) -> List[str]:
    items = [item.strip() for item in SUMMARY_FOCUS[doc_type].split(",")]
    return [item for item in items if not any(field_covers(item, name) for name in field_names)]


def rule_findings(trace: Trace, source: str, reference: Dict[str, Any]) -> Dict[str, List[str]]:
    findings: Dict[str, List[str]] = {name: [] for name in LLM_STEPS}

    extraction = get_span(trace, "extraction")
    if extraction is not None and extraction.output:
        for entity in extraction.output.get("entities", []):
            if not is_grounded(entity["text"], source):
                findings["extraction"].append(f"Entity text not found in the source: {entity['text']!r}")

    classification = get_span(trace, "classification")
    expected = reference.get("expected_type")
    if classification is not None and classification.output and expected:
        predicted = classification.output.get("doc_type")
        if predicted != expected:
            findings["classification"].append(f"Predicted {predicted!r} but the reference label is {expected!r}")

    summarization = get_span(trace, "summarization")
    if summarization is not None and summarization.output and summarization.input:
        doc_type = summarization.input.get("doc_type")
        if doc_type in SUMMARY_FOCUS and doc_type != "other":
            names = [field["name"] for field in summarization.output.get("key_fields", [])]
            gaps = missing_focus_items(doc_type, names)
            if gaps:
                findings["summarization"].append(
                    f"key_fields do not cover the required items for a {doc_type}: {', '.join(gaps)}"
                )
    return findings


print(missing_focus_items("invoice", ["vendor", "customer", "invoice number", "line items"]))
print(missing_focus_items("contract", ["Parties", "Effective_Date", "Term", "Payment Terms", "Key Obligations", "Termination Conditions"]))
