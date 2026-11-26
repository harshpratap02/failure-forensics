
def run_table(version, batch_id=BATCH_ID):
    return batch_table(batch_id, version).drop_duplicates("doc_id", keep="last")


def alert_quality(table, name, alert):
    failed = table.oracle == "fail"
    total = int(failed.sum())
    caught = int((alert & failed).sum())
    raised = int(alert.sum())
    return {
        "monitor": name,
        "alerts raised": raised,
        "real failures caught": f"{caught} of {total}",
        "recall": round(caught / total, 2) if total else 0.0,
        "precision": round(caught / raised, 2) if raised else 0.0,
    }


def monitoring_report(version="v1"):
    table = run_table(version)
    if table.empty:
        print(f"No traces for {version}.")
        return table
    conf = table.min_conf.fillna(5)
    rows = [
        alert_quality(table, "trace status is not success", table.status != "success"),
        alert_quality(table, "any step confidence <= 2", conf <= 2),
        alert_quality(table, "any step confidence <= 3", conf <= 3),
        alert_quality(table, "any step confidence <= 4", conf <= 4),
    ]
    print(f"{version}: {len(table)} documents, {int((table.oracle == 'fail').sum())} real failures according to the oracle")
    return pd.DataFrame(rows)


def confidence_table(version="v1"):
    table = run_table(version)
    return pd.crosstab(table.min_conf.fillna(0).astype(int), table.oracle)


def family_table(version="v1"):
    table = run_table(version)
    grouped = table.groupby("family").agg(
        documents=("doc_id", "count"),
        failed=("oracle", lambda values: int((values == "fail").sum())),
    )
    grouped["failure rate"] = (grouped.failed / grouped.documents).round(2)
    return grouped.sort_values("failure rate", ascending=False)


def model_seconds(trace):
    return sum(call.latency_s for span in trace.spans for call in span.llm_calls)


def version_cost(batch_id=BATCH_ID):
    rows = []
    for version in PROMPT_SETS:
        traces = batch_traces(batch_id, version)
        if not traces:
            continue
        rows.append(
            {
                "version": version,
                "documents": len(traces),
                "mean tokens per document": round(sum(t.total_tokens() for t in traces) / len(traces)),
                "mean model seconds per document": round(sum(model_seconds(t) for t in traces) / len(traces), 1),
            }
        )
    return pd.DataFrame(rows)
