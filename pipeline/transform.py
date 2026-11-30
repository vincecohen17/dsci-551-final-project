"""Step 2: flatten cached JSON into one CSV per table (data/clean/*.csv).

    python -m pipeline.transform

Cleaning and transformation decisions (report section B):
  * only finished games (gameState OFF/FINAL), regular season (2) and playoffs (3)
  * "MM:SS" clock strings -> seconds (SMALLINT), so time ranges can use an index
  * role-specific player fields (shootingPlayerId, scoringPlayerId, assist1PlayerId, ...)
    -> one event_player row per (event, role)
  * x/y rotated 180 degrees when needed so the event owner always attacks toward +x
    (net at x = +89). Teams switch ends every period, so raw coordinates cannot answer
    "shots from the slot" with one box. Blocked shots are owned by the blocking team.
  * players and teams de-duplicated; players named in events but missing from every
    roster get a stub row so foreign keys hold
  * NULLs written as \\N for LOAD DATA
"""
import json

import pandas as pd

from nhl551 import config

ROLE_FIELDS = [
    ("shootingPlayerId", "shooter"),
    ("scoringPlayerId", "scorer"),
    ("assist1PlayerId", "assist1"),
    ("assist2PlayerId", "assist2"),
    ("goalieInNetId", "goalie"),
    ("hittingPlayerId", "hitter"),
    ("hitteePlayerId", "hittee"),
    ("winningPlayerId", "faceoff_winner"),
    ("losingPlayerId", "faceoff_loser"),
    ("blockingPlayerId", "blocker"),
    ("committedByPlayerId", "penalized"),
    ("drawnByPlayerId", "drawn_by"),
    ("servedByPlayerId", "served_by"),
    ("playerId", "player"),  # giveaway, takeaway, failed shot attempt
]

TABLE_COLUMNS = {
    "team": ["team_id", "abbrev", "team_name", "division", "conference", "franchise_id"],
    "player": ["player_id", "first_name", "last_name", "position_code", "shoots_catches",
               "birth_date", "birth_country"],
    "game": ["game_id", "season", "game_type", "game_date", "venue", "home_team_id",
             "away_team_id", "home_score", "away_score", "last_period_type"],
    "game_roster": ["game_id", "player_id", "team_id", "sweater_number", "position_code"],
    "play_event": ["game_id", "event_id", "sort_order", "period", "period_type", "time_in_period_s",
                   "situation_code", "type_desc_key", "detail_key", "owner_team_id",
                   "x_coord", "y_coord", "zone_code"],
    "event_player": ["game_id", "event_id", "role", "player_id"],
}
PRIMARY_KEYS = {
    "team": ["team_id"], "player": ["player_id"], "game": ["game_id"],
    "game_roster": ["game_id", "player_id"], "play_event": ["game_id", "event_id"],
    "event_player": ["game_id", "event_id", "role"],
}
INT_COLUMNS = {
    "team_id", "franchise_id", "player_id", "game_id", "season", "game_type", "home_team_id",
    "away_team_id", "home_score", "away_score", "sweater_number", "event_id", "sort_order",
    "period", "time_in_period_s", "owner_team_id", "x_coord", "y_coord",
}
FINAL_STATES = {"OFF", "FINAL"}


def text(v):
    """API text fields look like {"default": "Toronto", "fr": "..."}."""
    if isinstance(v, dict):
        return v.get("default")
    return v


def clock_to_seconds(s):
    if not s or ":" not in str(s):
        return None
    m, sec = str(s).split(":")
    return int(m) * 60 + int(sec)


def normalize_xy(x, y, owner_team_id, home_team_id, home_defending_side):
    """Rotate so the owner attacks +x. Home defending 'right' means home attacks -x."""
    if x is None or y is None:
        return None, None
    x, y = int(round(x)), int(round(y))
    if owner_team_id is None or home_defending_side not in ("left", "right"):
        return x, y
    if owner_team_id == home_team_id:
        flip = home_defending_side == "right"
    else:
        flip = home_defending_side == "left"
    return (-x, -y) if flip else (x, y)


def detail_key(details):
    for k in ("shotType", "descKey", "reason"):
        v = details.get(k)
        if v:
            return str(v).lower()[:40]
    return None


def team_row(t):
    place, common = text(t.get("placeName")), text(t.get("commonName"))
    name = " ".join(x for x in (place, common) if x) or text(t.get("name")) or t.get("abbrev")
    return {"team_id": t["id"], "abbrev": t.get("abbrev"), "team_name": name}


