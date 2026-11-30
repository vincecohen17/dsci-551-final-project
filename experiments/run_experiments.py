"""Run the physical-design / query-processing experiments and save everything for the report.

    python -m experiments.run_experiments                 # all experiments, 5 timed runs each
    python -m experiments.run_experiments --only E2,E6    # a subset
    python -m experiments.run_experiments --reps 3 --leave none

Outputs (results/):
    experiments.csv          one row per variant: plan summary, timings, counters
    summary.md               per-experiment tables + what to look for (paste into the report)
    plans/<E>/<variant>.txt  SQL, tabular EXPLAIN, TREE plan and EXPLAIN ANALYZE
    index_sizes.csv          InnoDB index sizes (E13 clustering discussion)

Run it before the demo so every plan is saved; the Streamlit Index lab repeats single
variants live.
"""
import argparse
import csv
import re

from nhl551 import config, db
from nhl551.experiments import EXPERIMENTS, iter_variants, run_variant
from nhl551.indexes import FINAL_DESIGN

COUNTER_COLS = ["Handler_read_key", "Handler_read_next", "Handler_read_prev", "Handler_read_rnd_next",
                "Sort_merge_passes", "Sort_rows", "Created_tmp_tables", "Created_tmp_disk_tables"]
CSV_COLS = ["experiment", "query", "design", "params", "hint", "rows", "median_ms", "min_ms",
            "server_ms", "plan", "error"] + COUNTER_COLS


def slug(s):
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")[:60]


def setup_surrogate(conn):
    exists = db.fetch_all(conn, """SELECT COUNT(*) AS n FROM information_schema.TABLES
                                   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'play_event_sk'""")[0]["n"]
    if not exists:
        print("  building play_event_sk (one-time, copies play_event)")
        db.run_sql_file(conn, config.SQL_DIR / "surrogate_key.sql")


def index_sizes(conn):
    return db.fetch_all(conn, """
        SELECT table_name, index_name,
               ROUND(stat_value * @@innodb_page_size / 1048576, 2) AS size_mb
        FROM mysql.innodb_index_stats
        WHERE database_name = DATABASE() AND stat_name = 'size'
        ORDER BY table_name, index_name""")


def write_plan(res, out_dir):
    d = out_dir / "plans" / res["experiment"]
    d.mkdir(parents=True, exist_ok=True)
    name = slug(f"{res['query']}__{res['design']}__{res['params']}__{res['hint']}")
    lines = [
        f"{res['experiment']}  {res['query']}  design={res['design']}  params={res['params']}  hint={res['hint']}",
        "", "-- SQL", res["sql"], "",
        "-- EXPLAIN (tabular)",
    ]
    for r in res["explain"]:
        lines.append("  " + ", ".join(f"{k}={v}" for k, v in r.items()))
    lines += ["", "-- EXPLAIN FORMAT=TREE", res["tree"], "",
              "-- EXPLAIN ANALYZE", res["analyze"], "",
              f"-- timing: median {res['median_ms']} ms, min {res['min_ms']} ms, server {res['server_ms']} ms, rows {res['rows']}",
              "-- counters for one execution: " + ", ".join(f"{k}={v}" for k, v in res["counters"].items()),
              ]
    if res["error"]:
        lines += ["", "-- ERROR", res["error"]]
    (d / f"{name}.txt").write_text("\n".join(str(x) for x in lines), encoding="utf-8")


def md_row(cells):
    return "| " + " | ".join(str(c).replace("|", "\\|") for c in cells) + " |"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="comma-separated experiment ids, e.g. E1,E2")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--analyze-runs", type=int, default=1,
                    help="EXPLAIN ANALYZE runs per variant; server_ms is their median")
    ap.add_argument("--leave", choices=["final", "none"], default="final",
                    help="candidate indexes left visible afterwards (the app uses this design)")
    args = ap.parse_args()

    only = {x.strip().upper() for x in args.only.split(",") if x.strip()}
    exps = [e for e in EXPERIMENTS if not only or e["id"] in only]
    suffix = ("_" + "_".join(sorted(only))) if only else ""  # a partial rerun never overwrites the full files
    out = config.RESULTS_DIR
    out.mkdir(parents=True, exist_ok=True)

    conn = db.get_conn()
    db.ensure_candidate_indexes(conn)
    summary = ["# Experiment results\n",
               "server_ms = top-level 'actual time' from EXPLAIN ANALYZE (no network). "
               "median_ms = client wall time incl. fetching rows, median of warm runs. "
               "Counters are for one execution.\n"]

    with open(out / f"experiments{suffix}.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLS)
        w.writeheader()
        for exp in exps:
            print(f"\n{exp['id']}  {exp['title']}")
            if exp.get("setup") == "surrogate":
                setup_surrogate(conn)
            reps = exp.get("reps", args.reps)
            summary += [f"\n## {exp['id']} · {exp['title']}  (owner: Member {exp['owner']})\n",
                        f"**What to look for:** {exp['look_for']}\n",
                        md_row(["query", "params", "hint", "design", "rows", "server_ms", "median_ms",
                                "plan", "rnd_next", "key/next/prev", "merge_passes", "tmp_disk"]),
                        md_row(["---"] * 12)]
            for qid, d_label, design, p_label, params, h_label, hint in iter_variants(exp):
                res = run_variant(conn, exp["id"], qid, d_label, design, p_label, params,
                                  h_label, hint, reps=reps, analyze_runs=args.analyze_runs)
                write_plan(res, out)
                c = res["counters"]
                row = {k: res[k] for k in CSV_COLS if k in res}
                row.update({k: c.get(k) for k in COUNTER_COLS})
                w.writerow(row)
                fh.flush()
                status = res["error"] or f"{res['server_ms']} ms server, {res['median_ms']} ms client, {res['rows']} rows"
                print(f"  {qid:9s} {d_label:28s} {p_label:24s} {h_label:28s} {status}")
                summary.append(md_row([
                    qid, p_label, h_label, d_label, res["rows"], res["server_ms"], res["median_ms"],
                    f"`{res['plan']}`" if res["plan"] else res["error"],
                    c.get("Handler_read_rnd_next"),
                    f"{c.get('Handler_read_key')}/{c.get('Handler_read_next')}/{c.get('Handler_read_prev')}",
                    c.get("Sort_merge_passes"), c.get("Created_tmp_disk_tables"),
                ]))

    try:
        sizes = index_sizes(conn)
        with open(out / "index_sizes.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["table_name", "index_name", "size_mb"])
            w.writeheader()
            w.writerows(sizes)
        summary += ["\n## Index sizes (MB)\n", md_row(["table", "index", "MB"]), md_row(["---"] * 3)]
        summary += [md_row([r["table_name"], r["index_name"], r["size_mb"]]) for r in sizes]
    except Exception as e:  # noqa: BLE001 - needs SELECT on mysql.innodb_index_stats
        print(f"index sizes skipped: {e}")

    db.apply_design(conn, {"visible": FINAL_DESIGN if args.leave == "final" else [], "session": []})
    (out / f"summary{suffix}.md").write_text("\n".join(summary), encoding="utf-8")
    print(f"\nwrote results/experiments{suffix}.csv, results/summary{suffix}.md, results/plans/ "
          f"(left design: {args.leave})")


if __name__ == "__main__":
    main()
