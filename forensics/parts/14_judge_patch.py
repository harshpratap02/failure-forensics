JUDGE_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.7-flash",
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
]
UNAVAILABLE_SECONDS = 7 * 86400


def short(exc: BaseException, limit: int = 220) -> str:
    return clip(describe_exception(exc).replace("\n", " "), limit)


def reset_cooldowns() -> None:
    _cooldown_until.clear()
    save_cooldowns()


def call_judge(system: str, user: str, expected: List[str]) -> TraceVerdict:
    failures: List[str] = []
    for model in ready_models():
        for attempt in range(ATTEMPTS_PER_MODEL):
            try:
                verdict = ask_judge(model, system, user, expected)
                judge_log.append(model)
                return verdict
            except openai.RateLimitError as exc:
                failures.append(f"{model}: rate limited")
                bench(model, cooldown_for(str(exc)))
                break
            except (openai.InternalServerError, openai.APIConnectionError) as exc:
                failures.append(f"{model}: {type(exc).__name__}")
                if attempt == ATTEMPTS_PER_MODEL - 1:
                    bench(model, DEFAULT_COOLDOWN_SECONDS)
                    break
                time.sleep(min(60, 5 * 2**attempt) + random.uniform(0, 3))
            except openai.NotFoundError as exc:
                failures.append(f"{model}: not available ({short(exc)})")
                print(f"  {model} is not available to this key, benching it for 7 days")
                bench(model, UNAVAILABLE_SECONDS)
                break
            except (openai.BadRequestError, ValueError) as exc:
                failures.append(f"{model}: {short(exc)}")
                print(f"  {model} skipped, {short(exc)}")
                break
    ready_models()
    raise RuntimeError("All judge models failed. " + " | ".join(failures))
