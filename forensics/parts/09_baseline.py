def predicted_type(trace: Trace) -> Optional[str]:
    return (trace.final_output or {}).get("doc_type")


def baseline_table() -> pd.DataFrame:
    rows = []
    for trace_id in list_traces().trace_id:
        trace = load_trace(trace_id)
        expected = trace.metadata.get("expected_type")
        if expected is None:
            continue
        rows.append(
            {
                "doc_id": trace.doc_id,
                "failure_mode": trace.metadata.get("failure_mode"),
                "expected": expected,
                "predicted": predicted_type(trace),
                "status": trace.status,
                "min_conf": trace.min_confidence(),
            }
        )
    table = pd.DataFrame(rows)
    table["type_ok"] = table.expected == table.predicted
    return table


baseline = baseline_table()
scored = baseline[baseline.status != "failure"]
print(f"Type accuracy on completed runs: {scored.type_ok.mean():.2f}")
print("Wrong type but status is not failure:", int((~scored.type_ok).sum()))
baseline
