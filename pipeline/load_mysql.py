"""Step 3: create the database, load the CSVs, add candidate indexes, gather statistics.

    python -m pipeline.load_mysql                  # full rebuild, 5,000 seeded video notes
    python -m pipeline.load_mysql --seed-notes 0

Loads with LOAD DATA LOCAL INFILE (needs `SET GLOBAL local_infile = 1` on the server).
If that is refused it falls back to batched INSERTs, which is slower but needs nothing.
Foreign-key checks are off during the bulk load and verified afterwards by
pipeline/validate.py.
"""
import argparse
import time

import pandas as pd

from nhl551 import config, db
from nhl551.indexes import FINAL_DESIGN
from pipeline.transform import TABLE_COLUMNS

LOAD_ORDER = ["team", "player", "game", "game_roster", "play_event", "event_player"]
ALL_TABLES = LOAD_ORDER + ["video_note"]

SEED_NOTES_SQL = """
INSERT INTO video_note (game_id, event_id, analyst, status, created_at, note)
SELECT pe.game_id, pe.event_id, 'seed_script',
       IF(RAND() < 0.10, 'open', 'reviewed'),
       NOW() - INTERVAL FLOOR(RAND() * 120) DAY,
       CONCAT('Synthetic review note on a ', pe.type_desc_key, ' (seeded for the Q12 experiment)')
FROM play_event AS pe
WHERE pe.type_desc_key IN ('goal', 'shot-on-goal', 'penalty', 'hit')
ORDER BY RAND()
LIMIT %(n)s
"""


def load_data_infile(conn, table, path):
    cols = ", ".join(TABLE_COLUMNS[table])
    sql = (f"LOAD DATA LOCAL INFILE '{path.as_posix()}' INTO TABLE {table} "
           "CHARACTER SET utf8mb4 "
           "FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '\"' "
           "LINES TERMINATED BY '\\n' IGNORE 1 LINES "
           f"({cols})")
    with conn.cursor() as cur:
        cur.execute(sql)
        n = cur.rowcount
        cur.execute("SHOW WARNINGS LIMIT 5")  # must run right after LOAD DATA
        load_data_infile.last_warnings = [w["Message"] for w in cur.fetchall()]
        return n


load_data_infile.last_warnings = []


def load_inserts(conn, table, path, batch=5000):
    df = pd.read_csv(path, dtype=str, na_values=["\\N"], keep_default_na=False)
    df = df.astype(object).where(df.notna(), None)
    cols = TABLE_COLUMNS[table]
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})"
    rows = [tuple(r) for r in df[cols].itertuples(index=False, name=None)]
    with conn.cursor() as cur:
        for i in range(0, len(rows), batch):
            cur.executemany(sql, rows[i:i + batch])
    return len(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed-notes", type=int, default=5000)
    ap.add_argument("--design", choices=["final", "none"], default="final",
                    help="which candidate indexes are visible when loading finishes")
    args = ap.parse_args()

    conn = db.get_conn(use_db=False)
    name = config.MYSQL_DB
    print(f"rebuilding database `{name}`")
    db.execute(conn, f"DROP DATABASE IF EXISTS `{name}`")
    db.execute(conn, f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
    conn.select_db(name)
    db.run_sql_file(conn, config.SQL_DIR / "schema.sql")

    db.execute(conn, "SET foreign_key_checks = 0")
    db.execute(conn, "SET unique_checks = 0")
    use_infile = True
    for table in LOAD_ORDER:
        path = (config.CLEAN_DIR / f"{table}.csv").resolve()
        t0 = time.perf_counter()
        n = None
        if use_infile:
            try:
                n = load_data_infile(conn, table, path)
            except Exception as e:  # noqa: BLE001
                print(f"  LOAD DATA LOCAL refused ({e}); switching to batched INSERTs")
                use_infile = False
                db.execute(conn, f"TRUNCATE TABLE {table}")
        if n is None:
            n = load_inserts(conn, table, path)
        print(f"  {table:13s} {n:>10,} rows  {time.perf_counter() - t0:6.1f}s")
        # LOAD DATA LOCAL turns errors into warnings and skips duplicate keys, so verify.
        expected = sum(1 for _ in open(path, encoding="utf-8")) - 1
        loaded = db.fetch_all(conn, f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
        if loaded != expected:
            for msg in (load_data_infile.last_warnings if use_infile else []):
                print(f"    warning: {msg}")
            raise SystemExit(f"{table}: CSV has {expected:,} rows but {loaded:,} were loaded. "
                             "Fix the cause above before running experiments.")
    db.execute(conn, "SET unique_checks = 1")
    db.execute(conn, "SET foreign_key_checks = 1")

    if args.seed_notes:
        n = db.execute(conn, SEED_NOTES_SQL, {"n": args.seed_notes})
        print(f"  video_note    {n:>10,} seeded rows (analyst = 'seed_script')")

    print("candidate indexes (created INVISIBLE)")
    db.ensure_candidate_indexes(conn)

    print("ANALYZE TABLE (fresh optimizer statistics)")
    for t in ALL_TABLES:
        db.fetch_all(conn, f"ANALYZE TABLE {t}")

    db.set_visible_indexes(conn, FINAL_DESIGN if args.design == "final" else [])
    print(f"visible candidate indexes: {args.design}")
    print("done. next: python -m pipeline.validate")


if __name__ == "__main__":
    main()
