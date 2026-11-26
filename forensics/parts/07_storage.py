from contextlib import closing

import pandas as pd

DB_PATH = Path(os.environ.get("FORENSICS_INDEX", str(PROJECT_DIR / "trace_index.db")))

INDEX_SCHEMA = """
CREATE TABLE IF NOT EXISTS traces (
    trace_id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    status TEXT NOT NULL,
    final_score REAL,
    min_confidence INTEGER,
    warning_count INTEGER,
    total_tokens INTEGER,
    duration_s REAL
)
"""


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute(INDEX_SCHEMA)
    return conn


def trace_path(trace_id: str) -> Path:
    return TRACES_DIR / f"{trace_id}.json"


def index_trace(trace: Trace) -> None:
    row = (
        trace.trace_id,
        trace.doc_id,
        trace.started_at,
        trace.status,
        trace.final_score,
        trace.min_confidence(),
        trace.warning_count(),
        trace.total_tokens(),
        trace.duration_s,
    )
    with closing(get_db()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO traces VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", row)


def save_trace(trace: Trace) -> None:
    trace_path(trace.trace_id).write_text(trace.model_dump_json(indent=2), encoding="utf-8")
    index_trace(trace)


def load_trace(trace_id: str) -> Trace:
    return Trace.model_validate_json(trace_path(trace_id).read_text(encoding="utf-8"))


def rebuild_index() -> int:
    DB_PATH.unlink(missing_ok=True)
    count = 0
    for path in sorted(TRACES_DIR.glob("*.json")):
        index_trace(Trace.model_validate_json(path.read_text(encoding="utf-8")))
        count += 1
    return count


def list_traces(status: Optional[str] = None) -> pd.DataFrame:
    query = "SELECT * FROM traces"
    params: tuple = ()
    if status:
        query += " WHERE status = ?"
        params = (status,)
    query += " ORDER BY timestamp"
    with closing(get_db()) as conn:
        return pd.read_sql_query(query, conn, params=params)


print("Traces re-indexed from Drive:", rebuild_index())
