"""Time the same operations in MySQL and MongoDB and save results/mongo_compare.csv.

    python -m mongo.compare
    python -m mongo.compare --game 2024020500 --team 10
"""
import argparse
import csv

from nhl551 import config, db
from nhl551.mongo_ops import compare_all, get_db


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", type=int, default=0, help="defaults to the first game of the Mongo season")
    ap.add_argument("--team", type=int, default=10)
    ap.add_argument("--season", type=int, default=config.MONGO_SEASON)
    args = ap.parse_args()

    conn = db.get_conn()
    mdb = get_db()
    game_id = args.game or mdb.games.find_one({"season": args.season}, {"_id": 1}, sort=[("_id", 1)])["_id"]
    rows = compare_all(conn, mdb, game_id, args.team, args.season)

    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    with open(config.RESULTS_DIR / "mongo_compare.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"game {game_id}, team {args.team}, season {args.season} (median of 5 warm runs)\n")
    for r in rows:
        print(f"{r['operation']:34s} MySQL {r['mysql_ms']:>9.2f} ms   Mongo {r['mongo_ms']:>9.2f} ms   {r['how']}")
    print("\nwritten to results/mongo_compare.csv")


if __name__ == "__main__":
    main()
