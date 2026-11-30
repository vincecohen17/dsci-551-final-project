"""Step 4: check the loaded database and write results/validation.md.

    python -m pipeline.validate

Covers: exact row counts, on-disk size per table, games per season and type, events per
game, event-type skew (drives the selectivity experiments), the goals-vs-final-score
check, and foreign-key orphan checks.
"""
from nhl551 import config, db

SCORE_CHECK = """
SELECT g.game_id, g.game_date, g.last_period_type, g.home_score, g.away_score,
       SUM(pe.type_desc_key = 'goal' AND pe.period_type <> 'SO' AND pe.owner_team_id = g.home_team_id)
         + (g.last_period_type = 'SO' AND g.home_score > g.away_score) AS home_from_events,
       SUM(pe.type_desc_key = 'goal' AND pe.period_type <> 'SO' AND pe.owner_team_id = g.away_team_id)
         + (g.last_period_type = 'SO' AND g.away_score > g.home_score) AS away_from_events
FROM game AS g
LEFT JOIN play_event AS pe ON pe.game_id = g.game_id
GROUP BY g.game_id, g.game_date, g.last_period_type, g.home_score, g.away_score
HAVING home_from_events <> g.home_score OR away_from_events <> g.away_score
ORDER BY g.game_id
"""

ORPHANS = {
    "event_player -> player": """SELECT COUNT(*) AS n FROM event_player ep
        LEFT JOIN player p ON p.player_id = ep.player_id WHERE p.player_id IS NULL""",
    "event_player -> play_event": """SELECT COUNT(*) AS n FROM event_player ep
        LEFT JOIN play_event pe ON pe.game_id = ep.game_id AND pe.event_id = ep.event_id
        WHERE pe.game_id IS NULL""",
    "play_event -> game": """SELECT COUNT(*) AS n FROM play_event pe
        LEFT JOIN game g ON g.game_id = pe.game_id WHERE g.game_id IS NULL""",
    "play_event.owner -> team": """SELECT COUNT(*) AS n FROM play_event pe
        LEFT JOIN team t ON t.team_id = pe.owner_team_id
        WHERE pe.owner_team_id IS NOT NULL AND t.team_id IS NULL""",
    "game_roster -> player": """SELECT COUNT(*) AS n FROM game_roster gr
        LEFT JOIN player p ON p.player_id = gr.player_id WHERE p.player_id IS NULL""",
    "game_roster -> team": """SELECT COUNT(*) AS n FROM game_roster gr
        LEFT JOIN team t ON t.team_id = gr.team_id WHERE t.team_id IS NULL""",
}

TABLES = ["team", "player", "game", "game_roster", "play_event", "event_player", "video_note"]


def md_table(df):
    try:
        return df.to_markdown(index=False)  # needs the tabulate package
    except ImportError:
        return "```\n" + df.to_string(index=False) + "\n```"


def main():
    conn = db.get_conn()
    out = ["# Database validation\n"]

    counts = db.fetch_df(conn, " UNION ALL ".join(
        f"SELECT '{t}' AS table_name, COUNT(*) AS row_count FROM {t}" for t in TABLES))
    sizes = db.fetch_df(conn, """
        SELECT TABLE_NAME AS table_name,
               ROUND(DATA_LENGTH / 1048576, 1) AS data_mb,
               ROUND(INDEX_LENGTH / 1048576, 1) AS index_mb
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE'""")
    summary = counts.merge(sizes, on="table_name", how="left")
    out += ["## Row counts and size", md_table(summary),
            f"\nTotal: {int(summary.row_count.sum()):,} rows, "
            f"{summary.data_mb.sum() + summary.index_mb.sum():.1f} MB (data + indexes; "
            "InnoDB sizes are page-based estimates)\n"]

    out += ["## Games by season and type", md_table(db.fetch_df(conn, """
        SELECT season, IF(game_type = 2, 'regular', 'playoff') AS game_type, COUNT(*) AS games,
               SUM(last_period_type = 'OT') AS overtime, SUM(last_period_type = 'SO') AS shootout
        FROM game GROUP BY season, game_type ORDER BY season, game_type""")), ""]

    out += ["## Events per game", md_table(db.fetch_df(conn, """
        SELECT MIN(n) AS min_events, ROUND(AVG(n)) AS avg_events, MAX(n) AS max_events
        FROM (SELECT game_id, COUNT(*) AS n FROM play_event GROUP BY game_id) AS x""")), ""]

    out += ["## Event-type skew (selectivity of type_desc_key)", md_table(db.fetch_df(conn, """
        SELECT type_desc_key, COUNT(*) AS events,
               ROUND(100 * COUNT(*) / (SELECT COUNT(*) FROM play_event), 2) AS pct
        FROM play_event GROUP BY type_desc_key ORDER BY events DESC""")), ""]

    bad = db.fetch_df(conn, SCORE_CHECK)
    n_games = int(db.fetch_all(conn, "SELECT COUNT(*) AS n FROM game")[0]["n"])
    out += ["## Goals vs. final score",
            f"{n_games - len(bad):,} of {n_games:,} games match "
            "(regulation + OT goal events, plus 1 for the shootout winner).",
            md_table(bad.head(20)) if len(bad) else "", ""]

    orphan_rows = [{"check": k, "orphans": int(db.fetch_all(conn, q)[0]["n"])} for k, q in ORPHANS.items()]
    import pandas as pd
    out += ["## Foreign-key orphan checks", md_table(pd.DataFrame(orphan_rows)), ""]

    text = "\n".join(out)
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (config.RESULTS_DIR / "validation.md").write_text(text, encoding="utf-8")
    print(text)
    print("\nwritten to results/validation.md")


if __name__ == "__main__":
    main()
