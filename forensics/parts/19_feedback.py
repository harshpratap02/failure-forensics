import difflib
import html as html_lib
from typing import get_args

import ipywidgets as widgets
from IPython.display import HTML, display

FEEDBACK_DIR = PROJECT_DIR / "feedback"
FEEDBACK_DIR.mkdir(exist_ok=True)

STEPS = ["intake", "extraction", "classification", "summarization"]
CATEGORY_CHOICES = list(TAXONOMY)


class Feedback(BaseModel):
    trace_id: str
    doc_id: str
    status: Literal["flagged", "confirmed", "overridden"] = "flagged"
    flagged_at: str = Field(default_factory=now_iso)
    reviewed_at: Optional[str] = None
    analysis_seconds: Optional[float] = None
    diagnosis_step: Optional[str] = None
    diagnosis_category: Optional[str] = None
    failing_step: Optional[str] = None
    category: Optional[str] = None
    corrected_output: Optional[Dict[str, Any]] = None
    note: str = ""


def feedback_path(trace_id: str) -> Path:
    return FEEDBACK_DIR / f"{trace_id}.json"


def load_feedback(trace_id: str) -> Optional[Feedback]:
    path = feedback_path(trace_id)
    if not path.exists():
        return None
    return Feedback.model_validate_json(path.read_text(encoding="utf-8"))


def save_feedback(feedback: Feedback) -> None:
    feedback_path(feedback.trace_id).write_text(feedback.model_dump_json(indent=2), encoding="utf-8")


def feedback_table() -> pd.DataFrame:
    rows = []
    for path in sorted(FEEDBACK_DIR.glob("*.json")):
        item = Feedback.model_validate_json(path.read_text(encoding="utf-8"))
        rows.append(item.model_dump(exclude={"corrected_output"}) | {"has_correction": item.corrected_output is not None})
    return pd.DataFrame(rows)


print("Review records on Drive:", len(list(FEEDBACK_DIR.glob("*.json"))))
