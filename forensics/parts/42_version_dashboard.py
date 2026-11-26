
def failure_catch_table(batch_id="demo50", version="v1"):
    table = run_table(version, batch_id)
    traces = {t.trace_id: t for t in batch_traces(batch_id, version)}
    failed = table.oracle == "fail"
    alerts = {
        "trace status not success": table.status != "success",
        "any step confidence <= 4": table.min_conf.fillna(5) <= 4,
        "deterministic rule layer": table.trace_id.map(lambda trace_id: bool(hard_findings(traces[trace_id]))),
    }
    rows = []
    for name, flag in alerts.items():
        flag = flag.astype(bool)
        rows.append(
            {
                "monitor": name,
                "alerts": int(flag.sum()),
                "failures caught": int((flag & failed).sum()),
                "failures": int(failed.sum()),
            }
        )
    return pd.DataFrame(rows)


def show_version_dashboard(batch_ids=("demo50", "variants")):
    colors = {"v1": "#d93025", "v2": "#1a73e8"}
    rows = []
    for batch_id in batch_ids:
        for version in PROMPT_SETS:
            table = run_table(version, batch_id)
            for family, group in table.groupby("family"):
                rows.append(
                    {
                        "set": batch_id,
                        "version": version,
                        "family": family,
                        "documents": len(group),
                        "failed": int((group.oracle == "fail").sum()),
                    }
                )
    frame = pd.DataFrame(rows)
    if frame.empty:
        print("No batch traces yet.")
        return

    catch = failure_catch_table("demo50", "v1")
    total = int(catch.failures.iloc[0]) if not catch.empty else 0
    history = regression_runs()
    full = history[history.cases == history.cases.max()].reset_index(drop=True) if not history.empty else history

    figure = make_subplots(
        rows=2,
        cols=2,
        subplot_titles=(
            "Failure rate by document set",
            "Failures by family",
            f"What flags the {total} v1 failures (demo50)",
            "Known issues resolved, full regression runs",
        ),
    )

    families = frame.groupby("family").failed.sum()
    families = families[families > 0].index.tolist()
    for version in PROMPT_SETS:
        part = frame[frame.version == version]
        by_set = part.groupby("set")[["documents", "failed"]].sum()
        figure.add_trace(
            go.Bar(name=version, x=by_set.index.tolist(), y=(by_set.failed / by_set.documents).round(2).tolist(), marker_color=colors[version], legendgroup=version),
            row=1,
            col=1,
        )
        by_family = part.groupby("family").failed.sum().reindex(families, fill_value=0)
        figure.add_trace(
            go.Bar(name=version, x=families, y=by_family.tolist(), marker_color=colors[version], legendgroup=version, showlegend=False),
            row=1,
            col=2,
        )

    if not catch.empty:
        figure.add_trace(go.Bar(name="alerts raised", x=catch.monitor.tolist(), y=catch.alerts.tolist(), marker_color="#9aa0a6"), row=2, col=1)
        figure.add_trace(go.Bar(name="real failures caught", x=catch.monitor.tolist(), y=catch["failures caught"].tolist(), marker_color="#1e8e3e"), row=2, col=1)

    if not full.empty:
        names = [f"{number}. {label}" for number, label in enumerate(full["label"], start=1)]
        figure.add_trace(
            go.Scatter(
                x=names,
                y=(full.resolved / full.cases).round(2).tolist(),
                mode="lines+markers",
                name="resolved share",
                marker=dict(color=[colors.get(version, "#5f6368") for version in full["version"]], size=11),
                line=dict(color="#9aa0a6"),
            ),
            row=2,
            col=2,
        )

    figure.update_layout(barmode="group", height=760, title_text="Pipeline versions: failures and monitoring")
    figure.update_yaxes(range=[0, 1.05], row=2, col=2)
    figure.show()
    print(catch.to_string(index=False))
    print("Note: demo50 was built to target v1's weak spots, so its failure rate is not a real-world rate.")
