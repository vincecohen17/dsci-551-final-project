"""The query workload: single source of truth for the app, the experiments and sql/queries.sql.

Each entry: title, question (the real-world question it answers), owner, sql, default params.
`/*HINT*/` marks where an optimizer hint can be inserted (see db.prepare_sql).
Defaults: team_id 10 = Toronto Maple Leafs, game 2024020001 = 2024-25 season opener.
"""

QUERIES = {}


def _q(qid, title, question, owner, sql, params=None, kind="select", workload=True):
    QUERIES[qid] = {
        "id": qid, "title": title, "question": question, "owner": owner,
        "sql": sql.strip(), "params": params or {}, "kind": kind, "workload": workload,
    }


# ------------------------------------------------------------------ Member B: Q1-Q5
_q("Q1", "Game timeline",
   "What happened in game X, in order? (its last 50 events, newest first)",
   "B", """
SELECT /*HINT*/ pe.event_id, pe.sort_order, pe.period, pe.time_in_period_s,
       pe.type_desc_key, pe.detail_key, pe.owner_team_id, pe.x_coord, pe.y_coord
FROM play_event AS pe
WHERE pe.game_id = %(game_id)s
ORDER BY pe.sort_order DESC
LIMIT 50""", {"game_id": 2024020001})

_q("Q2", "Late third-period events",
   "Which goals were scored in the last two minutes of the third period, closest to the buzzer first?",
   "B", """
SELECT /*HINT*/ pe.game_id, pe.event_id, pe.time_in_period_s, pe.situation_code, pe.owner_team_id
FROM play_event AS pe
WHERE pe.type_desc_key = %(event_type)s
  AND pe.period = 3
  AND pe.time_in_period_s >= %(min_time_s)s
ORDER BY pe.time_in_period_s DESC""", {"event_type": "goal", "min_time_s": 1080})

_q("Q3", "Shots from an area of the ice",
   "Which shots were taken from a given x/y box (for example the inner slot)?",
   "B", """
SELECT /*HINT*/ pe.game_id, pe.event_id, pe.detail_key AS shot_type, pe.x_coord, pe.y_coord
FROM play_event AS pe
WHERE pe.type_desc_key = %(event_type)s
  AND pe.x_coord BETWEEN %(x_min)s AND %(x_max)s
  AND pe.y_coord BETWEEN %(y_min)s AND %(y_max)s""",
   {"event_type": "shot-on-goal", "x_min": 69, "x_max": 89, "y_min": -22, "y_max": 22})

_q("Q4", "Team's overtime and shootout games",
   "Which of team T's games between two dates went to overtime or a shootout, newest first?",
   "B", """
SELECT /*HINT*/ g.game_id, g.game_date, g.home_team_id, g.away_team_id,
       g.home_score, g.away_score, g.last_period_type
FROM game AS g
WHERE (g.home_team_id = %(team_id)s OR g.away_team_id = %(team_id)s)
  AND g.game_date BETWEEN %(date_from)s AND %(date_to)s
  AND g.last_period_type IN ('OT', 'SO')
ORDER BY g.game_date DESC""", {"team_id": 10, "date_from": "2023-10-01", "date_to": "2025-06-30"})

_q("Q4_UNION", "Q4 rewritten as UNION ALL",
   "Same question as Q4, with the OR split into two index-friendly branches. "
   "(In MySQL a trailing ORDER BY after an unparenthesized UNION sorts the whole result.)",
   "B", """
SELECT /*HINT*/ g.game_id, g.game_date, g.home_team_id, g.away_team_id,
       g.home_score, g.away_score, g.last_period_type
FROM game AS g
WHERE g.home_team_id = %(team_id)s
  AND g.game_date BETWEEN %(date_from)s AND %(date_to)s
  AND g.last_period_type IN ('OT', 'SO')
UNION ALL
SELECT /*HINT*/ g.game_id, g.game_date, g.home_team_id, g.away_team_id,
       g.home_score, g.away_score, g.last_period_type
FROM game AS g
WHERE g.away_team_id = %(team_id)s
  AND g.game_date BETWEEN %(date_from)s AND %(date_to)s
  AND g.last_period_type IN ('OT', 'SO')
ORDER BY game_date DESC""", {"team_id": 10, "date_from": "2023-10-01", "date_to": "2025-06-30"},
   workload=False)

