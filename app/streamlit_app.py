"""Streamlit interface. Every result comes from the live database.

    streamlit run app/streamlit_app.py

Tabs:
  Database     row counts, size, schema, validation
  Queries      the workload Q1-Q10 with inputs, results, and the execution plan
  Index lab    switch physical designs live and compare plans, timings and counters
  Video notes  Q11 insert/update and Q12
  MongoDB      document view and MySQL vs. Mongo timings
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from nhl551 import config, db  # noqa: E402
from nhl551.experiments import EXPERIMENTS_BY_ID, iter_variants, run_variant  # noqa: E402
from nhl551.indexes import CANDIDATE_INDEXES, FINAL_DESIGN  # noqa: E402
from nhl551.queries import QUERIES, WORKLOAD_IDS  # noqa: E402

st.set_page_config(page_title="NHL Play-by-Play DB · DSCI 551", layout="wide")


# ---------------------------------------------------------------- connection + lookups
@st.cache_resource
def _conn():
    return db.get_conn()


def conn():
    c = _conn()
    try:
        c.ping()
    except Exception:  # noqa: BLE001 - connection dropped: open a fresh one
        _conn.clear()
        c = _conn()
    return c


@st.cache_data(ttl=600)
def teams():
    return db.fetch_df(conn(), "SELECT team_id, abbrev, team_name FROM team ORDER BY abbrev")


@st.cache_data(ttl=600)
def seasons():
    return [int(r["season"]) for r in db.fetch_all(conn(), "SELECT DISTINCT season FROM game ORDER BY season DESC")]


@st.cache_data(ttl=600)
def event_types():
    return [r["type_desc_key"] for r in db.fetch_all(
        conn(), "SELECT type_desc_key FROM play_event GROUP BY type_desc_key ORDER BY COUNT(*) DESC")]


@st.cache_data(ttl=600)
def team_games(team_id):
    return db.fetch_df(conn(), """
        SELECT g.game_id, g.game_date, h.abbrev AS home, a.abbrev AS away, g.home_score, g.away_score
        FROM game g JOIN team h ON h.team_id = g.home_team_id JOIN team a ON a.team_id = g.away_team_id
        WHERE g.home_team_id = %(t)s OR g.away_team_id = %(t)s
        ORDER BY g.game_date DESC""", {"t": team_id})


def season_label(s):
    s = int(s)
    return f"{s // 10000}-{str(s % 10000)[2:]}"


def team_picker(label, default, key):
    df = teams()
    ids = df.team_id.tolist()
    labels = dict(zip(df.team_id, df.abbrev + " · " + df.team_name))
    return st.selectbox(label, ids, index=ids.index(default) if default in ids else 0,
                        format_func=lambda v: labels.get(v, str(v)), key=key)


def game_picker(key, default_team=10):
    c1, c2 = st.columns([1, 2])
    with c1:
        t = team_picker("Team", default_team, key=f"{key}_team")
    g = team_games(t)
    with c2:
        gid = st.selectbox("Game", g.game_id.tolist(), key=f"{key}_game",
                           format_func=lambda v: (lambda r: f"{r.game_date}  {r.away} {r.away_score} @ "
                                                            f"{r.home} {r.home_score}  ({v})")(
                               g[g.game_id == v].iloc[0]))
    return int(gid)


def param_inputs(qid, key):
    """Build an input widget for each parameter of a query, prefilled with its default."""
    q = QUERIES[qid]
    params = {}
    if "game_id" in q["params"]:
        params["game_id"] = game_picker(f"{key}_{qid}")
    cols = st.columns(4)
    i = 0
    for name, default in q["params"].items():
        if name == "game_id":
            continue
        with cols[i % 4]:
            k = f"{key}_{qid}_{name}"
            if name == "team_id":
                params[name] = team_picker("Team", default, k)
            elif name.startswith("season"):
                opts = seasons()
                params[name] = st.selectbox(name.replace("_", " "), opts, key=k, format_func=season_label,
                                            index=opts.index(default) if default in opts else 0)
            elif name == "event_type":
                opts = event_types()
                params[name] = st.selectbox("Event type", opts, key=k,
                                            index=opts.index(default) if default in opts else 0)
            elif name.startswith("date"):
                params[name] = st.date_input(name.replace("_", " "), pd.to_datetime(default), key=k).isoformat()
            elif isinstance(default, int):
                params[name] = int(st.number_input(name.replace("_", " "), value=default, step=1, key=k))
            else:
                params[name] = st.text_input(name.replace("_", " "), value=str(default), key=k)
        i += 1
    return params


def show_plan(sql, params, key):
    with st.expander("Execution plan (EXPLAIN / FORMAT=TREE / ANALYZE)"):
        try:
            st.dataframe(pd.DataFrame(db.explain_rows(conn(), sql, params)), width="stretch")
            st.code(db.explain_tree(conn(), sql, params), language="text")
            if st.button("Run EXPLAIN ANALYZE (executes the query)", key=f"{key}_analyze"):
                text = db.explain_analyze(conn(), sql, params)
                st.code(text, language="text")
                st.caption(f"server time: {db.server_ms_from_analyze(text)} ms")
        except Exception as e:  # noqa: BLE001
            st.error(e)


# ---------------------------------------------------------------- layout
st.title("NHL Play-by-Play Database")
st.caption("DSCI 551 · Fall 2026 · MySQL physical design and query processing, with a MongoDB comparison")

try:
    conn()
except Exception as e:  # noqa: BLE001
    st.error(f"Cannot connect to MySQL at {config.MYSQL_HOST}:{config.MYSQL_PORT}/{config.MYSQL_DB}: {e}")
    st.stop()

tab_db, tab_q, tab_lab, tab_notes, tab_mongo = st.tabs(
    ["Database", "Query workload", "Index lab", "Video notes", "MongoDB"])

# ---------------------------------------------------------------- Database
@st.cache_data(ttl=900)
def db_stats():
    tables = ["team", "player", "game", "game_roster", "play_event", "event_player", "video_note"]
    counts = db.fetch_df(conn(), " UNION ALL ".join(
        f"SELECT '{t}' AS table_name, COUNT(*) AS row_count FROM {t}" for t in tables))
    sizes = db.fetch_df(conn(), """
        SELECT TABLE_NAME AS table_name, ROUND(DATA_LENGTH / 1048576, 1) AS data_mb,
               ROUND(INDEX_LENGTH / 1048576, 1) AS index_mb
        FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()""")
    by_season = db.fetch_df(conn(), """
        SELECT season, IF(game_type = 2, 'regular', 'playoff') AS type, COUNT(*) AS games,
               SUM(last_period_type = 'OT') AS overtime, SUM(last_period_type = 'SO') AS shootout
        FROM game GROUP BY season, game_type ORDER BY season, game_type""")
    skew = db.fetch_df(conn(), """SELECT type_desc_key, COUNT(*) AS events FROM play_event
                                  GROUP BY type_desc_key ORDER BY events DESC""")
    return tables, counts.merge(sizes, on="table_name", how="left"), by_season, skew


with tab_db:
    tables, summary, by_season, skew = db_stats()
    c1, c2, c3 = st.columns(3)
    c1.metric("Total rows", f"{int(summary.row_count.sum()):,}")
    c2.metric("Data + indexes", f"{summary.data_mb.sum() + summary.index_mb.sum():,.0f} MB")
    c3.metric("Games", f"{int(summary.set_index('table_name').row_count['game']):,}")
    st.dataframe(summary, width="stretch", hide_index=True)
    st.caption("Cached for 15 minutes. Row counts include the seeded video notes.")

    st.subheader("Games by season")
    st.dataframe(by_season, hide_index=True)

    st.subheader("Event-type skew")
    st.bar_chart(skew.set_index("type_desc_key"))

    st.subheader("Schema")
    for t in tables:
        with st.expander(t):
            st.code(list(db.fetch_all(conn(), f"SHOW CREATE TABLE {t}")[0].values())[1], language="sql")

# ---------------------------------------------------------------- Query workload
with tab_q:
    qid = st.selectbox("Query", WORKLOAD_IDS,
                       format_func=lambda k: f"{k} · {QUERIES[k]['title']} (Member {QUERIES[k]['owner']})")
    q = QUERIES[qid]
    st.markdown(f"**Question:** {q['question']}")
    params = param_inputs(qid, "wk")
    sql = db.prepare_sql(q["sql"])
    with st.expander("SQL"):
        st.code(db.render_sql(q["sql"], params), language="sql")
    if st.button("Run query", type="primary", key="run_q"):
        times, _ = db.timed_runs(conn(), sql, params, reps=1, warmup=0)
        df = db.fetch_df(conn(), sql, params)
        st.caption(f"{len(df):,} rows · {times[0]:.1f} ms (client, includes fetch)")
        st.dataframe(df, width="stretch", hide_index=True)
        if qid == "Q3" and len(df):
            st.caption("Shot locations (owner attacks toward +x; net at x = 89)")
            st.scatter_chart(df, x="x_coord", y="y_coord")
        elif qid == "Q6" and len(df):
            st.bar_chart(df.assign(player=df.first_name + " " + df.last_name).set_index("player")["goals"])
        elif qid == "Q7" and len(df):
            st.line_chart(df.pivot_table(index="month", columns="team", values="goals"))
        elif qid == "Q9" and len(df):
            st.bar_chart(df[df.situation_code == "1551"].set_index("shot_type")["shooting_pct"])
            st.caption("5-on-5 (situation 1551) shooting % by shot type")
    show_plan(sql, params, "wk")

# ---------------------------------------------------------------- Index lab
with tab_lab:
    st.markdown("Switch the physical design live. Candidate indexes are INVISIBLE until a design "
                "makes them VISIBLE, so nothing is rebuilt. This changes the shared database.")
    exp_id = st.selectbox("Experiment", list(EXPERIMENTS_BY_ID),
                          format_func=lambda k: f"{k} · {EXPERIMENTS_BY_ID[k]['title']}")
    exp = EXPERIMENTS_BY_ID[exp_id]
    st.info(exp["look_for"])
    c1, c2, c3, c4 = st.columns(4)
    lab_q = c1.selectbox("Query", exp["queries"], key="lab_q")
    lab_d = c2.selectbox("Design", list(exp["designs"]), key="lab_d")
    lab_p = c3.selectbox("Workload condition", list(exp["params"]), key="lab_p")
    lab_h = c4.selectbox("Hint", list(exp["hints"]), key="lab_h")
    reps = st.slider("Timed runs", 1, 10, 3)

    b1, b2, b3 = st.columns(3)
    if b1.button("Apply design and run", type="primary"):
        if exp.get("setup") == "surrogate":
            from experiments.run_experiments import setup_surrogate
            setup_surrogate(conn())
        res = run_variant(conn(), exp_id, lab_q, lab_d, exp["designs"][lab_d], lab_p,
                          exp["params"][lab_p], lab_h, exp["hints"][lab_h], reps=reps)
        if res["error"]:
            st.error(res["error"])
        m1, m2, m3 = st.columns(3)
        m1.metric("Server time (EXPLAIN ANALYZE)", f"{res['server_ms']} ms")
        m2.metric("Client median", f"{res['median_ms']} ms")
        m3.metric("Rows", res["rows"])
        st.dataframe(pd.DataFrame(res["explain"]), width="stretch", hide_index=True)
        st.code(res["analyze"] or res["tree"], language="text")
        st.dataframe(pd.DataFrame([res["counters"]]), width="stretch", hide_index=True)
        with st.expander("SQL"):
            st.code(res["sql"], language="sql")
    if b2.button("Compare every design for this query"):
        if exp.get("setup") == "surrogate":
            from experiments.run_experiments import setup_surrogate
            setup_surrogate(conn())
        out = []
        for d_label, design in exp["designs"].items():
            r = run_variant(conn(), exp_id, lab_q, d_label, design, lab_p, exp["params"][lab_p],
                            lab_h, exp["hints"][lab_h], reps=reps)
            out.append({"design": d_label, "server_ms": r["server_ms"], "median_ms": r["median_ms"],
                        "rows": r["rows"], "plan": r["plan"] or r["error"],
                        "rnd_next": r["counters"].get("Handler_read_rnd_next"),
                        "read_key": r["counters"].get("Handler_read_key"),
                        "read_next": r["counters"].get("Handler_read_next"),
                        "read_prev": r["counters"].get("Handler_read_prev"),
                        "merge_passes": r["counters"].get("Sort_merge_passes")})
        df = pd.DataFrame(out)
        st.dataframe(df, width="stretch", hide_index=True)
        st.bar_chart(df.set_index("design")["server_ms"])
    if b3.button("Restore final design"):
        db.apply_design(conn(), {"visible": FINAL_DESIGN, "session": []})
        st.success("Final design restored")

    with st.expander("Current index visibility"):
        vis = pd.DataFrame(db.index_visibility(conn()))
        vis["candidate"] = vis.index_name.isin(CANDIDATE_INDEXES)
        st.dataframe(vis, width="stretch", hide_index=True)

# ---------------------------------------------------------------- Video notes
with tab_notes:
    st.subheader("Q11 · Record a video-review note")
    gid = game_picker("notes")
    goals = db.fetch_df(conn(), """
        SELECT pe.event_id, pe.period, pe.time_in_period_s, t.abbrev AS team, pe.type_desc_key
        FROM play_event pe LEFT JOIN team t ON t.team_id = pe.owner_team_id
        WHERE pe.game_id = %(g)s AND pe.type_desc_key IN ('goal', 'penalty', 'shot-on-goal')
        ORDER BY pe.sort_order""", {"g": gid})
    if len(goals):
        with st.form("note_form"):
            eid = st.selectbox("Play", goals.event_id.tolist(), format_func=lambda e: (
                lambda r: f"P{r.period} {r.time_in_period_s // 60}:{r.time_in_period_s % 60:02d}  "
                          f"{r.team} {r.type_desc_key} (event {e})")(goals[goals.event_id == e].iloc[0]))
            analyst = st.text_input("Analyst", "video_coach")
            note = st.text_area("Note", "Review the zone entry before this play")
            if st.form_submit_button("Save note (INSERT)"):
                db.execute(conn(), QUERIES["Q11_INSERT"]["sql"],
                           {"game_id": gid, "event_id": int(eid), "analyst": analyst, "note": note})
                st.success("Saved. It appears below if the play is a goal.")
    st.subheader("Q12 · Open notes on goals from the most recent games")
    q12 = db.prepare_sql(QUERIES["Q12"]["sql"])
    notes = db.fetch_df(conn(), q12, {"top_n": 25})
    st.dataframe(notes, width="stretch", hide_index=True)
    if len(notes):
        c1, c2 = st.columns([2, 1])
        nid = c1.selectbox("Note to mark reviewed", notes.note_id.tolist())
        if c2.button("Mark reviewed (UPDATE)"):
            db.execute(conn(), QUERIES["Q11_UPDATE"]["sql"], {"note_id": int(nid)})
            st.rerun()
    show_plan(q12, {"top_n": 25}, "q12")

# ---------------------------------------------------------------- MongoDB
with tab_mongo:
    try:
        from nhl551 import mongo_ops

        mdb = mongo_ops.get_db()
        n = mdb.games.estimated_document_count()
    except Exception as e:  # noqa: BLE001
        st.warning(f"MongoDB not available ({type(e).__name__}). Start it and run `python -m mongo.load_mongo`.")
        mdb, n = None, 0
    if mdb is not None and n:
        st.markdown(f"`games` collection: **{n:,} documents**, one per game of "
                    f"{season_label(config.MONGO_SEASON)}, roster and plays embedded.")
        doc_id = st.selectbox("Game document", [d["_id"] for d in mdb.games.find({}, {"_id": 1}).sort("_id", 1).limit(200)])
        doc = mdb.games.find_one({"_id": doc_id}, {"plays": {"$slice": 3}, "roster": {"$slice": 3}})
        st.json(json.loads(json.dumps(doc, default=str)), expanded=False)
        team_id = team_picker("Team for Q6", 10, "mongo_team")
        if st.button("Run MySQL vs. MongoDB comparison"):
            rows = mongo_ops.compare_all(conn(), mdb, int(doc_id), int(team_id), config.MONGO_SEASON)
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        st.markdown("""
**Trade-offs for this workload**
- One game (Q1): MongoDB reads one pre-joined document. MySQL joins three tables.
- Recording a note (Q11): `$push` into the play inside the game document vs. an INSERT into its own table.
- Cross-game questions (Q6, Q8, Q10): MongoDB must `$unwind` every game's arrays. MySQL uses indexed bridge tables.
- Duplication: player names are copied into every game document, so a name fix touches many documents.
- Document size: about 330 plays per game stays far below the 16 MB limit.
""")
