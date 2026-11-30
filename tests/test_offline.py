"""Offline checks (no database or network needed).

    python -m unittest discover -s tests -v
"""
import re
import unittest

from nhl551.db import compact_plan, prepare_sql, render_sql, server_ms_from_analyze
from nhl551.experiments import EXPERIMENTS, iter_variants, normalize_design
from nhl551.indexes import CANDIDATE_INDEXES, FINAL_DESIGN
from nhl551.queries import QUERIES
from pipeline.transform import clock_to_seconds, flatten_game, normalize_xy

SAMPLE_PBP = {
    "id": 2024020001, "season": 20242025, "gameType": 2, "gameDate": "2024-10-04",
    "gameState": "OFF", "venue": {"default": "O2 Czech Republic"},
    "homeTeam": {"id": 1, "abbrev": "NJD", "score": 4, "commonName": {"default": "Devils"},
                 "placeName": {"default": "New Jersey"}},
    "awayTeam": {"id": 7, "abbrev": "BUF", "score": 1, "commonName": {"default": "Sabres"},
                 "placeName": {"default": "Buffalo"}},
    "gameOutcome": {"lastPeriodType": "REG"},
    "rosterSpots": [
        {"teamId": 1, "playerId": 8478000, "firstName": {"default": "Jack"}, "lastName": {"default": "Hughes"},
         "sweaterNumber": 86, "positionCode": "C"},
        {"teamId": 7, "playerId": 8479000, "firstName": {"default": "Ukko-Pekka"},
         "lastName": {"default": "Luukkonen"}, "sweaterNumber": 1, "positionCode": "G"},
    ],
    "plays": [
        {"eventId": 51, "sortOrder": 8, "periodDescriptor": {"number": 1, "periodType": "REG"},
         "timeInPeriod": "00:00", "situationCode": "1551", "typeDescKey": "faceoff",
         "homeTeamDefendingSide": "left",
         "details": {"eventOwnerTeamId": 1, "xCoord": 0, "yCoord": 0, "zoneCode": "N",
                     "winningPlayerId": 8478000, "losingPlayerId": 8479001}},
        {"eventId": 102, "sortOrder": 40, "periodDescriptor": {"number": 1, "periodType": "REG"},
         "timeInPeriod": "05:31", "situationCode": "1551", "typeDescKey": "goal",
         "homeTeamDefendingSide": "right",
         "details": {"eventOwnerTeamId": 1, "xCoord": -80, "yCoord": 5, "zoneCode": "O",
                     "shotType": "Wrist", "scoringPlayerId": 8478000, "assist1PlayerId": 8478001,
                     "assist2PlayerId": 8478002, "goalieInNetId": 8479000}},
    ],
}


class TransformTests(unittest.TestCase):
    def test_clock(self):
        self.assertEqual(clock_to_seconds("05:31"), 331)
        self.assertEqual(clock_to_seconds("20:00"), 1200)
        self.assertIsNone(clock_to_seconds(None))

    def test_normalize_xy(self):
        # home defends right -> home attacks -x -> flip home-owned events
        self.assertEqual(normalize_xy(-80, 5, 1, 1, "right"), (80, -5))
        # home defends left -> home already attacks +x
        self.assertEqual(normalize_xy(80, 5, 1, 1, "left"), (80, 5))
        # away team when home defends left -> away attacks -x -> flip
        self.assertEqual(normalize_xy(-70, 3, 7, 1, "left"), (70, -3))
        self.assertEqual(normalize_xy(None, 3, 7, 1, "left"), (None, None))

    def test_flatten(self):
        game, teams, roster, events, eps = flatten_game(SAMPLE_PBP)
        self.assertEqual(game["home_team_id"], 1)
        self.assertEqual(game["last_period_type"], "REG")
        self.assertEqual(teams[0]["team_name"], "New Jersey Devils")
        self.assertEqual(len(roster), 2)
        goal = [e for e in events if e["type_desc_key"] == "goal"][0]
        self.assertEqual(goal["time_in_period_s"], 331)
        self.assertEqual((goal["x_coord"], goal["y_coord"]), (80, -5))
        self.assertEqual(goal["detail_key"], "wrist")
        roles = sorted(r["role"] for r in eps if r["event_id"] == 102)
        self.assertEqual(roles, ["assist1", "assist2", "goalie", "scorer"])
        self.assertEqual(len([r for r in eps if r["event_id"] == 51]), 2)


class SqlTests(unittest.TestCase):
    def test_every_query_renders_with_its_defaults(self):
        for qid, q in QUERIES.items():
            used = set(re.findall(r"%\((\w+)\)s", q["sql"]))
            self.assertEqual(used, set(q["params"]), f"{qid}: params and placeholders differ")
            text = render_sql(q["sql"], q["params"])
            self.assertNotIn("%(", text, qid)
        self.assertIn("'%Y-%m'", render_sql(QUERIES["Q7"]["sql"], QUERIES["Q7"]["params"]))

    def test_hint_placement(self):
        s = prepare_sql(QUERIES["Q6"]["sql"], "NO_INDEX(pe)")
        self.assertTrue(s.startswith("SELECT /*+ NO_INDEX(pe) */ p.player_id"))
        self.assertEqual(prepare_sql(QUERIES["Q4_UNION"]["sql"], "X").count("/*+ X */"), 2)

    def test_analyze_parse_and_plan(self):
        text = "-> Limit: 50 row(s)  (cost=10 rows=50) (actual time=0.120..0.455 rows=50 loops=1)\n    -> ..."
        self.assertAlmostEqual(server_ms_from_analyze(text), 0.455)
        self.assertIn("pe:ref/PRIMARY", compact_plan([{"table": "pe", "type": "ref", "key": "PRIMARY",
                                                       "rows": 330, "Extra": "Using filesort"}]))


class ExperimentTests(unittest.TestCase):
    def test_references_are_valid(self):
        self.assertTrue(set(FINAL_DESIGN) <= set(CANDIDATE_INDEXES))
        for e in EXPERIMENTS:
            for qid in e["queries"]:
                self.assertIn(qid, QUERIES, e["id"])
            for design in e["designs"].values():
                self.assertTrue(set(normalize_design(design)["visible"]) <= set(CANDIDATE_INDEXES), e["id"])
            for qid, *_rest, params, _h, _hint in iter_variants(e):
                unknown = set(params) - set(QUERIES[qid]["params"])
                self.assertFalse(unknown, f"{e['id']} {qid}: unknown params {unknown}")

    def test_hints_use_aliases_present_in_query(self):
        for e in EXPERIMENTS:
            for qid in e["queries"]:
                aliases = set(re.findall(r"\bAS (\w+)", QUERIES[qid]["sql"]))
                for hint in e["hints"].values():
                    for a in re.findall(r"\(([^)]*)\)", hint):
                        for alias in [x.strip() for x in a.split(",")]:
                            self.assertIn(alias, aliases, f"{e['id']} {qid}: alias {alias}")


if __name__ == "__main__":
    unittest.main()