_q("Q5", "Player search",
   "Which players' last names match a search term?",
   "B", """
SELECT /*HINT*/ p.player_id, p.first_name, p.last_name, p.position_code, p.birth_country
FROM player AS p
WHERE p.last_name LIKE %(pattern)s
ORDER BY p.last_name, p.first_name""", {"pattern": "Mc%"})

# ------------------------------------------------------------------ Member C: Q6-Q10
_q("Q6", "Team's top goal scorers",
   "Who were team X's top 10 goal scorers in a season (regular season)?",
   "C", """
SELECT /*HINT*/ p.player_id, p.first_name, p.last_name, COUNT(*) AS goals
FROM game AS g
JOIN play_event AS pe ON pe.game_id = g.game_id
JOIN event_player AS ep ON ep.game_id = pe.game_id AND ep.event_id = pe.event_id
JOIN player AS p ON p.player_id = ep.player_id
WHERE g.season BETWEEN %(season_from)s AND %(season_to)s
  AND g.game_type = 2
  AND pe.type_desc_key = 'goal'
  AND pe.period_type <> 'SO'
  AND pe.owner_team_id = %(team_id)s
  AND ep.role = 'scorer'
GROUP BY p.player_id, p.first_name, p.last_name
ORDER BY goals DESC, p.last_name
LIMIT 10""", {"team_id": 10, "season_from": 20242025, "season_to": 20242025})

_q("Q7", "Shots and goals per team per month",
   "How many shots on goal and goals did each team record per month?",
   "C", """
SELECT /*HINT*/ t.abbrev AS team, DATE_FORMAT(g.game_date, '%%Y-%%m') AS month,
       SUM(pe.type_desc_key IN ('shot-on-goal', 'goal')) AS shots_on_goal,
       SUM(pe.type_desc_key = 'goal') AS goals
FROM play_event AS pe
JOIN game AS g ON g.game_id = pe.game_id
JOIN team AS t ON t.team_id = pe.owner_team_id
WHERE pe.type_desc_key IN ('shot-on-goal', 'goal')
  AND pe.period_type <> 'SO'
  AND g.season = %(season)s
GROUP BY t.abbrev, month
ORDER BY t.abbrev, month""", {"season": 20242025})

_q("Q8", "Players traded mid-season",
   "Which players dressed for two or more teams in one season?",
   "C", """
SELECT /*HINT*/ gr.player_id, p.first_name, p.last_name,
       COUNT(DISTINCT gr.team_id) AS teams,
       GROUP_CONCAT(DISTINCT t.abbrev ORDER BY t.abbrev) AS team_list
FROM game_roster AS gr
JOIN game AS g ON g.game_id = gr.game_id
JOIN player AS p ON p.player_id = gr.player_id
JOIN team AS t ON t.team_id = gr.team_id
WHERE g.season = %(season)s
GROUP BY gr.player_id, p.first_name, p.last_name
HAVING teams >= 2
ORDER BY teams DESC, p.last_name""", {"season": 20242025})

_q("Q9", "Shooting percentage by shot type and strength",
   "What is the shooting percentage for each shot type in each strength situation?",
   "C", """
SELECT /*HINT*/ pe.detail_key AS shot_type, pe.situation_code,
       SUM(pe.type_desc_key = 'goal') AS goals,
       COUNT(*) AS shots_on_goal,
       ROUND(100 * SUM(pe.type_desc_key = 'goal') / COUNT(*), 1) AS shooting_pct
FROM play_event AS pe
WHERE pe.type_desc_key IN ('shot-on-goal', 'goal')
  AND pe.period_type <> 'SO'
  AND pe.detail_key IS NOT NULL
GROUP BY pe.detail_key, pe.situation_code
HAVING shots_on_goal >= %(min_shots)s
ORDER BY shot_type, shots_on_goal DESC""", {"min_shots": 200})

