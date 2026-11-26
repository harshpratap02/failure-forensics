
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


def cached_analyzer_frame(version="v1", batch_id=BATCH_ID):
    rows = []
    for trace in batch_traces(batch_id, version):
        diagnosis = load_diagnosis(trace.trace_id)
        if diagnosis is None or diagnosis.judge_model in ("none", "rules"):
            continue
        oracle = trace.metadata.get("oracle", {})
        rows.append(
            {
                "doc_id": trace.doc_id,
                "family": trace.metadata.get("family"),
                "oracle": oracle.get("verdict"),
                "oracle_step": oracle.get("step"),
                "analyzer_step": diagnosis.root_cause_step,
                "category": diagnosis.category,
                "certainty": diagnosis.certainty,
                "judge": diagnosis.judge_model,
            }
        )
    return pd.DataFrame(rows)


def quota_clock():
    pacific = ZoneInfo("America/Los_Angeles")
    india = ZoneInfo("Asia/Kolkata")
    now = datetime.now(pacific)
    reset = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    print("now in India :", now.astimezone(india).strftime("%d %b %H:%M"))
    print("next reset   :", reset.astimezone(india).strftime("%d %b %H:%M"), "IST")
    print("hours left   :", round((reset - now).total_seconds() / 3600, 1))
