_current_trace: ContextVar[Optional[Trace]] = ContextVar("current_trace", default=None)
_current_span: ContextVar[Optional[Span]] = ContextVar("current_span", default=None)


def to_jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    return value


def describe_exception(exc: BaseException) -> str:
    if isinstance(exc, RetryError):
        inner = exc.last_attempt.exception()
        if inner is not None:
            exc = inner
    return f"{type(exc).__name__}: {exc}"


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def is_grounded(snippet: str, source: str) -> bool:
    return normalize(snippet) in normalize(source)


def check_extraction(inp: ExtractionInput, out: ExtractionOutput) -> List[str]:
    warnings = []
    if not out.entities:
        warnings.append("No entities extracted")
    for entity in out.entities:
        if not is_grounded(entity.text, inp.doc.text):
            warnings.append(f"Entity not found in source: {entity.text!r}")
    return warnings


def check_classification(inp: ClassificationInput, out: ClassificationOutput) -> List[str]:
    warnings = []
    if out.doc_type == out.runner_up_type:
        warnings.append("Runner up type is the same as the chosen type")
    return warnings


def check_summary(inp: SummarizationInput, out: SummarizationOutput) -> List[str]:
    warnings = []
    if not out.summary.strip():
        warnings.append("Empty summary")
    if not out.key_fields:
        warnings.append("No key fields produced")
    return warnings


def traced(name: str, validator: Optional[Callable] = None) -> Callable:
    def decorator(fn: Callable) -> Callable:
        original = getattr(fn, "_forensics_original", fn)

        @functools.wraps(original)
        def wrapper(inp, *args, **kwargs):
            trace = _current_trace.get()
            if trace is None:
                return original(inp, *args, **kwargs)

            span = Span(
                span_id=new_span_id(),
                trace_id=trace.trace_id,
                parent_span_id=trace.root_span_id,
                name=name,
                started_at=now_iso(),
                input=to_jsonable(inp),
            )
            trace.spans.append(span)
            token = _current_span.set(span)
            started = time.perf_counter()
            try:
                output = original(inp, *args, **kwargs)
            except Exception as exc:
                span.status = "error"
                span.error = describe_exception(exc)
                raise
            else:
                span.output = to_jsonable(output)
                span.confidence = getattr(output, "confidence", None)
                span.confidence_reason = getattr(output, "confidence_reason", None)
                if validator is not None:
                    try:
                        span.warnings = validator(inp, output)
                    except Exception as exc:
                        span.warnings = [f"Validator crashed: {describe_exception(exc)}"]
                return output
            finally:
                span.latency_s = round(time.perf_counter() - started, 4)
                _current_span.reset(token)

        wrapper._forensics_original = original
        return wrapper

    return decorator


def _record_llm_call(call: LLMCall) -> None:
    span = _current_span.get()
    if span is not None:
        span.llm_calls.append(call)


_base_call_llm = getattr(call_llm, "_forensics_original", call_llm)


@functools.wraps(_base_call_llm)
def call_llm(system: str, user: str, response_model: type[BaseModel], temperature: float = 0.0) -> LLMResult:
    started = time.perf_counter()
    try:
        result = _base_call_llm(system, user, response_model, temperature)
    except Exception as exc:
        _record_llm_call(
            LLMCall(
                system=system,
                user=user,
                latency_s=round(time.perf_counter() - started, 4),
                error=describe_exception(exc),
            )
        )
        raise
    _record_llm_call(
        LLMCall(
            system=system,
            user=user,
            raw_response=result.raw or "",
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            latency_s=round(result.latency_s, 4),
        )
    )
    return result


call_llm._forensics_original = _base_call_llm