_q("Q10", "Scorer-assist pairs",
   "Which scorer-and-assister pairs combined on the most goals?",
   "C", """
SELECT /*HINT*/ s.player_id AS scorer_id, ps.first_name AS scorer_first, ps.last_name AS scorer_last,
       a.player_id AS assister_id, pa.first_name AS assister_first, pa.last_name AS assister_last,
       COUNT(*) AS goals_together
FROM event_player AS s
JOIN event_player AS a
  ON a.game_id = s.game_id AND a.event_id = s.event_id AND a.role IN ('assist1', 'assist2')
JOIN player AS ps ON ps.player_id = s.player_id
JOIN player AS pa ON pa.player_id = a.player_id
WHERE s.role = 'scorer'
GROUP BY s.player_id, ps.first_name, ps.last_name, a.player_id, pa.first_name, pa.last_name
ORDER BY goals_together DESC
LIMIT %(top_n)s""", {"top_n": 20})

# ------------------------------------------------------------------ Member A: Q11-Q12
_q("Q11_INSERT", "Record a video-review note",
   "Record a video-review note on a play.",
   "A", """
INSERT INTO video_note (game_id, event_id, analyst, status, note)
VALUES (%(game_id)s, %(event_id)s, %(analyst)s, 'open', %(note)s)""",
   {"game_id": 2024020001, "event_id": 0, "analyst": "demo", "note": "Check the zone entry"},
   kind="write", workload=False)

_q("Q11_UPDATE", "Mark a note reviewed",
   "Mark a video-review note as reviewed.",
   "A", """
UPDATE video_note SET status = 'reviewed' WHERE note_id = %(note_id)s""",
   {"note_id": 1}, kind="write", workload=False)

_q("Q12", "Open notes on recent goals",
   "Which open video notes are attached to goals from the most recent games?",
   "A", """
SELECT /*HINT*/ vn.note_id, g.game_date, vn.game_id, vn.event_id, pe.period, pe.time_in_period_s,
       vn.analyst, vn.note, vn.created_at
FROM video_note AS vn
JOIN play_event AS pe ON pe.game_id = vn.game_id AND pe.event_id = vn.event_id
JOIN game AS g ON g.game_id = vn.game_id
WHERE vn.status = 'open'
  AND pe.type_desc_key = 'goal'
ORDER BY g.game_date DESC, vn.created_at DESC
LIMIT %(top_n)s""", {"top_n": 25})

# ------------------------------------------------------------------ experiment-only variants
_q("Q1_SK", "Q1 on the surrogate-key table",
   "Same as Q1, against play_event_sk (clustered on an AUTO_INCREMENT id).",
   "A", """
SELECT /*HINT*/ pe.event_id, pe.sort_order, pe.period, pe.time_in_period_s,
       pe.type_desc_key, pe.detail_key, pe.owner_team_id, pe.x_coord, pe.y_coord
FROM play_event_sk AS pe
WHERE pe.game_id = %(game_id)s
ORDER BY pe.sort_order DESC
LIMIT 50""", {"game_id": 2024020001}, workload=False)

_q("Q13", "Shot attempts by distance (full list)",
   "Every unblocked shot attempt ranked by distance from the net (feeds a distance distribution).",
   "C", """
SELECT /*HINT*/ pe.game_id, pe.event_id, pe.type_desc_key, pe.detail_key, pe.x_coord, pe.y_coord,
       ROUND(SQRT(POW(89 - pe.x_coord, 2) + POW(pe.y_coord, 2)), 1) AS distance_ft
FROM play_event AS pe
WHERE pe.type_desc_key IN ('shot-on-goal', 'missed-shot', 'goal')
  AND pe.x_coord IS NOT NULL
ORDER BY distance_ft, pe.game_id, pe.event_id""", {}, workload=False)

_q("Q13_TOP", "Closest 100 shot attempts",
   "The 100 unblocked shot attempts taken closest to the net.",
   "C", """
SELECT /*HINT*/ pe.game_id, pe.event_id, pe.type_desc_key, pe.detail_key, pe.x_coord, pe.y_coord,
       ROUND(SQRT(POW(89 - pe.x_coord, 2) + POW(pe.y_coord, 2)), 1) AS distance_ft
FROM play_event AS pe
WHERE pe.type_desc_key IN ('shot-on-goal', 'missed-shot', 'goal')
  AND pe.x_coord IS NOT NULL
ORDER BY distance_ft, pe.game_id, pe.event_id
LIMIT 100""", {}, workload=False)


WORKLOAD_IDS = [qid for qid, q in QUERIES.items() if q["workload"]]
