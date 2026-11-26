
def call_judge(system, user, expected):
    failures = []
    for model in ready_models():
        for attempt in range(ATTEMPTS_PER_MODEL):
            try:
                verdict = ask_judge(model, system, user, expected)
                judge_log.append(model)
                return verdict
            except openai.RateLimitError as exc:
                failures.append(f"{model}: rate limited")
                print(f"  {model}: rate limited, {short(exc, 200)}")
                bench(model, cooldown_for(str(exc)))
                break
            except (openai.InternalServerError, openai.APIConnectionError) as exc:
                failures.append(f"{model}: {type(exc).__name__}")
                print(f"  {model}: {type(exc).__name__}, attempt {attempt + 1} of {ATTEMPTS_PER_MODEL}")
                if attempt == ATTEMPTS_PER_MODEL - 1:
                    bench(model, DEFAULT_COOLDOWN_SECONDS)
                    break
                time.sleep(min(60, 5 * 2**attempt) + random.uniform(0, 3))
            except openai.NotFoundError as exc:
                failures.append(f"{model}: not available")
                print(f"  {model} is not available to this key, benching it for 7 days")
                bench(model, UNAVAILABLE_SECONDS)
                break
            except (openai.BadRequestError, ValueError) as exc:
                failures.append(f"{model}: {short(exc)}")
                print(f"  {model} skipped, {short(exc)}")
                break
    ready_models()
    raise RuntimeError("All judge models failed. " + " | ".join(failures))
