def intake(inp: IntakeInput) -> IntakeOutput:
    text = re.sub(r"[ \t]+", " ", inp.raw_text).strip()
    if not text:
        raise ValueError("Empty document")
    return IntakeOutput(
        doc_id=inp.doc_id,
        text=text,
        word_count=len(text.split()),
        char_count=len(text),
    )


EXTRACT_SYSTEM = """You extract structured entities from business documents.
Extract people, organizations, dates, monetary amounts (keep currency symbols and codes), and key terms.
For each entity, give a short verbatim snippet from the document as context.
Finally, rate your confidence from 1 to 5 that the extraction is complete and correct, and explain briefly."""


def extract(inp: ExtractionInput) -> ExtractionOutput:
    result = call_llm(EXTRACT_SYSTEM, f"DOCUMENT:\n{inp.doc.text}", ExtractionOutput)
    return result.parsed


CLASSIFY_SYSTEM = """You classify business documents into exactly one type:
contract, invoice, report, correspondence, or other.
You are given the document and the entities extracted from it.
Also give the runner up type, a brief rationale, and a confidence from 1 to 5 with a reason."""


def format_entities(entities: List[Entity]) -> str:
    return "\n".join(f"- [{e.type}] {e.text}" for e in entities)


def classify(inp: ClassificationInput) -> ClassificationOutput:
    user = f"DOCUMENT:\n{inp.doc.text}\n\nEXTRACTED ENTITIES:\n{format_entities(inp.entities)}"
    result = call_llm(CLASSIFY_SYSTEM, user, ClassificationOutput)
    return result.parsed


SUMMARY_FOCUS = {
    "contract": "parties, effective date, term or duration, payment terms, key obligations, termination conditions",
    "invoice": "vendor, customer, invoice number, line items, total amount and currency, due date",
    "report": "purpose, main findings, key metrics, conclusions, recommendations",
    "correspondence": "sender, recipient, purpose, requested actions, deadlines",
    "other": "the most important facts in the document",
}


def summarize(inp: SummarizationInput) -> SummarizationOutput:
    system = f"""You write structured summaries of business documents.
The document type is: {inp.doc_type}.
Tailor key_fields to this type. Focus on: {SUMMARY_FOCUS[inp.doc_type]}.
Write a concise summary and a title. If a field is not in the document, say 'not specified'.
Rate your confidence from 1 to 5 with a reason."""
    user = f"DOCUMENT:\n{inp.doc.text}\n\nEXTRACTED ENTITIES:\n{format_entities(inp.entities)}"
    result = call_llm(system, user, SummarizationOutput)
    return result.parsed


def run_pipeline(doc_id: str, raw_text: str) -> PipelineResult:
    doc = intake(IntakeInput(doc_id=doc_id, raw_text=raw_text))
    extraction = extract(ExtractionInput(doc=doc))
    classification = classify(ClassificationInput(doc=doc, entities=extraction.entities))
    summary = summarize(
        SummarizationInput(doc=doc, entities=extraction.entities, doc_type=classification.doc_type)
    )
    return PipelineResult(
        doc_id=doc_id,
        entities=extraction.entities,
        doc_type=classification.doc_type,
        summary=summary,
    )