def flatten_game(pbp):
    """One play-by-play document -> (game, teams, roster, events, event_players)."""
    gid = int(pbp["id"])
    home, away = pbp["homeTeam"], pbp["awayTeam"]
    game = {
        "game_id": gid,
        "season": pbp.get("season"),
        "game_type": pbp.get("gameType"),
        "game_date": pbp.get("gameDate"),
        "venue": (text(pbp.get("venue")) or "")[:80] or None,
        "home_team_id": home["id"],
        "away_team_id": away["id"],
        "home_score": home.get("score"),
        "away_score": away.get("score"),
        "last_period_type": (pbp.get("gameOutcome") or {}).get("lastPeriodType")
        or ((pbp.get("periodDescriptor") or {}).get("periodType")),
    }
    teams = [team_row(home), team_row(away)]

    roster = [{
        "game_id": gid,
        "player_id": int(r["playerId"]),
        "team_id": r.get("teamId"),
        "sweater_number": r.get("sweaterNumber"),
        "position_code": r.get("positionCode"),
        "first_name": text(r.get("firstName")),
        "last_name": text(r.get("lastName")),
    } for r in pbp.get("rosterSpots", [])]

    events, event_players = [], []
    for play in pbp.get("plays", []):
        d = play.get("details") or {}
        pd_ = play.get("periodDescriptor") or {}
        owner = d.get("eventOwnerTeamId")
        x, y = normalize_xy(d.get("xCoord"), d.get("yCoord"), owner, home["id"],
                            play.get("homeTeamDefendingSide"))
        eid = int(play["eventId"])
        events.append({
            "game_id": gid,
            "event_id": eid,
            "sort_order": play.get("sortOrder"),
            "period": pd_.get("number"),
            "period_type": pd_.get("periodType"),
            "time_in_period_s": clock_to_seconds(play.get("timeInPeriod")),
            "situation_code": play.get("situationCode"),
            "type_desc_key": play.get("typeDescKey"),
            "detail_key": detail_key(d),
            "owner_team_id": owner,
            "x_coord": x,
            "y_coord": y,
            "zone_code": d.get("zoneCode"),
        })
        for field, role in ROLE_FIELDS:
            pid = d.get(field)
            if pid:
                event_players.append({"game_id": gid, "event_id": eid, "role": role, "player_id": int(pid)})
    return game, teams, roster, events, event_players


def build_tables(raw_dir=config.RAW_DIR):
    games, teams, roster, events, eplayers = [], [], [], [], []
    skipped = 0
    for path in sorted((raw_dir / "pbp").glob("*.json")):
        pbp = json.loads(path.read_text(encoding="utf-8"))
        if pbp.get("gameState") not in FINAL_STATES or pbp.get("gameType") not in (2, 3):
            skipped += 1
            continue
        g, t, r, e, ep = flatten_game(pbp)
        games.append(g)
        teams += t
        roster += r
        events += e
        eplayers += ep
    print(f"games parsed: {len(games)} (skipped {skipped} unfinished or non-NHL-season games)")

    game = pd.DataFrame(games)
    event = pd.DataFrame(events)
    eplayer = pd.DataFrame(eplayers, columns=TABLE_COLUMNS["event_player"])
    ros = pd.DataFrame(roster)

    # events missing required fields cannot satisfy NOT NULL columns
    required = ["sort_order", "period", "period_type", "time_in_period_s", "type_desc_key"]
    bad = event[required].isna().any(axis=1)
    if bad.any():
        print(f"dropping {int(bad.sum())} events with missing required fields")
        event = event[~bad]
    eplayer = eplayer.merge(event[["game_id", "event_id"]], on=["game_id", "event_id"])

    # team: names from games (latest game wins), franchise from stats API, division from standings
    team = (pd.DataFrame(teams).assign(_order=range(len(teams)))
            .sort_values("_order").drop_duplicates("team_id", keep="last").drop(columns="_order"))
    stats_path = raw_dir / "teams_stats.json"
    if stats_path.exists():
        st = pd.DataFrame(json.loads(stats_path.read_text()).get("data", []))
        if {"id", "franchiseId"} <= set(st.columns):
            team = team.merge(st[["id", "franchiseId"]].rename(columns={"id": "team_id", "franchiseId": "franchise_id"}),
                              on="team_id", how="left")
    div_rows = []
    for p in sorted(raw_dir.glob("standings_*.json")):  # later seasons overwrite earlier
        for s in json.loads(p.read_text()).get("standings", []):
            div_rows.append({"abbrev": text(s.get("teamAbbrev")),
                             "division": s.get("divisionName"), "conference": s.get("conferenceName")})
    if div_rows:
        div = pd.DataFrame(div_rows).drop_duplicates("abbrev", keep="last")
        team = team.merge(div, on="abbrev", how="left")

    # player: names from the latest roster spot, details from the profile
    player = (ros.sort_values("game_id").drop_duplicates("player_id", keep="last")
              [["player_id", "first_name", "last_name", "position_code"]].copy())
    prof = []
    for p in (raw_dir / "players").glob("*.json"):
        j = json.loads(p.read_text(encoding="utf-8"))
        prof.append({"player_id": int(j.get("playerId", p.stem)),
                     "shoots_catches": j.get("shootsCatches"),
                     "birth_date": j.get("birthDate"),
                     "birth_country": j.get("birthCountry"),
                     "position_profile": j.get("position")})
    if prof:
        player = player.merge(pd.DataFrame(prof), on="player_id", how="left")
        player["position_code"] = player["position_code"].fillna(player.pop("position_profile"))
    missing = sorted(set(eplayer["player_id"]) - set(player["player_id"]))
    if missing:
        print(f"adding {len(missing)} stub players referenced only by events")
        player = pd.concat([player, pd.DataFrame({"player_id": missing, "last_name": "Unknown"})])
    player["last_name"] = player["last_name"].fillna("Unknown")

    tables = {
        "team": team,
        "player": player,
        "game": game,
        "game_roster": ros,
        "play_event": event,
        "event_player": eplayer,
    }
    for name, df in tables.items():
        df = df.reindex(columns=TABLE_COLUMNS[name])
        df = df.drop_duplicates(PRIMARY_KEYS[name], keep="last")
        for c in df.columns:
            if c in INT_COLUMNS:
                df[c] = pd.to_numeric(df[c], errors="coerce").round().astype("Int64")
        tables[name] = df
    return tables


def write_csvs(tables, out_dir=config.CLEAN_DIR):
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_csv(out_dir / f"{name}.csv", index=False, na_rep="\\N", lineterminator="\n")
        print(f"  {name:13s} {len(df):>10,} rows")


def main():
    tables = build_tables()
    print("writing data/clean/*.csv")
    write_csvs(tables)


if __name__ == "__main__":
    main()
