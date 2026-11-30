"""Load one season into MongoDB as one document per game (see nhl551/mongo_ops.py).

    python -m mongo.load_mongo                     # season from MONGO_SEASON (default 2024-25)
    python -m mongo.load_mongo --season 20232024

Built from the same cleaned CSVs as MySQL, so both stores hold identical data.
"""
import argparse
import math
from datetime import datetime

import pandas as pd

from nhl551 import config
from nhl551.mongo_ops import get_db


def clean(v):
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if v is pd.NA or v is pd.NaT:
        return None
    if hasattr(v, "item"):  # numpy scalar -> Python
        v = v.item()
    if isinstance(v, float) and v.is_integer():  # ints read back as floats when the column has NULLs
        return int(v)
    return v


def read(name):
    return pd.read_csv(config.CLEAN_DIR / f"{name}.csv", na_values=["\\N"], keep_default_na=False,
                       dtype={"situation_code": str, "zone_code": str})  # keep codes like "0101"


def build_docs(season):
    game = read("game")
    game = game[game.season == season]
    ids = set(game.game_id)
    team = read("team").set_index("team_id")
    player = read("player")
    player["name"] = (player.first_name.fillna("") + " " + player.last_name.fillna("")).str.strip()
    names = dict(zip(player.player_id, player.name))

    roster = read("game_roster")
    roster = roster[roster.game_id.isin(ids)]
    events = read("play_event")
    events = events[events.game_id.isin(ids)].sort_values(["game_id", "sort_order"])
    ep = read("event_player")
    ep = ep[ep.game_id.isin(ids)]

    players_by_event = {}
    for r in ep.itertuples(index=False):
        players_by_event.setdefault((r.game_id, r.event_id), []).append(
            {"role": r.role, "player_id": int(r.player_id), "name": names.get(r.player_id)})

    roster_by_game = {}
    for r in roster.itertuples(index=False):
        roster_by_game.setdefault(r.game_id, []).append({
            "player_id": int(r.player_id), "name": names.get(r.player_id), "team_id": int(r.team_id),
            "sweater_number": clean(r.sweater_number), "position_code": clean(r.position_code)})

    plays_by_game = {}
    for r in events.itertuples(index=False):
        plays_by_game.setdefault(r.game_id, []).append({
            "event_id": int(r.event_id), "sort_order": int(r.sort_order), "period": int(r.period),
            "period_type": r.period_type, "time_s": int(r.time_in_period_s),
            "situation_code": clean(r.situation_code), "type": r.type_desc_key,
            "detail": clean(r.detail_key), "owner_team_id": clean(r.owner_team_id),
            "x": clean(r.x_coord), "y": clean(r.y_coord), "zone": clean(r.zone_code),
            "players": players_by_event.get((r.game_id, r.event_id), []), "notes": []})

    def side(team_id, score):
        return {"team_id": int(team_id), "abbrev": clean(team.abbrev.get(team_id)), "score": int(score)}

    docs = []
    for g in game.itertuples(index=False):
        docs.append({
            "_id": int(g.game_id), "season": int(g.season), "game_type": int(g.game_type),
            "game_date": datetime.fromisoformat(str(g.game_date)), "venue": clean(g.venue),
            "last_period_type": g.last_period_type,
            "home": side(g.home_team_id, g.home_score), "away": side(g.away_team_id, g.away_score),
            "roster": roster_by_game.get(g.game_id, []),
            "plays": plays_by_game.get(g.game_id, []),
        })
    return docs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", type=int, default=config.MONGO_SEASON)
    args = ap.parse_args()

    docs = build_docs(args.season)
    mdb = get_db()
    mdb.games.drop()
    for i in range(0, len(docs), 200):
        mdb.games.insert_many(docs[i:i + 200], ordered=False)
    mdb.games.create_index([("season", 1), ("home.team_id", 1)])
    mdb.games.create_index([("season", 1), ("away.team_id", 1)])
    try:
        stats = mdb.command("collStats", "games")
    except Exception:  # noqa: BLE001 - collStats is deprecated on newer servers
        stats = {}
    n_plays = sum(len(d["plays"]) for d in docs)
    print(f"loaded {len(docs):,} game documents ({n_plays:,} embedded plays) for season {args.season}")
    print(f"collection size {stats.get('size', 0) / 1048576:.1f} MB, "
          f"avg document {stats.get('avgObjSize', 0) / 1024:.1f} KB (limit 16 MB)")


if __name__ == "__main__":
    main()
