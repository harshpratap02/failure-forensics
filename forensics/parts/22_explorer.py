def launch_explorer() -> widgets.Widget:
    state: Dict[str, Any] = {"trace": None, "diagnosis": None, "feedback": None}
    label_style = {"description_width": "110px"}
    wide_box = widgets.Layout(width="95%", max_width="1000px")

    trace_dd = widgets.Dropdown(description="Trace", style=label_style, layout=widgets.Layout(width="620px"))
    refresh_btn = widgets.Button(description="Refresh list")
    view = widgets.HTML()
    message = widgets.HTML()
    flag_btn = widgets.Button(description="Flag as bad output", button_style="danger", layout=widgets.Layout(width="auto", min_width="180px"))
    step_dd = widgets.Dropdown(
        options=[("(select a step)", "")] + [(step, step) for step in STEPS],
        description="Failing step",
        style=label_style,
        layout=widgets.Layout(width="320px"),
    )
    category_dd = widgets.Dropdown(
        options=[("(select a category)", "")] + [(name, name) for name in CATEGORY_CHOICES],
        description="Category",
        style=label_style,
        layout=widgets.Layout(width="420px"),
    )
    load_btn = widgets.Button(
        description="Load step output as a starting point",
        layout=widgets.Layout(width="auto", min_width="320px"),
    )
    correction = widgets.Textarea(
        placeholder="Optional. The corrected output for the failing step as a JSON object. You may keep only the fields you are correcting.",
        layout=widgets.Layout(width="95%", max_width="1000px", height="170px"),
    )
    note = widgets.Textarea(
        placeholder="Optional note for the eval case",
        layout=widgets.Layout(width="95%", max_width="1000px", height="60px"),
    )
    save_btn = widgets.Button(description="Save review", button_style="success", layout=widgets.Layout(width="auto", min_width="160px"))

    def say(text: str, level: str = "info") -> None:
        colors = {"info": "#e8f0fe", "ok": "#e6f4ea", "warn": "#fef7e0", "error": "#fce8e6"}
        message.value = (
            f'<div style="padding:8px 12px;border-radius:6px;background:{colors[level]};color:#202124;'
            f'font-family:system-ui,sans-serif;font-size:14px">{esc(text)}</div>'
        )

    def choose(dropdown: widgets.Dropdown, value: Optional[str]) -> None:
        allowed = [option[1] for option in dropdown.options]
        dropdown.value = value if value in allowed else ""

    def options() -> List[tuple]:
        entries = []
        for row in list_traces().itertuples():
            if feedback_path(row.trace_id).exists():
                tag = "reviewed"
            elif diagnosis_path(row.trace_id).exists():
                tag = "diagnosed"
            else:
                tag = "not diagnosed"
            entries.append((f"{row.doc_id}   [{row.status}, {tag}]", row.trace_id))
        return entries

    def refresh_view() -> None:
        trace = state["trace"]
        view.value = render_trace(trace, state["diagnosis"], state["feedback"]) if trace is not None else ""

    def select(trace_id: str) -> None:
        trace = load_trace(trace_id)
        diagnosis, feedback = load_diagnosis(trace_id), load_feedback(trace_id)
        state.update(trace=trace, diagnosis=diagnosis, feedback=feedback)
        step_value = feedback.failing_step if feedback and feedback.failing_step else (diagnosis.root_cause_step if diagnosis else "")
        category_value = feedback.category if feedback and feedback.category else (diagnosis.category if diagnosis else "")
        choose(step_dd, step_value)
        choose(category_dd, category_value)
        correction.value = json.dumps(feedback.corrected_output, indent=2, ensure_ascii=False) if feedback and feedback.corrected_output else ""
        note.value = feedback.note if feedback else ""
        message.value = ""
        refresh_view()

    def on_pick(change: Dict[str, Any]) -> None:
        if change["new"]:
            select(change["new"])

    def on_refresh(_: Any) -> None:
        current = trace_dd.value
        entries = options()
        trace_dd.options = entries
        if current in [value for _, value in entries]:
            trace_dd.value = current

    def on_flag(_: Any) -> None:
        trace = state["trace"]
        if trace is None:
            say("Pick a trace first.", "warn")
            return
        cached = load_diagnosis(trace.trace_id) is not None
        say("Loading the saved diagnosis." if cached else "Running the backward analysis.", "info")
        started = time.perf_counter()
        diagnosis = None
        try:
            diagnosis = analyze_trace(trace)
        except JudgeQuotaExhausted as exc:
            say(f"The judge models are out of quota, {exc}. The trace is flagged and you can set the root cause by hand below.", "warn")
        except Exception as exc:
            say(f"The analysis failed, {describe_exception(exc)}. The trace is flagged and you can set the root cause by hand below.", "error")
        elapsed = time.perf_counter() - started

        feedback = state["feedback"] or Feedback(trace_id=trace.trace_id, doc_id=trace.doc_id)
        if diagnosis is not None:
            feedback.diagnosis_step = diagnosis.root_cause_step
            feedback.diagnosis_category = diagnosis.category
            if not cached:
                feedback.analysis_seconds = round(elapsed, 2)
        save_feedback(feedback)

        state.update(
            trace=load_trace(trace.trace_id),
            diagnosis=diagnosis or state["diagnosis"],
            feedback=feedback,
        )
        if diagnosis is not None:
            if not step_dd.value:
                choose(step_dd, diagnosis.root_cause_step)
            if not category_dd.value:
                choose(category_dd, diagnosis.category)
            if diagnosis.root_cause_step:
                say(f"Diagnosis ready in {elapsed:.1f}s. Confirm it or change the step and category below.", "ok")
            else:
                say("The judge found no defect. If you disagree, set the failing step and category yourself.", "warn")
        refresh_view()

    def on_load(_: Any) -> None:
        trace, step = state["trace"], step_dd.value
        span = get_span(trace, step) if trace is not None and step else None
        if span is None or not span.output:
            say("Select a step that has an output first.", "warn")
            return
        data = {key: value for key, value in span.output.items() if key not in HIDDEN_FIELDS}
        correction.value = json.dumps(data, indent=2, ensure_ascii=False)
        say("Loaded. Edit only what should change, then save.", "info")

    def on_save(_: Any) -> None:
        trace = state["trace"]
        if trace is None:
            say("Pick a trace first.", "warn")
            return
        step, category = step_dd.value, category_dd.value
        if not step or not category:
            say("Choose a failing step and a category before saving.", "warn")
            return

        corrected = None
        text = correction.value.strip()
        if text:
            try:
                corrected = json.loads(text)
            except ValueError as exc:
                say(f"The correction is not valid JSON, {exc}", "error")
                return
            if not isinstance(corrected, dict):
                say("The correction must be a JSON object.", "error")
                return
            if step == "classification" and "doc_type" in corrected and corrected["doc_type"] not in get_args(DocType):
                say(f"doc_type must be one of {list(get_args(DocType))}.", "error")
                return

        diagnosis = state["diagnosis"]
        agreed = diagnosis is not None and diagnosis.root_cause_step == step and diagnosis.category == category
        feedback = state["feedback"] or Feedback(trace_id=trace.trace_id, doc_id=trace.doc_id)
        feedback.status = "confirmed" if agreed else "overridden"
        feedback.reviewed_at = now_iso()
        feedback.failing_step = step
        feedback.category = category
        feedback.corrected_output = corrected
        feedback.note = note.value.strip()
        if diagnosis is not None:
            feedback.diagnosis_step = diagnosis.root_cause_step
            feedback.diagnosis_category = diagnosis.category
        save_feedback(feedback)

        state["feedback"] = feedback
        refresh_view()

        summary = f"Saved as {feedback.status}."
        level = "ok"
        make_id = globals().get("case_id_for")
        find_case = globals().get("case_path")
        if make_id is not None and find_case is not None:
            case_id = make_id(trace.trace_id)
            if find_case(case_id).exists():
                summary += f" Eval case {case_id} saved."
                problems = case_issues(load_case(case_id))
                if problems:
                    summary += " Check before relying on it: " + "; ".join(problems)
                    level = "warn"
        say(summary, level)

    trace_dd.observe(on_pick, names="value")
    refresh_btn.on_click(on_refresh)
    flag_btn.on_click(on_flag)
    load_btn.on_click(on_load)
    save_btn.on_click(on_save)

    entries = options()
    if not entries:
        say("No traces found. Run the pipeline first.", "warn")
    trace_dd.options = entries

    ui = widgets.VBox(
        [
            widgets.HBox([trace_dd, refresh_btn]),
            view,
            flag_btn,
            message,
            widgets.HTML("<b>Review</b>"),
            widgets.HBox([step_dd, category_dd]),
            load_btn,
            correction,
            note,
            save_btn,
        ]
    )
    display(ui)
    return ui
