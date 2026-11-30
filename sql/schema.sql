-- NHL play-by-play database, DSCI 551 Fall 2026
-- Executed by pipeline/load_mysql.py after it creates and selects the database.
-- Requires MySQL 8.0.20+ (CHECK constraints, EXPLAIN ANALYZE, hash join, NO_INDEX hint).
--
-- Indexes defined here are the BASELINE physical design:
--   * every primary key (InnoDB clusters each table on it)
--   * one plain index per foreign key (InnoDB would create these anyway)
-- Candidate indexes for the experiments live in sql/indexes.sql and are created INVISIBLE.

CREATE TABLE team (
  team_id       SMALLINT UNSIGNED NOT NULL,
  abbrev        CHAR(3)           NOT NULL,
  team_name     VARCHAR(64)       NOT NULL,
  division      VARCHAR(32)       NULL,
  conference    VARCHAR(32)       NULL,
  franchise_id  SMALLINT UNSIGNED NULL,
  PRIMARY KEY (team_id),
  UNIQUE KEY uq_team_abbrev (abbrev)
) ENGINE=InnoDB;

CREATE TABLE player (
  player_id      INT UNSIGNED NOT NULL,
  first_name     VARCHAR(40)  NULL,
  last_name      VARCHAR(40)  NOT NULL,
  position_code  CHAR(1)      NULL,
  shoots_catches CHAR(1)      NULL,
  birth_date     DATE         NULL,
  birth_country  CHAR(3)      NULL,
  PRIMARY KEY (player_id)
) ENGINE=InnoDB;

CREATE TABLE game (
  game_id          INT UNSIGNED      NOT NULL,
  season           INT UNSIGNED      NOT NULL,
  game_type        TINYINT UNSIGNED  NOT NULL,
  game_date        DATE              NOT NULL,
  venue            VARCHAR(80)       NULL,
  home_team_id     SMALLINT UNSIGNED NOT NULL,
  away_team_id     SMALLINT UNSIGNED NOT NULL,
  home_score       TINYINT UNSIGNED  NOT NULL,
  away_score       TINYINT UNSIGNED  NOT NULL,
  last_period_type VARCHAR(3)        NOT NULL,
  PRIMARY KEY (game_id),
  KEY ix_game_home (home_team_id),
  KEY ix_game_away (away_team_id),
  CONSTRAINT fk_game_home FOREIGN KEY (home_team_id) REFERENCES team (team_id),
  CONSTRAINT fk_game_away FOREIGN KEY (away_team_id) REFERENCES team (team_id),
  CONSTRAINT ck_game_teams CHECK (home_team_id <> away_team_id),
  CONSTRAINT ck_game_type CHECK (game_type IN (2, 3))
) ENGINE=InnoDB;

-- Bridge: which players dressed for each game, and for which team that night
-- (handles traded players correctly).
CREATE TABLE game_roster (
  game_id        INT UNSIGNED      NOT NULL,
  player_id      INT UNSIGNED      NOT NULL,
  team_id        SMALLINT UNSIGNED NOT NULL,
  sweater_number TINYINT UNSIGNED  NULL,
  position_code  CHAR(1)           NULL,
  PRIMARY KEY (game_id, player_id),
  KEY ix_gr_player (player_id),
  KEY ix_gr_team (team_id),
  CONSTRAINT fk_gr_game   FOREIGN KEY (game_id)   REFERENCES game (game_id),
  CONSTRAINT fk_gr_player FOREIGN KEY (player_id) REFERENCES player (player_id),
  CONSTRAINT fk_gr_team   FOREIGN KEY (team_id)   REFERENCES team (team_id)
) ENGINE=InnoDB;

-- One row per recorded event. event_id is only unique inside a game, so the key is
-- (game_id, event_id). Because InnoDB clusters on the PK, each game's events sit together.
-- Clock strings are stored as seconds. x/y are normalized so the event owner attacks +x
-- (net at x = +89), which makes "shots from the slot" a single box query.
CREATE TABLE play_event (
  game_id          INT UNSIGNED      NOT NULL,
  event_id         SMALLINT UNSIGNED NOT NULL,
  sort_order       SMALLINT UNSIGNED NOT NULL,
  period           TINYINT UNSIGNED  NOT NULL,
  period_type      VARCHAR(3)        NOT NULL,
  time_in_period_s SMALLINT UNSIGNED NOT NULL,
  situation_code   CHAR(4)           NULL,
  type_desc_key    VARCHAR(24)       NOT NULL,
  detail_key       VARCHAR(40)       NULL,
  owner_team_id    SMALLINT UNSIGNED NULL,
  x_coord          SMALLINT          NULL,
  y_coord          SMALLINT          NULL,
  zone_code        CHAR(1)           NULL,
  PRIMARY KEY (game_id, event_id),
  KEY ix_pe_owner (owner_team_id),
  CONSTRAINT fk_pe_game  FOREIGN KEY (game_id)       REFERENCES game (game_id),
  CONSTRAINT fk_pe_owner FOREIGN KEY (owner_team_id) REFERENCES team (team_id)
) ENGINE=InnoDB;

-- Bridge: the role-specific player fields of the API (shooter, scorer, assists, goalie,
-- hitter, ...) normalized into rows instead of a dozen mostly empty columns.
CREATE TABLE event_player (
  game_id   INT UNSIGNED      NOT NULL,
  event_id  SMALLINT UNSIGNED NOT NULL,
  role      ENUM('shooter','scorer','assist1','assist2','goalie','hitter','hittee',
                 'faceoff_winner','faceoff_loser','blocker','penalized','drawn_by',
                 'served_by','player') NOT NULL,
  player_id INT UNSIGNED      NOT NULL,
  PRIMARY KEY (game_id, event_id, role),
  KEY ix_ep_player (player_id),
  CONSTRAINT fk_ep_event  FOREIGN KEY (game_id, event_id) REFERENCES play_event (game_id, event_id),
  CONSTRAINT fk_ep_player FOREIGN KEY (player_id)         REFERENCES player (player_id)
) ENGINE=InnoDB;

-- Written by the application (Q11). Seeded with synthetic rows for the Q12 experiment.
CREATE TABLE video_note (
  note_id    INT UNSIGNED      NOT NULL AUTO_INCREMENT,
  game_id    INT UNSIGNED      NOT NULL,
  event_id   SMALLINT UNSIGNED NOT NULL,
  analyst    VARCHAR(40)       NOT NULL,
  status     ENUM('open','reviewed') NOT NULL DEFAULT 'open',
  created_at DATETIME          NOT NULL DEFAULT CURRENT_TIMESTAMP,
  note       VARCHAR(500)      NOT NULL,
  PRIMARY KEY (note_id),
  KEY ix_vn_event (game_id, event_id),
  CONSTRAINT fk_vn_event FOREIGN KEY (game_id, event_id)
    REFERENCES play_event (game_id, event_id) ON DELETE CASCADE
) ENGINE=InnoDB;
