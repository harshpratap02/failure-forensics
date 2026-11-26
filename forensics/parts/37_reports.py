
def plot_regression_trend():
    history = regression_history()
    if history.empty:
        print("No complete regression runs yet.")
        return
    names = [
        f"{number}. {label} [{version}]"
        for number, (label, version) in enumerate(zip(history["label"], history["version"]), start=1)
    ]
    figure = go.Figure()
    for column, title in (("resolved", "resolved"), ("still_failing", "still failing"), ("flaky", "flaky")):
        share = (history[column] / history["cases"]).round(2)
        figure.add_trace(
            go.Scatter(
                x=names,
                y=share,
                mode="lines+markers",
                name=title,
                customdata=history["cases"],
                hovertemplate="%{y:.0%} of %{customdata} cases<extra>" + title + "</extra>",
            )
        )
    figure.update_layout(
        title="Share of known issues by regression run (complete runs only)",
        yaxis=dict(title="share of eval cases", range=[0, 1.05]),
        height=420,
    )
    figure.show()


def headline(batch_ids=("demo50", "variants")):
    rows = []
    for batch_id in batch_ids:
        for version in PROMPT_SETS:
            table = run_table(version, batch_id)
            if table.empty:
                continue
            failed = table[table.oracle == "fail"]
            rows.append(
                {
                    "set": batch_id,
                    "version": version,
                    "documents": len(table),
                    "oracle failures": len(failed),
                    "failure rate": round(len(failed) / len(table), 2),
                    "caught by trace status": int((failed.status != "success").sum()),
                }
            )
    return pd.DataFrame(rows)
