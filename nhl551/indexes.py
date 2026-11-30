"""Candidate secondary indexes for the physical-design experiments.

All candidates are created INVISIBLE (MySQL 8). The optimizer ignores an invisible index,
but it still exists and is maintained, so an experiment can switch designs instantly with
ALTER TABLE ... ALTER INDEX ... VISIBLE | INVISIBLE instead of dropping and rebuilding.

Reminder for the analysis: every InnoDB secondary index entry also stores the primary key
columns. So an index on play_event (a, b) really stores (a, b, game_id, event_id), and an
index on game_roster (player_id, team_id) also carries game_id.
"""

# name -> (table, column list, purpose)
CANDIDATE_INDEXES = {
    # play_event: filtering and ordering (Member B, Q1-Q5)
    "idx_pe_game_sort": ("play_event", "game_id, sort_order",
                         "Q1: one game's events as a range that is already in sort_order"),
    "idx_pe_type": ("play_event", "type_desc_key",
                    "Q2/Q9: single-column, low-cardinality (about 15 event types)"),
    "idx_pe_period": ("play_event", "period",
                      "Q2: single-column, very low cardinality"),
    "idx_pe_type_period_time": ("play_event", "type_desc_key, period, time_in_period_s",
                                "Q2: two equalities then the range/sort column"),
    "idx_pe_period_time_type": ("play_event", "period, time_in_period_s, type_desc_key",
                                "Q2: same columns, range column in the middle"),
    "idx_pe_xy": ("play_event", "x_coord, y_coord",
                  "Q3: two range columns, x first"),
    "idx_pe_yx": ("play_event", "y_coord, x_coord",
                  "Q3: two range columns, y first"),
    "idx_pe_type_xy": ("play_event", "type_desc_key, x_coord, y_coord",
                       "Q3: equality on type, then the x range"),
    "idx_pe_type_owner": ("play_event", "type_desc_key, owner_team_id, period_type",
                          "Q6/Q7: goals or shots of one team; covering for Q7's play_event side"),
    "idx_pe_shot_cover": ("play_event", "type_desc_key, detail_key, situation_code, period_type",
                          "Q9: covering index, no table rows read"),
    # game
    "idx_g_home_date": ("game", "home_team_id, game_date", "Q4: home side of the OR, ordered by date"),
    "idx_g_away_date": ("game", "away_team_id, game_date", "Q4: away side of the OR, ordered by date"),
    # player
    "idx_p_name": ("player", "last_name, first_name", "Q5: prefix LIKE and ORDER BY last, first"),
    # bridges (Member C, Q6-Q10)
    "idx_gr_player_team": ("game_roster", "player_id, team_id",
                           "Q8: covering (game_id rides along as the PK suffix)"),
    "idx_ep_role_player": ("event_player", "role, player_id",
                           "Q6/Q10: all scorers or all assisters as one range"),
    # application table
    "idx_vn_status": ("video_note", "status", "Q12: open notes only"),
}

# Starting recommendation for the final design. Confirm or change it once the
# experiment results are in, then report it as "indexes implemented".
FINAL_DESIGN = [
    "idx_pe_game_sort",
    "idx_pe_type_period_time",
    "idx_pe_type_xy",
    "idx_pe_type_owner",
    "idx_pe_shot_cover",
    "idx_g_home_date",
    "idx_g_away_date",
    "idx_p_name",
    "idx_gr_player_team",
    "idx_ep_role_player",
    "idx_vn_status",
]


def create_sql(name: str) -> str:
    table, cols, _ = CANDIDATE_INDEXES[name]
    return f"CREATE INDEX {name} ON {table} ({cols}) INVISIBLE"


def visibility_sql(name: str, visible: bool) -> str:
    table = CANDIDATE_INDEXES[name][0]
    return f"ALTER TABLE {table} ALTER INDEX {name} {'VISIBLE' if visible else 'INVISIBLE'}"
