
def regression_runs(include_incomplete=False):
    rows = []
    for path in sorted(RUNS_DIR.glob("run_*.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        complete = run.get("complete", run["summary"].get("errors", 0) == 0)
        if not complete and not include_incomplete:
            continue
        rows.append(
            {
                "run_id": run["run_id"],
                "started_at": run["started_at"],
                "label": run["label"],
                "version": run["pipeline_version"],
                "repeats": run.get("repeats", 1),
                **run["summary"],
            }
        )
    return pd.DataFrame(rows)


def plot_regression_trend():
    history = regression_runs()
    if history.empty:
        print("No complete regression runs yet.")
        return
    full = history[history.cases == history.cases.max()].reset_index(drop=True)
    names = [
        f"{number}. {label} [{version}, x{repeats}]"
        for number, (label, version, repeats) in enumerate(zip(full["label"], full["version"], full["repeats"]), start=1)
    ]
    figure = go.Figure()
    for column, title in (("resolved", "resolved"), ("still_failing", "still failing"), ("flaky", "flaky")):
        figure.add_trace(go.Scatter(x=names, y=(full[column] / full["cases"]).round(2), mode="lines+markers", name=title))
    figure.update_layout(
        title=f"Share of known issues, runs covering all {int(full.cases.max())} cases",
        yaxis=dict(title="share of eval cases", range=[0, 1.05]),
        height=420,
    )
    figure.show()
    hidden = len(history) - len(full)
    if hidden:
        print(f"{hidden} runs that cover only some of the cases are left out of the chart.")


def case_reliability(since="2026-11-22"):
    counts = {}
    for path in sorted(RUNS_DIR.glob("run_*.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        complete = run.get("complete", run["summary"].get("errors", 0) == 0)
        if not complete or run["started_at"] < since:
            continue
        for item in run["results"]:
            key = (item["case_id"], item["doc_id"], run["pipeline_version"])
            tally = counts.setdefault(key, {"pass": 0, "fail": 0})
            for outcome in item["runs"]:
                if outcome in tally:
                    tally[outcome] += 1
    rows = [
        {
            "case_id": case_id,
            "doc_id": doc_id,
            "version": version,
            "passes": tally["pass"],
            "fails": tally["fail"],
            "runs": tally["pass"] + tally["fail"],
        }
        for (case_id, doc_id, version), tally in counts.items()
    ]
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    frame["pass rate"] = (frame.passes / frame.runs).round(2)
    return frame.sort_values(["version", "pass rate", "case_id"]).reset_index(drop=True)


def reliability_summary(since="2026-11-22"):
    frame = case_reliability(since)
    if frame.empty:
        return frame
    rows = []
    for version, group in frame.groupby("version"):
        rows.append(
            {
                "version": version,
                "cases": len(group),
                "case runs": int(group.runs.sum()),
                "mean pass rate per case": round(float(group["pass rate"].mean()), 2),
                "cases with mixed outcomes": int(((group.passes > 0) & (group.fails > 0)).sum()),
            }
        )
    return pd.DataFrame(rows)
