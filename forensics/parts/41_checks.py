
def show_summary(doc_id, version="v1", batch_id=BATCH_ID):
    trace = next(t for t in batch_traces(batch_id, version) if t.doc_id == doc_id)
    print(source_text(trace))
    print()
    print("type:", (trace.final_output or {}).get("doc_type"))
    for field in summary_fields(trace):
        print(f"{field['name']}: {field['value']}")


def ocr_date_robustness(trials=400, seed=11):
    shuffler = random.Random(seed)
    formats = [long_date, short_date, lambda value: value.isoformat()]
    missed = []
    for _ in range(trials):
        value = random_date(shuffler)
        text = shuffler.choice(formats)(value)
        damaged = ocr_damage(text, shuffler)
        if value not in source_dates(damaged):
            missed.append((text, damaged))
    print(f"dates recovered after simulated OCR damage: {trials - len(missed)} of {trials}")
    for text, damaged in missed[:8]:
        print(f"  {text!r} became {damaged!r}")
    return missed
