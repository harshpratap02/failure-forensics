import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st
import streamlit.components.v1 as components

from forensics.loader import load

st.set_page_config(page_title="Failure Forensics", layout="wide")


@st.cache_resource(show_spinner="Loading the saved workspace")
def namespace():
    return load()


ns = namespace()
st.title("Failure forensics for AI pipelines")
st.caption("Reads the saved traces in workspace/. It makes no model calls and needs no API key.")

explorer, results, cases = st.tabs(["Trace explorer", "Results", "Eval cases"])

with explorer:
    left, middle, right = st.columns(3)
    batch = left.selectbox("Document set", ["demo50", "variants"])
    version = middle.selectbox("Pipeline version", ["v1", "v2"])
    traces = sorted(ns["batch_traces"](batch, version), key=lambda t: t.doc_id)
    labels = {t.doc_id + "  [" + str(t.metadata.get("oracle", {}).get("verdict", "?")) + "]": t for t in traces}
    if not traces:
        st.warning("No traces for this selection.")
    else:
        choice = right.selectbox("Trace", list(labels))
        trace = labels[choice]
        found = ns["hard_findings"](trace)
        if found:
            diagnosis = ns["rules_diagnosis"](trace, found)
            origin = "deterministic rule layer"
        else:
            diagnosis = ns["load_diagnosis"](trace.trace_id)
            origin = "saved diagnosis"
        if diagnosis is None:
            st.info("No rule finding and no saved diagnosis for this trace.")
        else:
            st.caption("Diagnosis source: " + origin)
        components.html(ns["render_trace"](trace, diagnosis), height=1100, scrolling=True)

with results:
    st.subheader("Failures by document set and version")
    st.dataframe(ns["headline"](), hide_index=True)
    st.subheader("What flagged the v1 failures (generated set)")
    st.dataframe(ns["failure_catch_table"]("demo50", "v1"), hide_index=True)
    st.subheader("Repeated regression runs")
    st.dataframe(ns["reliability_summary"]("2026-11-24"), hide_index=True)
    metrics_file = Path(__file__).resolve().parent.parent / "results" / "metrics.json"
    if metrics_file.exists():
        with st.expander("results/metrics.json"):
            st.json(json.loads(metrics_file.read_text(encoding="utf-8")))
    st.caption("The generated set was built to target the weak spots of v1, so its failure rate is not a real-world rate.")

with cases:
    st.dataframe(ns["eval_table"](), hide_index=True)
