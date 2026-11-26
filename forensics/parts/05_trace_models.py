import functools
import secrets
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Literal, Optional

from tenacity import RetryError

LOW_CONFIDENCE = 2


def new_trace_id() -> str:
    return secrets.token_hex(16)


def new_span_id() -> str:
    return secrets.token_hex(8)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class LLMCall(BaseModel):
    system: str
    user: str
    raw_response: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_s: float = 0.0
    error: Optional[str] = None


class Span(BaseModel):
    span_id: str
    trace_id: str
    parent_span_id: str
    name: str
    started_at: str
    latency_s: float = 0.0
    status: Literal["ok", "error"] = "ok"
    input: Any = None
    output: Any = None
    llm_calls: List[LLMCall] = Field(default_factory=list)
    confidence: Optional[int] = None
    confidence_reason: Optional[str] = None
    warnings: List[str] = Field(default_factory=list)
    error: Optional[str] = None


class Trace(BaseModel):
    trace_id: str
    root_span_id: str
    doc_id: str
    started_at: str
    ended_at: Optional[str] = None
    duration_s: float = 0.0
    status: Literal["success", "degraded", "failure"] = "success"
    final_score: Optional[float] = None
    final_output: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    spans: List[Span] = Field(default_factory=list)

    def total_tokens(self) -> int:
        return sum(c.prompt_tokens + c.completion_tokens for s in self.spans for c in s.llm_calls)

    def min_confidence(self) -> Optional[int]:
        values = [s.confidence for s in self.spans if s.confidence is not None]
        return min(values) if values else None

    def warning_count(self) -> int:
        return sum(len(s.warnings) for s in self.spans)
