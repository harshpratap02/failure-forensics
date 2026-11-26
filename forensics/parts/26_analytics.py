def analysis_records() -> pd.DataFrame:
    columns = ["doc_id", "trace_id", "step", "category", "certainty", "decided_by", "defect", "timestamp"]
    stamps = list_traces().set_index("trace_id")["timestamp"].to_dict()
    rows = []
    covered = set()

    for path in sorted(DIAG_DIR.glob("*.json")):
        diagnosis = Diagnosis.model_validate_json(path.read_text(encoding="utf-8"))
        feedback = load_feedback(diagnosis.trace_id)
        reviewed = feedback is not None and feedback.status in ("confirmed", "overridden")
        step = feedback.failing_step if reviewed else diagnosis.root_cause_step
        category = feedback.category if reviewed else diagnosis.category
        covered.add(diagnosis.trace_id)
        rows.append(
            {
                "doc_id": diagnosis.doc_id,
                "trace_id": diagnosis.trace_id,
                "step": step,
                "category": category,
                "certainty": "human" if reviewed else diagnosis.certainty,
                "decided_by": "human" if reviewed else "judge",
                "defect": step is not None,
                "timestamp": stamps.get(diagnosis.trace_id, diagnosis.analyzed_at),
            }
        )

    for path in sorted(FEEDBACK_DIR.glob("*.json")):
        feedback = Feedback.model_validate_json(path.read_text(encoding="utf-8"))
        if feedback.trace_id in covered or feedback.status == "flagged":
            continue
        rows.append(
            {
                "doc_id": feedback.doc_id,
                "trace_id": feedback.trace_id,
                "step": feedback.failing_step,
                "category": feedback.category,
                "certainty": "human",
                "decided_by": "human",
                "defect": feedback.failing_step is not None,
                "timestamp": stamps.get(feedback.trace_id, feedback.reviewed_at or feedback.flagged_at),
            }
        )
    return pd.DataFrame(rows, columns=columns)


def review_stats() -> Dict[str, Any]:
    table = feedback_table()
    if table.empty:
        return {}
    reviewed = table[table["status"].isin(["confirmed", "overridden"])]
    stats: Dict[str, Any] = {"flagged": len(table), "reviewed": len(reviewed)}
    if len(reviewed):
        stats["analyzer_agreement"] = round(float((reviewed["status"] == "confirmed").mean()), 2)
        gap = pd.to_datetime(reviewed["reviewed_at"], utc=True, format="ISO8601") - pd.to_datetime(
            reviewed["flagged_at"], utc=True, format="ISO8601"
        )
        stats["median_minutes_flag_to_review"] = round(float(gap.dt.total_seconds().median() / 60), 1)
    fresh = table["analysis_seconds"].dropna()
    if len(fresh):
        stats["fresh_analyses"] = int(len(fresh))
        stats["mean_seconds_to_root_cause"] = round(float(fresh.mean()), 1)
    return stats


def show_dashboard() -> None:
    records = analysis_records()
    if records.empty:
        print("No diagnoses yet.")
        return

    defects = records[records["defect"]]
    print(f"Analyzed traces: {len(records)}, defects found: {len(defects)}")
    if not defects.empty:
        print("Most common failure type:", defects["category"].value_counts().idxmax())
        print("Step that fails most often:", defects["step"].value_counts().idxmax())
    print("Review stats:", review_stats() or "no reviews yet")

    records = records.assign(
        day=pd.to_datetime(records["timestamp"], utc=True, errors="coerce", format="ISO8601").dt.strftime("%Y-%m-%d")
    )
    daily = records.dropna(subset=["day"]).groupby("day").agg(analyzed=("defect", "size"), defects=("defect", "sum"))
    daily["rate"] = daily["defects"] / daily["analyzed"]

    figure = make_subplots(
        rows=2,
        cols=2,
        subplot_titles=("Failure types", "Failing step", "Defect rate by day (analyzed traces)", "Eval dataset growth"),
    )
    if not defects.empty:
        by_category = defects["category"].value_counts()
        figure.add_trace(go.Bar(x=by_category.index.tolist(), y=by_category.values.tolist(), showlegend=False), row=1, col=1)
        by_step = defects["step"].value_counts()
        figure.add_trace(go.Bar(x=by_step.index.tolist(), y=by_step.values.tolist(), showlegend=False), row=1, col=2)
    if not daily.empty:
        figure.add_trace(
            go.Scatter(x=daily.index.tolist(), y=daily["rate"].tolist(), mode="lines+markers", showlegend=False),
            row=2,
            col=1,
        )
    stamps = sorted(case.created_at for case in load_cases())
    if stamps:
        figure.add_trace(
            go.Scatter(x=stamps, y=list(range(1, len(stamps) + 1)), mode="lines+markers", line_shape="hv", showlegend=False),
            row=2,
            col=2,
        )
    figure.update_layout(height=640, title_text="Failure analytics")
    figure.show()

