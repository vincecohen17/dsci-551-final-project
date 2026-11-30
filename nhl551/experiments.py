"""Physical-design and query-processing experiments.

Each experiment crosses: queries x designs x parameter sets x optimizer hints.
  design  = which candidate indexes are visible, plus optional session settings
  params  = workload conditions (e.g. a selective vs. an unselective predicate)
  hint    = optimizer hint text (forcing a join order or taking away indexes)

For every combination run_variant() records the tabular EXPLAIN, EXPLAIN FORMAT=TREE,
EXPLAIN ANALYZE, server time, client time (median of N warm runs) and the session
counters (Handler_read_*, Sort_merge_passes, tmp tables) caused by one execution.
"""
import statistics

from nhl551 import db
from nhl551.queries import QUERIES

DEFAULT = {"default": {}}
NO_HINT = {"optimizer": ""}

EXPERIMENTS = [
    # ---------------------------------------------------------------- Member B
    {
        "id": "E1", "owner": "B", "queries": ["Q1"],
        "title": "Q1 game timeline: clustered PK range + filesort vs. index-provided order",
        "designs": {"pk_only": [], "game_sort": ["idx_pe_game_sort"]},
        "params": DEFAULT, "hints": NO_HINT,
        "look_for": "pk_only: ref on PRIMARY, then 'Using filesort' on ~330 rows (internal sort). "
                    "game_sort: 'Backward index scan', no filesort, reads stop after 50 rows "
                    "(compare Handler_read_prev/next).",
    },
    {
        "id": "E2", "owner": "B", "queries": ["Q2"],
        "title": "Q2 late goals: single-column vs. composite indexes, column order, selectivity",
        "designs": {
            "none": [],
            "type": ["idx_pe_type"],
            "period": ["idx_pe_period"],
            "type_period_time": ["idx_pe_type_period_time"],
            "period_time_type": ["idx_pe_period_time_type"],
        },
        "params": {
            "goal (selective)": {"event_type": "goal", "min_time_s": 1080},
            "faceoff (unselective)": {"event_type": "faceoff", "min_time_s": 1080},
        },
        "hints": NO_HINT,
        "look_for": "none/period: full scan (type ALL) + filesort. type: ref, still filesort, "
                    "and for faceoff the optimizer may prefer a full scan. type_period_time: "
                    "range on time after two equalities, rows come out in index order "
                    "(Backward index scan, no filesort). period_time_type: only period+time "
                    "can seek; type is checked by ICP ('Using index condition').",
    },
    {
        "id": "E3", "owner": "B", "queries": ["Q3"],
        "title": "Q3 shot box: two range predicates on a composite B+ tree index",
        "designs": {
            "none": [],
            "xy": ["idx_pe_xy"],
            "yx": ["idx_pe_yx"],
            "type_xy": ["idx_pe_type_xy"],
        },
        "params": {
            "inner slot": {"event_type": "shot-on-goal", "x_min": 69, "x_max": 89, "y_min": -22, "y_max": 22},
            "whole offensive zone": {"event_type": "shot-on-goal", "x_min": 25, "x_max": 100, "y_min": -42, "y_max": 42},
        },
        "hints": NO_HINT,
        "look_for": "xy: key_len covers only x_coord, y is filtered by ICP; every event type in the "
                    "x range is read. yx: same story with y. type_xy: equality then x range, far "
                    "fewer rows. Wide box: optimizer may drop the index for a full scan.",
    },
    {
        "id": "E4", "owner": "B", "queries": ["Q4", "Q4_UNION"],
        "title": "Q4 OR across two columns: index merge vs. UNION ALL rewrite",
        "designs": {"fk_single": [], "composite_date": ["idx_g_home_date", "idx_g_away_date"]},
        "params": {
            "two seasons": {"team_id": 10, "date_from": "2023-10-01", "date_to": "2025-06-30"},
            "one month": {"team_id": 10, "date_from": "2025-01-01", "date_to": "2025-01-31"},
        },
        "hints": NO_HINT,
        "look_for": "Q4 with the FK indexes: 'index_merge' + 'Using union(...)' then filesort, "
                    "or a full scan (game has only ~2,800 rows). UNION ALL: each branch is a "
                    "ref/range on its own index. Small table: talk about the plan, not the ms.",
    },
    {
        "id": "E5", "owner": "B", "queries": ["Q5"],
        "title": "Q5 name search: prefix LIKE vs. leading wildcard",
        "designs": {"none": [], "name": ["idx_p_name"]},
        "params": {
            "'Mc%' (prefix)": {"pattern": "Mc%"},
            "'S%' (wide prefix)": {"pattern": "S%"},
            "'%son%' (leading wildcard)": {"pattern": "%son%"},
        },
        "hints": NO_HINT,
        "look_for": "prefix: range on idx_p_name and no filesort (index order = ORDER BY). "
                    "leading wildcard: the B+ tree cannot seek, so full scan + filesort.",
    },
    # ---------------------------------------------------------------- Member C
    {
        "id": "E6", "owner": "C", "queries": ["Q6"],
        "title": "Q6 four-table join: join order, nested-loop vs. hash join, relation size",
        "designs": {
            "fk_only": [],
            "type_owner": ["idx_pe_type_owner"],
            "type_owner+role_player": ["idx_pe_type_owner", "idx_ep_role_player"],
        },
        "params": {
            "one season": {"team_id": 10, "season_from": 20242025, "season_to": 20242025},
            "two seasons": {"team_id": 10, "season_from": 20232024, "season_to": 20242025},
        },
        "hints": {
            "optimizer": "",
            "forced join order p>ep>pe>g": "JOIN_ORDER(p, ep, pe, g)",
            "no index pe/ep (hash join)": "NO_INDEX(pe) NO_INDEX(ep)",
        },
        "look_for": "Optimizer: nested-loop joins with eq_ref/ref lookups on PKs, driving from "
                    "the most selective table (watch it switch to play_event once type_owner is "
                    "visible). Forced order: starts from every player, many more lookups. "
                    "NO_INDEX: 'Inner hash join' in the TREE plan, full scans of 900K+1.5M rows.",
    },
    {
        "id": "E7", "owner": "C", "queries": ["Q7"],
        "title": "Q7 grouping ~600 (team, month) groups: temporary table and sort",
        "designs": {"fk_only": [], "type_owner (covering)": ["idx_pe_type_owner"]},
        "params": {"default": {"season": 20242025}},
        "hints": NO_HINT,
        "look_for": "'Using temporary; Using filesort': GROUP BY aggregates in an internal temp "
                    "table, then the small result is sorted. With the covering index the "
                    "play_event side shows 'Using index' (game_id rides along as PK suffix).",
    },
    {
        "id": "E8", "owner": "C", "queries": ["Q13", "Q13_TOP"],
        "title": "External merge sort: sort_buffer_size vs. Sort_merge_passes; LIMIT -> top-N",
        "designs": {
            "sort_buffer 32KB": {"session": ["SET SESSION sort_buffer_size = 32768"]},
            "sort_buffer 256KB (default)": {"session": ["SET SESSION sort_buffer_size = 262144"]},
            "sort_buffer 2MB": {"session": ["SET SESSION sort_buffer_size = 2097152"]},
            "sort_buffer 64MB": {"session": ["SET SESSION sort_buffer_size = 67108864"]},
        },
        "params": DEFAULT, "hints": NO_HINT, "reps": 3,
        "look_for": "ORDER BY a computed distance cannot use any index, so MySQL always sorts. "
                    "Sorting ~250K+ rows: small buffers -> many sorted runs merged from disk "
                    "(Sort_merge_passes > 0), passes shrink as the buffer grows, 0 when it fits. "
                    "Q13_TOP (LIMIT 100) uses a priority queue: 0 merge passes at any size. "
                    "Compare server_ms (EXPLAIN ANALYZE); client time includes row transfer.",
    },
    {
        "id": "E9", "owner": "C", "queries": ["Q8"],
        "title": "Q8 traded players: covering index on the roster bridge",
        "designs": {"fk_only": [], "player_team (covering)": ["idx_gr_player_team"]},
        "params": {"default": {"season": 20242025}}, "hints": NO_HINT,
        "look_for": "With the covering index game_roster shows 'Using index': player_id, team_id "
                    "and game_id (PK suffix) are all in the index, no clustered-row reads.",
    },
    {
        "id": "E10", "owner": "C", "queries": ["Q9"],
        "title": "Q9 shooting percentage: full scan vs. range vs. covering index",
        "designs": {"none": [], "type": ["idx_pe_type"], "covering": ["idx_pe_shot_cover"]},
        "params": {"default": {"min_shots": 200}}, "hints": NO_HINT,
        "look_for": "type: range on ~30% of events plus a clustered-row lookup each (may lose to a "
                    "full scan). covering: 'Using index', no table rows touched. Then the "
                    "GROUP BY temp table and filesort.",
    },
    {
        "id": "E11", "owner": "C", "queries": ["Q10"],
        "title": "Q10 self-join on the 1.5M-row event_player",
        "designs": {"fk_only": [], "role_player": ["idx_ep_role_player"]},
        "params": {"default": {"top_n": 20}},
        "hints": {"optimizer": "", "no index on a (hash join)": "NO_INDEX(a)"},
        "look_for": "Optimizer: scorers found by scan or by (role, player_id) range, partner rows "
                    "via the PK prefix (game_id, event_id) -> nested loop with ref lookups. "
                    "NO_INDEX(a): 'Inner hash join', build on one side, probe with the other.",
    },
    # ---------------------------------------------------------------- Member A
    {
        "id": "E12", "owner": "A", "queries": ["Q12"],
        "title": "Q12 open notes: selective status filter on the application table",
        "designs": {"fk_only": [], "status": ["idx_vn_status"]},
        "params": {"default": {"top_n": 25}}, "hints": NO_HINT,
        "look_for": "~10% of seeded notes are open. With idx_vn_status the plan starts from the "
                    "open notes (ref) then eq_ref into play_event and game; sort on game_date.",
    },
    {
        "id": "E13", "owner": "A", "queries": ["Q1", "Q1_SK"],
        "title": "Clustering: composite (game_id, event_id) PK vs. surrogate AUTO_INCREMENT key",
        "designs": {"as built": []},
        "params": {"default": {"game_id": 2024020001}}, "hints": NO_HINT,
        "setup": "surrogate",
        "look_for": "Both filesort ~330 rows. Q1 reads one contiguous PK range. Q1_SK finds the "
                    "game through the secondary unique index, then does one clustered-index "
                    "lookup per row, spread over many pages. Also compare index sizes "
                    "(results/index_sizes.csv): secondary indexes on play_event carry 8 bytes "
                    "of PK (two INTs) vs. 4 on play_event_sk.",
    },
]

