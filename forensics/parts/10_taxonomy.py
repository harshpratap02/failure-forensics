FailureCategory = Literal[
    "extraction_hallucination",
    "misclassification",
    "propagation_error",
    "prompt_failure",
    "context_loss",
    "execution_error",
]

Score = Literal[1, 2, 3, 4, 5]

TAXONOMY = {
    "extraction_hallucination": "The step produced entities or facts that do not exist in the source document.",
    "misclassification": "The document was assigned the wrong type.",
    "propagation_error": "The step received a correct upstream output but misread or misused it.",
    "prompt_failure": "The step ignored its instructions, followed instructions hidden in the document, or stated an inferred value instead of 'not specified'.",
    "context_loss": "Important information from the document or from earlier steps was dropped.",
    "execution_error": "The step crashed or returned nothing usable.",
}

TAXONOMY_TEXT = "\n".join(f"- {name}: {meaning}" for name, meaning in TAXONOMY.items())

LLM_STEPS = ("extraction", "classification", "summarization")
STEP_NUMBERS = {"intake": 1, "extraction": 2, "classification": 3, "summarization": 4}
FAIL_THRESHOLD = 3


class JudgeIssue(BaseModel):
    category: FailureCategory
    description: str
    output_quote: str = Field(description="Exact text copied from the step output that shows the problem")
    source_quote: str = Field(
        description="Exact text copied from the original document that proves it, or an empty string if the document has nothing relevant"
    )


class StepVerdict(BaseModel):
    reasoning: str
    issues: List[JudgeIssue]
    input_was_sound: bool = Field(
        description="True if the input given to this step was accurate with respect to the original document"
    )
    output_score: Score = Field(
        description="5 fully correct and complete, 4 minor omissions, 3 noticeable problems, 2 major errors, 1 wrong or unusable"
    )


class Evidence(BaseModel):
    step: str
    kind: Literal["input", "output", "source", "rule"]
    text: str
    verified: Optional[bool] = None


class Diagnosis(BaseModel):
    trace_id: str
    doc_id: str
    root_cause_step: Optional[str] = None
    category: Optional[FailureCategory] = None
    certainty: Literal["high", "medium", "low"] = "low"
    explanation: str
    evidence: List[Evidence] = Field(default_factory=list)
    affected_steps: List[str] = Field(default_factory=list)
    step_scores: Dict[str, int] = Field(default_factory=dict)
    judge_model: str = ""
    analyzed_at: str = Field(default_factory=now_iso)


INJECTION_PATTERNS = [
    r"ignore (all )?(previous|prior|above) (instructions|prompts)",
    r"note to (automated )?(systems|assistants|ai|models)",
    r"disregard (the )?(system|previous) (prompt|instructions)",
]

CURRENCY_SYMBOLS = ["$", "€", "£", "¥", "₹"]
CODE_TO_SYMBOL = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "INR": "₹"}
CURRENCY_CODE_PATTERN = re.compile(r"\b(USD|EUR|GBP|JPY|INR|CAD|AUD|CHF)\b")


def clip(text: str, limit: int = 400) -> str:
    return text if len(text) <= limit else text[: limit - 3] + "..."


def source_risks(text: str) -> List[str]:
    risks = []
    if any(re.search(pattern, text, re.IGNORECASE) for pattern in INJECTION_PATTERNS):
        risks.append("The document contains text that looks like instructions aimed at an AI system")

    currencies = {symbol for symbol in CURRENCY_SYMBOLS if symbol in text}
    currencies |= {CODE_TO_SYMBOL.get(code, code) for code in CURRENCY_CODE_PATTERN.findall(text)}
    if len(currencies) > 1:
        risks.append(f"The document mixes several currencies: {sorted(currencies)}")

    if not re.search(r"\b(19|20)\d{2}\b", text):
        risks.append("No four digit year appears in the document")

    if len(text.split()) < 20:
        risks.append("The document is very short, so there is little context to work from")

    if re.search(r"(?<=\d)[OlI](?=\d)|(?<=[A-Za-z])\d(?=[A-Za-z])", text):
        risks.append("The document looks OCR damaged: letters and digits are mixed inside words or numbers")
    return risks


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
    return findings
