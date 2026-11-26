import threading
from dataclasses import dataclass

from openai import OpenAI
from pydantic import BaseModel
from tenacity import retry, stop_after_attempt, wait_exponential

client = OpenAI(api_key=GEMINI_API_KEY, base_url=BASE_URL)

_throttle_lock = threading.Lock()
_last_call_at = 0.0


def _wait_for_slot() -> None:
    global _last_call_at
    with _throttle_lock:
        gap = time.time() - _last_call_at
        if gap < MIN_SECONDS_BETWEEN_CALLS:
            time.sleep(MIN_SECONDS_BETWEEN_CALLS - gap)
        _last_call_at = time.time()


@dataclass
class LLMResult:
    parsed: BaseModel
    raw: str
    prompt_tokens: int
    completion_tokens: int
    latency_s: float
    system: str
    user: str


@retry(stop=stop_after_attempt(5), wait=wait_exponential(multiplier=2, min=4, max=60))
def call_llm(system: str, user: str, response_model: type[BaseModel], temperature: float = 0.0) -> LLMResult:
    _wait_for_slot()
    started = time.time()
    response = client.chat.completions.parse(
        model=MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        response_format=response_model,
        temperature=temperature,
    )
    message = response.choices[0].message
    if message.parsed is None:
        raise ValueError(f"Model refused or failed to parse: {message.refusal}")

    usage = response.usage
    return LLMResult(
        parsed=message.parsed,
        raw=message.content,
        prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
        completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
        latency_s=time.time() - started,
        system=system,
        user=user,
    )