EXPERIMENTS_BY_ID = {e["id"]: e for e in EXPERIMENTS}


def normalize_design(design):
    if isinstance(design, dict):
        return {"visible": list(design.get("visible", [])), "session": list(design.get("session", []))}
    return {"visible": list(design), "session": []}


def run_variant(conn, exp_id, qid, design_label, design, params_label, params,
                hint_label, hint, reps=5, analyze_runs=1):
    """Apply one design, run one query once per measurement type, return a result dict."""
    q = QUERIES[qid]
    p = dict(q["params"])
    p.update(params or {})
    sql = db.prepare_sql(q["sql"], hint)
    res = {
        "experiment": exp_id, "query": qid, "design": design_label, "params": params_label,
        "hint": hint_label, "rows": None, "median_ms": None, "min_ms": None, "server_ms": None,
        "plan": "", "explain": [], "tree": "", "analyze": "", "counters": {}, "error": "",
        "sql": db.render_sql(q["sql"], p, hint),
    }
    try:
        db.apply_design(conn, normalize_design(design))
        res["explain"] = db.explain_rows(conn, sql, p)
        res["plan"] = db.compact_plan(res["explain"])
        try:
            res["tree"] = db.explain_tree(conn, sql, p)
        except Exception as e:  # noqa: BLE001
            res["tree"] = f"(EXPLAIN FORMAT=TREE failed: {e})"
        times, nrows = db.timed_runs(conn, sql, p, reps=reps, warmup=1)
        res["rows"] = nrows
        res["median_ms"] = round(statistics.median(times), 2)
        res["min_ms"] = round(min(times), 2)
        res["counters"] = db.measured_counters(conn, sql, p)
        try:
            server_times = []
            for _ in range(max(1, analyze_runs)):
                res["analyze"] = db.explain_analyze(conn, sql, p)
                server_times.append(db.server_ms_from_analyze(res["analyze"]))
            server_times = [t for t in server_times if t is not None]
            res["server_ms"] = round(statistics.median(server_times), 3) if server_times else None
        except Exception as e:  # noqa: BLE001
            res["analyze"] = f"(EXPLAIN ANALYZE failed: {e})"
    except Exception as e:  # noqa: BLE001
        res["error"] = f"{type(e).__name__}: {e}"
    finally:
        try:
            for stmt in db.SESSION_RESET:
                db.execute(conn, stmt)
        except Exception:  # noqa: BLE001
            pass
    return res


def iter_variants(exp):
    for qid in exp["queries"]:
        for d_label, design in exp["designs"].items():
            for p_label, params in exp["params"].items():
                for h_label, hint in exp["hints"].items():
                    yield qid, d_label, design, p_label, params, h_label, hint
