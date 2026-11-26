
class Ping(BaseModel):
    answer: str
    confidence: Confidence


def classify_error(exc):
    text = describe_exception(exc)
    if "RESOURCE_EXHAUSTED" in text or "429" in text:
        return "quota used up (429), wait for the daily reset"
    if "UNAVAILABLE" in text or "503" in text:
        return "service overloaded (503), try again in 30 minutes"
    if "NOT_FOUND" in text or "404" in text:
        return "model not available to this key (404)"
    return short(exc, 200)


def probe(models=None):
    for model in models or [MODEL]:
        try:
            _wait_for_slot()
            response = client.chat.completions.parse(
                model=model,
                messages=[
                    {"role": "system", "content": "Reply briefly."},
                    {"role": "user", "content": "Say hello in one word."},
                ],
                response_format=Ping,
                temperature=0.0,
            )
            print(f"{model:<24} OK      {response.choices[0].message.parsed}")
        except Exception as exc:
            print(f"{model:<24} FAILED  {classify_error(exc)}")
