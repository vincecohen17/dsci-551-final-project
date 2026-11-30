"""MongoDB component: one document per game with roster and plays embedded.

Document shape (collection `games`):
{
  _id: 2024020001, season: 20242025, game_type: 2, game_date: ISODate, venue: "...",
  last_period_type: "REG",
  home: {team_id, abbrev, score}, away: {team_id, abbrev, score},
  roster: [{player_id, name, team_id, sweater_number, position_code}, ...],
  plays:  [{event_id, sort_order, period, period_type, time_s, situation_code, type, detail,
            owner_team_id, x, y, zone,
            players: [{role, player_id, name}, ...],
            notes:   [{analyst, status, created_at, note}, ...]}, ...]   # sorted by sort_order
}

Compared with MySQL: the game is pre-joined (one read, no joins), player names are copied
into every game (duplication), and questions that cut across games (Q6, Q8, Q10) must
$unwind every document.
"""
import statistics
import time
from datetime import datetime, timezone

from nhl551 import config, db
from nhl551.queries import QUERIES

MYSQL_Q1_FULL = """
SELECT pe.sort_order, pe.event_id, pe.period, pe.time_in_period_s, pe.type_desc_key,
       ep.role, p.first_name, p.last_name
FROM play_event AS pe
LEFT JOIN event_player AS ep ON ep.game_id = pe.game_id AND ep.event_id = pe.event_id
LEFT JOIN player AS p ON p.player_id = ep.player_id
WHERE pe.game_id = %(game_id)s
ORDER BY pe.sort_order, ep.role"""

MYSQL_Q8 = QUERIES["Q8"]["sql"].replace("/*HINT*/", "")
MYSQL_Q6 = QUERIES["Q6"]["sql"].replace("/*HINT*/", "")


def get_db():
    from pymongo import MongoClient

    client = MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=2000)
    client.admin.command("ping")
    return client[config.MONGO_DB]


# ---------------------------------------------------------------- operations
def mongo_q1(mdb, game_id):
    """Q1: the whole game, names included, in one document read."""
    doc = mdb.games.find_one({"_id": int(game_id)}, {"plays": 1})
    return doc["plays"] if doc else []


def mongo_q6(mdb, team_id, season):
    """Q6: top 10 scorers for a team. $unwind plays and players, then $group."""
    team_id, season = int(team_id), int(season)
    pipeline = [
        {"$match": {"season": season, "game_type": 2,
                    "$or": [{"home.team_id": team_id}, {"away.team_id": team_id}]}},
        {"$unwind": "$plays"},
        {"$match": {"plays.type": "goal", "plays.owner_team_id": team_id,
                    "plays.period_type": {"$ne": "SO"}}},
        {"$unwind": "$plays.players"},
        {"$match": {"plays.players.role": "scorer"}},
        {"$group": {"_id": "$plays.players.player_id",
                    "name": {"$first": "$plays.players.name"}, "goals": {"$sum": 1}}},
        {"$sort": {"goals": -1, "name": 1}},
        {"$limit": 10},
    ]
    return list(mdb.games.aggregate(pipeline))


def mongo_q8(mdb, season):
    """Q8: players on 2+ teams in a season. Must unwind the roster of every game."""
    pipeline = [
        {"$match": {"season": int(season)}},
        {"$unwind": "$roster"},
        {"$group": {"_id": "$roster.player_id", "name": {"$first": "$roster.name"},
                    "teams": {"$addToSet": "$roster.team_id"}}},
        {"$match": {"$expr": {"$gte": [{"$size": "$teams"}, 2]}}},
        {"$sort": {"name": 1}},
    ]
    return list(mdb.games.aggregate(pipeline))


def mongo_q11(mdb, game_id, event_id, analyst, note):
    """Q11: $push a note into the matching play (positional $ operator)."""
    return mdb.games.update_one(
        {"_id": int(game_id), "plays.event_id": int(event_id)},
        {"$push": {"plays.$.notes": {"analyst": analyst, "status": "open",
                                     "created_at": datetime.now(timezone.utc), "note": note}}},
    ).modified_count


# ---------------------------------------------------------------- side-by-side timing
def _time(fn, reps=5):
    fn()  # warm-up
    out, times = None, []
    for _ in range(reps):
        t0 = time.perf_counter()
        out = fn()
        times.append((time.perf_counter() - t0) * 1000)
    return round(statistics.median(times), 2), out


def compare_all(conn, mdb, game_id, team_id, season, reps=5):
    rows = []

    ms_sql, r_sql = _time(lambda: db.fetch_all(conn, MYSQL_Q1_FULL, {"game_id": game_id}), reps)
    ms_mg, r_mg = _time(lambda: mongo_q1(mdb, game_id), reps)
    rows.append({"operation": "Q1 full game with player names", "mysql_ms": ms_sql, "mongo_ms": ms_mg,
                 "mysql_rows": len(r_sql), "mongo_items": len(r_mg),
                 "how": "3-table join vs. one find_one (pre-joined document)"})

    p6 = {"team_id": team_id, "season_from": season, "season_to": season}
    ms_sql, r_sql = _time(lambda: db.fetch_all(conn, MYSQL_Q6, p6), reps)
    ms_mg, r_mg = _time(lambda: mongo_q6(mdb, team_id, season), reps)
    rows.append({"operation": "Q6 team's top 10 scorers", "mysql_ms": ms_sql, "mongo_ms": ms_mg,
                 "mysql_rows": len(r_sql), "mongo_items": len(r_mg),
                 "how": "joins + GROUP BY vs. $unwind plays/players + $group"})

    ms_sql, r_sql = _time(lambda: db.fetch_all(conn, MYSQL_Q8, {"season": season}), reps)
    ms_mg, r_mg = _time(lambda: mongo_q8(mdb, season), reps)
    rows.append({"operation": "Q8 traded players (cross-game)", "mysql_ms": ms_sql, "mongo_ms": ms_mg,
                 "mysql_rows": len(r_sql), "mongo_items": len(r_mg),
                 "how": "indexed bridge table vs. $unwind every game's roster"})

    ev = db.fetch_all(conn, "SELECT event_id FROM play_event WHERE game_id = %(g)s AND type_desc_key = 'goal' LIMIT 1",
                      {"g": game_id})
    if ev:
        eid = ev[0]["event_id"]
        ins = QUERIES["Q11_INSERT"]["sql"]
        p11 = {"game_id": game_id, "event_id": eid, "analyst": "compare_script", "note": "timing test"}
        ms_sql, _ = _time(lambda: db.execute(conn, ins, p11), reps)
        ms_mg, _ = _time(lambda: mongo_q11(mdb, game_id, eid, "compare_script", "timing test"), reps)
        db.execute(conn, "DELETE FROM video_note WHERE analyst = 'compare_script'")
        mdb.games.update_one({"_id": int(game_id)},
                             {"$pull": {"plays.$[].notes": {"analyst": "compare_script"}}})
        rows.append({"operation": "Q11 record a video note", "mysql_ms": ms_sql, "mongo_ms": ms_mg,
                     "mysql_rows": 1, "mongo_items": 1,
                     "how": "INSERT into video_note vs. $push into plays.$.notes"})
    return rows
