BATCH_ID = "demo50"
INFRA_MARKERS = (
    "RateLimitError", "InternalServerError", "APIConnectionError", "APITimeoutError",
    "429", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE",
)
TABLE_COLUMNS = [
    "doc_id", "family", "version", "status", "oracle", "oracle_step",
    "min_conf", "tokens", "trace_id", "failures",
]


def batch_traces(batch_id=BATCH_ID, version=None):
    found = []
    for path in sorted(TRACES_DIR.glob("*.json")):
        try:
            trace = Trace.model_validate_json(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        meta = trace.metadata
        if meta.get("batch_id") == batch_id and (version is None or meta.get("pipeline_version") == version):
            found.append(trace)
    return found


def is_infrastructure_error(trace):
    text = trace.error or " ".join(span.error or "" for span in trace.spans)
    return any(marker in text for marker in INFRA_MARKERS)


def run_batch(docs, version, batch_id=BATCH_ID, limit=None):
    set_pipeline_version(version)
    done = {trace.doc_id for trace in batch_traces(batch_id, version)}
    todo = [doc for doc in docs if doc["doc_id"] not in done]
    if limit is not None:
        todo = todo[:limit]
    print(f"{len(done)} already done, running {len(todo)} now")

    for number, doc in enumerate(todo, start=1):
        metadata = {
            "batch_id": batch_id,
            "family": doc["family"],
            "failure_mode": doc["failure_mode"],
            "expected_type": doc["expected_type"],
            "checks": doc["checks"],
        }
        try:
            trace = run_traced(doc["doc_id"], doc["text"], metadata=metadata, persist=False)
        except KeyboardInterrupt:
            print("Interrupted. Finished documents are saved, run the same command to resume.")
            return
        if is_infrastructure_error(trace):
            print(f"\nStopping at {doc['doc_id']}: {clip(trace.error or 'service unavailable', 200)}")
            print("Nothing was saved for this document. Run the same command later to resume.")
            return
        trace.metadata["oracle"] = run_oracle(trace, doc["checks"])
        save_trace(trace)
        verdict = trace.metadata["oracle"]
        step = f" at {verdict['step']}" if verdict["step"] else ""
        print(f"{number}/{len(todo)}  {doc['doc_id']:<30} status={trace.status:<9} oracle={verdict['verdict']}{step}")
    print("Batch finished.")


def batch_table(batch_id=BATCH_ID, version=None):
    rows = []
    for trace in batch_traces(batch_id, version):
        oracle = trace.metadata.get("oracle", {})
        rows.append(
            {
                "doc_id": trace.doc_id,
                "family": trace.metadata.get("family"),
                "version": trace.metadata.get("pipeline_version"),
                "status": trace.status,
                "oracle": oracle.get("verdict"),
                "oracle_step": oracle.get("step"),
                "min_conf": trace.min_confidence(),
                "tokens": trace.total_tokens(),
                "trace_id": trace.trace_id,
                "failures": " | ".join(item["message"] for item in oracle.get("failures", [])),
            }
        )
    return pd.DataFrame(rows, columns=TABLE_COLUMNS)


def batch_summary(version, batch_id=BATCH_ID):
    table = batch_table(batch_id, version)
    if table.empty:
        print(f"No traces for {version} yet.")
        return table
    failed = table[table.oracle == "fail"]
    silent = failed[failed.status == "success"]
    confident = failed[failed.min_conf >= 4]
    print(f"{version}: {len(table)} documents, {len(failed)} failed the oracle ({len(failed) / len(table):.0%}), {int((table.oracle == 'error').sum())} pipeline errors")
    print(f"  silent failures, trace status was success: {len(silent)} of {len(failed)}")
    print(f"  failures where every step reported confidence 4 or 5: {len(confident)} of {len(failed)}")
    print("  failing step:", failed.oracle_step.value_counts().to_dict())
    print("  by family:", failed.family.value_counts().to_dict())
    return table


def compare_versions(old="v1", new="v2", batch_id=BATCH_ID):
    before = batch_table(batch_id, old).drop_duplicates("doc_id", keep="last").set_index("doc_id")
    after = batch_table(batch_id, new).drop_duplicates("doc_id", keep="last").set_index("doc_id")
    labels = {
        ("fail", "pass"): "fixed",
        ("pass", "fail"): "regressed",
        ("fail", "fail"): "still failing",
        ("pass", "pass"): "pass both",
    }
    rows = []
    for doc_id in before.index.intersection(after.index):
        pair = (before.loc[doc_id, "oracle"], after.loc[doc_id, "oracle"])
        rows.append(
            {
                "doc_id": doc_id,
                "family": before.loc[doc_id, "family"],
                f"{old}": pair[0],
                f"{new}": pair[1],
                "outcome": labels.get(pair, "error"),
            }
        )
    table = pd.DataFrame(rows)
    if not table.empty:
        print(table.outcome.value_counts().to_dict())
    return table
