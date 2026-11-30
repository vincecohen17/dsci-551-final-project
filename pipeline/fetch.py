"""Step 1: download raw NHL data and cache every response as JSON.

    python -m pipeline.fetch                      # both seasons, about 1 request/second
    python -m pipeline.fetch --max-games 20       # quick smoke test
    python -m pipeline.fetch --seasons 20242025

Uses nhl-api-py (NHLClient) as in the proposal. If a client method is missing or its
signature changed between package versions, it falls back to the same public endpoint
over plain HTTP. Cached files are never downloaded again, so the script can be stopped
and resumed, and reloads never touch the API.
"""
import argparse
import json
import time

import requests

from nhl551 import config

WEB = "https://api-web.nhle.com/v1"
STATS = "https://api.nhle.com/stats/rest/en"

try:
    from nhlpy import NHLClient
except ImportError:  # still works through the HTTP fallback
    NHLClient = None


class Fetcher:
    def __init__(self, sleep_s: float):
        self.sleep_s = sleep_s
        self.client = NHLClient() if NHLClient else None
        self.http = requests.Session()
        self.http.headers["User-Agent"] = "dsci551-nhl-project"

    def get(self, url):
        for attempt in range(6):
            r = self.http.get(url, timeout=30)
            if r.status_code == 429 or r.status_code >= 500:
                wait = 5 * (attempt + 1)
                print(f"    HTTP {r.status_code}, retrying in {wait}s")
                time.sleep(wait)
                continue
            r.raise_for_status()
            time.sleep(self.sleep_s)
            return r.json()
        raise RuntimeError(f"gave up on {url}")

    def _client_call(self, fn):
        try:
            out = fn()
            time.sleep(self.sleep_s)
            return out
        except Exception as e:  # noqa: BLE001 - any client problem -> HTTP fallback
            print(f"    nhl-api-py call failed ({type(e).__name__}: {e}); using HTTP fallback")
            return None

    # ---- endpoints ----
    def teams_stats(self):
        return self.get(f"{STATS}/team")

    def standings(self, season: str):
        end_date = None
        try:
            seasons = self.get(f"{WEB}/standings-season").get("seasons", [])
            end_date = next((s.get("standingsEnd") for s in seasons if str(s.get("id")) == season), None)
        except Exception as e:  # noqa: BLE001
            print(f"    standings-season lookup failed: {e}")
        end_date = end_date or f"{season[4:]}-04-15"
        return self.get(f"{WEB}/standings/{end_date}")

    def game_ids(self, season: str, abbrevs):
        if self.client:
            ids = self._client_call(lambda: self.client.helpers.game_ids_by_season(season, game_types=[2, 3]))
            if ids:
                return sorted({int(g) for g in ids})
        ids = set()
        for ab in abbrevs:
            sched = self.get(f"{WEB}/club-schedule-season/{ab}/{season}")
            ids |= {int(g["id"]) for g in sched.get("games", []) if g.get("gameType") in (2, 3)}
        return sorted(ids)

    def play_by_play(self, game_id: int):
        if self.client:
            out = self._client_call(lambda: self.client.game_center.play_by_play(str(game_id)))
            if isinstance(out, dict) and out.get("plays") is not None:
                return out
        return self.get(f"{WEB}/gamecenter/{game_id}/play-by-play")

    def player(self, player_id: int):
        if self.client:
            out = self._client_call(lambda: self.client.stats.player_career_stats(str(player_id)))
            if isinstance(out, dict) and out.get("playerId"):
                return out
        return self.get(f"{WEB}/player/{player_id}/landing")


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj), encoding="utf-8")
    tmp.replace(path)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seasons", default=",".join(config.SEASONS))
    ap.add_argument("--sleep", type=float, default=config.API_SLEEP_S)
    ap.add_argument("--max-games", type=int, default=0, help="limit games per season (testing)")
    ap.add_argument("--skip-players", action="store_true")
    args = ap.parse_args()

    raw = config.RAW_DIR
    f = Fetcher(args.sleep)
    seasons = [s.strip() for s in args.seasons.split(",") if s.strip()]

    # 1. teams (stats REST: id, franchiseId, triCode) and standings (division/conference)
    p = raw / "teams_stats.json"
    if not p.exists():
        print("teams (stats API)")
        save(p, f.teams_stats())

    for season in seasons:
        p = raw / f"standings_{season}.json"
        if not p.exists():
            print(f"standings {season}")
            save(p, f.standings(season))

    # 2. game ids per season
    all_games = []
    for season in seasons:
        p = raw / f"game_ids_{season}.json"
        if not p.exists():
            abbrevs = sorted({(t.get("teamAbbrev") or {}).get("default")
                              for t in load(raw / f"standings_{season}.json").get("standings", [])} - {None})
            print(f"game ids {season} ({len(abbrevs)} teams)")
            save(p, f.game_ids(season, abbrevs))
        ids = load(p)
        if args.max_games:
            ids = ids[: args.max_games]
        print(f"  {season}: {len(ids)} games")
        all_games += ids

    # 3. play-by-play per game
    pbp_dir = raw / "pbp"
    todo = [g for g in all_games if not (pbp_dir / f"{g}.json").exists()]
    print(f"play-by-play: {len(all_games) - len(todo)} cached, {len(todo)} to download")
    for i, gid in enumerate(todo, 1):
        save(pbp_dir / f"{gid}.json", f.play_by_play(gid))
        if i % 50 == 0 or i == len(todo):
            print(f"  {i}/{len(todo)}")

    # 4. player profiles for everyone who dressed
    if args.skip_players:
        return
    player_ids = set()
    for gid in all_games:
        pf = pbp_dir / f"{gid}.json"
        if pf.exists():
            player_ids |= {int(r["playerId"]) for r in load(pf).get("rosterSpots", [])}
    pl_dir = raw / "players"
    todo = sorted(pid for pid in player_ids if not (pl_dir / f"{pid}.json").exists())
    print(f"players: {len(player_ids) - len(todo)} cached, {len(todo)} to download")
    for i, pid in enumerate(todo, 1):
        try:
            save(pl_dir / f"{pid}.json", f.player(pid))
        except Exception as e:  # noqa: BLE001 - a missing profile is not fatal
            print(f"    player {pid} failed: {e}")
        if i % 100 == 0 or i == len(todo):
            print(f"  {i}/{len(todo)}")
    print("done")


if __name__ == "__main__":
    main()
