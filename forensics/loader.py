import ast
import contextlib
import io
import os
import sys
import types
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PARTS_DIR = PACKAGE_DIR / "parts"
REPO_ROOT = PACKAGE_DIR.parent
MODULE_NAME = "forensics.namespace"
SKIP_ASSIGNS = {"baseline", "scored"}
STRONG_JUDGES = ["gemini-3.8-flash", "gemini-3.6-flash"]

REQUIRED = [
    "call_llm", "run_pipeline", "run_traced", "load_trace", "list_traces", "batch_traces",
    "analyze_trace", "hard_findings", "run_oracle", "render_trace", "load_diagnosis",
    "run_regression", "regression_runs", "reliability_summary", "headline", "PROMPT_SETS",
]

_module = None
_warnings = []


def home_dir():
    return Path(os.environ.get("FORENSICS_HOME", REPO_ROOT / "workspace")).resolve()


def _seed(namespace):
    import json
    import re
    import sqlite3
    import time
    import uuid

    home = home_dir()
    namespace.update(
        {
            "os": os,
            "json": json,
            "re": re,
            "sqlite3": sqlite3,
            "time": time,
            "uuid": uuid,
            "Path": Path,
            "PROJECT_DIR": home,
            "TRACES_DIR": home / "traces",
            "DATA_DIR": home / "data",
            "EVAL_DIR": home / "eval",
            "KEEP_DIR": PARTS_DIR,
            "GEMINI_API_KEY": os.environ.get("GEMINI_API_KEY") or "not-set",
            "MODEL": os.environ.get("FORENSICS_MODEL", "gemini-3.5-flash-lite"),
            "BASE_URL": os.environ.get("FORENSICS_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"),
            "MIN_SECONDS_BETWEEN_CALLS": float(os.environ.get("FORENSICS_MIN_GAP", "6.0")),
        }
    )
    for key in ("TRACES_DIR", "DATA_DIR", "EVAL_DIR"):
        namespace[key].mkdir(parents=True, exist_ok=True)


def _wanted(node):
    if isinstance(node, ast.Expr):
        call = node.value
        return isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "mkdir"
    if isinstance(node, ast.Assign):
        names = {target.id for target in node.targets if isinstance(target, ast.Name)}
        return not (names & SKIP_ASSIGNS)
    return True


def _run_part(path, namespace):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        if not _wanted(node):
            continue
        code = compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec")
        try:
            exec(code, namespace)
        except Exception as exc:
            _warnings.append(f"{path.name} line {node.lineno}: {type(exc).__name__}: {exc}")


def load(verbose=False, reload=False):
    global _module
    if _module is not None and not reload:
        return _module.__dict__
    module = types.ModuleType(MODULE_NAME)
    sys.modules[MODULE_NAME] = module
    namespace = module.__dict__
    _warnings.clear()
    _seed(namespace)
    target = sys.stdout if verbose else io.StringIO()
    with contextlib.redirect_stdout(target):
        for path in sorted(PARTS_DIR.glob("*.py")):
            _run_part(path, namespace)
        try:
            namespace["rebuild_index"]()
        except Exception as exc:
            _warnings.append(f"rebuild_index: {type(exc).__name__}: {exc}")
    judges = namespace.get("JUDGE_MODELS")
    if judges is not None:
        judges[:] = STRONG_JUDGES
    _module = module
    return namespace


def verify(namespace=None):
    namespace = namespace or load()
    problems = list(_warnings)
    for name in REQUIRED:
        if name not in namespace:
            problems.append(f"missing name: {name}")
    for name in ("extract", "classify", "summarize"):
        if not hasattr(namespace.get(name), "_forensics_original"):
            problems.append(f"{name} is not wrapped for tracing")
    return problems
