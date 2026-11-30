"""MySQL helpers shared by the pipeline, the experiment runner and the Streamlit app.

Convention: SQL text uses pymysql named parameters, %(name)s, and a literal percent sign
is written %%. Every execute call passes a dict (possibly empty) so that convention holds.
"""
import re
import time

from nhl551 import config
from nhl551.indexes import CANDIDATE_INDEXES, create_sql, visibility_sql

# Session counters captured around each measured run.
COUNTERS = [
    "Handler_read_first", "Handler_read_key", "Handler_read_last", "Handler_read_next",
    "Handler_read_prev", "Handler_read_rnd", "Handler_read_rnd_next",
    "Sort_merge_passes", "Sort_rows", "Sort_range", "Sort_scan",
    "Created_tmp_tables", "Created_tmp_disk_tables",
]


def get_conn(use_db: bool = True):
    import pymysql
    import pymysql.cursors

    return pymysql.connect(
        host=config.MYSQL_HOST,
        port=config.MYSQL_PORT,
        user=config.MYSQL_USER,
        password=config.MYSQL_PASSWORD,
        database=config.MYSQL_DB if use_db else None,
        charset="utf8mb4",
        autocommit=True,
        local_infile=True,
        cursorclass=pymysql.cursors.DictCursor,
    )


def execute(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params or {})
        return cur.rowcount


def fetch_all(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params or {})
        return list(cur.fetchall())


def fetch_df(conn, sql, params=None):
    import pandas as pd

    with conn.cursor() as cur:
        cur.execute(sql, params or {})
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description] if cur.description else []
    return pd.DataFrame(list(rows), columns=cols)


def run_sql_file(conn, path):
    """Run a .sql file statement by statement (no procedures, no ';' inside comments)."""
    text = "\n".join(line for line in open(path, encoding="utf-8").read().splitlines()
                     if not line.strip().startswith("--"))
    for stmt in re.split(r";\s*(?:\n|$)", text):
        if stmt.strip():
            with conn.cursor() as cur:
                cur.execute(stmt)  # no params: '%' is not special here
                if cur.description:
                    cur.fetchall()


# ---------- SQL text helpers ----------

def prepare_sql(sql: str, hint: str = "") -> str:
    """Insert an optimizer hint at the /*HINT*/ placeholder right after SELECT."""
    return sql.replace("/*HINT*/", f"/*+ {hint} */" if hint else "")


def _literal(v):
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, (int, float)):
        return str(v)
    return "'" + str(v).replace("\\", "\\\\").replace("'", "''") + "'"


def render_sql(sql: str, params=None, hint: str = "") -> str:
    """Readable SQL with literal values, for sql/queries.sql and the report."""
    return prepare_sql(sql, hint) % {k: _literal(v) for k, v in (params or {}).items()}


# ---------- plans ----------

def explain_rows(conn, sql, params=None):
    return fetch_all(conn, "EXPLAIN FORMAT=TRADITIONAL " + sql, params)  # MySQL 9 defaults to TREE


def explain_tree(conn, sql, params=None):
    rows = fetch_all(conn, "EXPLAIN FORMAT=TREE " + sql, params)
    return "\n".join(str(list(r.values())[0]) for r in rows)


def explain_analyze(conn, sql, params=None):
    rows = fetch_all(conn, "EXPLAIN ANALYZE " + sql, params)
    return "\n".join(str(list(r.values())[0]) for r in rows)


_ACTUAL = re.compile(r"actual time=([\d.]+)\.\.([\d.]+)")


def server_ms_from_analyze(text: str):
    """Total server-side time = end time of the top iterator in EXPLAIN ANALYZE."""
    m = _ACTUAL.search(text or "")
    return float(m.group(2)) if m else None


def compact_plan(rows) -> str:
    parts = []
    for r in rows:
        extra = r.get("Extra") or ""
        parts.append(f"{r.get('table')}:{r.get('type')}/{r.get('key') or '-'}"
                     f"/rows={r.get('rows')}" + (f"/{extra}" if extra else ""))
    return " | ".join(parts)


# ---------- counters and timing ----------

def session_counters(conn):
    names = ", ".join(f"'{c}'" for c in COUNTERS)
    rows = fetch_all(conn, f"SHOW SESSION STATUS WHERE Variable_name IN ({names})")
    return {r["Variable_name"]: int(r["Value"]) for r in rows}


_overhead = {}


def _status_overhead(conn):
    key = id(conn)
    if key not in _overhead:
        a = session_counters(conn)
        b = session_counters(conn)
        _overhead[key] = {k: b[k] - a[k] for k in a}
    return _overhead[key]


def measured_counters(conn, sql, params=None):
    """Counter deltas caused by one execution of the query (SHOW STATUS cost removed)."""
    over = _status_overhead(conn)
    before = session_counters(conn)
    fetch_all(conn, sql, params)
    after = session_counters(conn)
    return {k: max(0, after[k] - before[k] - over.get(k, 0)) for k in before}


def timed_runs(conn, sql, params=None, reps=5, warmup=1):
    """Client-side wall time (ms) of execute + fetch. Warm-up runs fill the buffer pool."""
    for _ in range(warmup):
        fetch_all(conn, sql, params)
    times, nrows = [], 0
    for _ in range(reps):
        t0 = time.perf_counter()
        rows = fetch_all(conn, sql, params)
        times.append((time.perf_counter() - t0) * 1000)
        nrows = len(rows)
    return times, nrows


# ---------- physical design control ----------

def index_visibility(conn):
    rows = fetch_all(conn, """
        SELECT TABLE_NAME AS table_name, INDEX_NAME AS index_name, IS_VISIBLE AS is_visible,
               GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) AS columns
        FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE()
        GROUP BY TABLE_NAME, INDEX_NAME, IS_VISIBLE
        ORDER BY TABLE_NAME, INDEX_NAME""")
    return rows


def ensure_candidate_indexes(conn, verbose=True):
    existing = {(r["table_name"], r["index_name"]) for r in index_visibility(conn)}
    tables = {r["TABLE_NAME"] for r in fetch_all(
        conn, "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()")}
    for name, (table, cols, _) in CANDIDATE_INDEXES.items():
        if table in tables and (table, name) not in existing:
            if verbose:
                print(f"  creating {name} ON {table} ({cols}) INVISIBLE")
            execute(conn, create_sql(name))


def set_visible_indexes(conn, visible_names):
    """Make exactly `visible_names` visible among the candidate indexes."""
    want = set(visible_names)
    unknown = want - set(CANDIDATE_INDEXES)
    if unknown:
        raise ValueError(f"unknown candidate index: {sorted(unknown)}")
    current = {r["index_name"]: (r["is_visible"] == "YES") for r in index_visibility(conn)}
    for name in CANDIDATE_INDEXES:
        if name not in current:
            continue  # table not built (e.g. video_note empty schema) -> skip
        should = name in want
        if current[name] != should:
            execute(conn, visibility_sql(name, should))


SESSION_RESET = ["SET SESSION sort_buffer_size = DEFAULT"]


def apply_design(conn, design):
    """design = {'visible': [...], 'session': [...]} (see experiments.normalize_design)."""
    for stmt in SESSION_RESET:
        execute(conn, stmt)
    set_visible_indexes(conn, design.get("visible", []))
    for stmt in design.get("session", []):
        execute(conn, stmt)
