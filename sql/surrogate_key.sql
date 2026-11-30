-- Experiment E13: composite clustered key vs. surrogate AUTO_INCREMENT key.
-- Same rows as play_event, but clustered on an AUTO_INCREMENT id.
-- Rows are inserted in "live arrival" order (all games of a night interleaved by
-- sort_order), the way a real-time ingest would write them. That scatters one game's
-- events across many pages, which is what the composite (game_id, event_id) key avoids.

DROP TABLE IF EXISTS play_event_sk;

CREATE TABLE play_event_sk (
  sk_id            INT UNSIGNED      NOT NULL AUTO_INCREMENT,
  game_id          INT UNSIGNED      NOT NULL,
  event_id         INT UNSIGNED      NOT NULL,
  sort_order       INT UNSIGNED      NOT NULL,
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
  PRIMARY KEY (sk_id),
  UNIQUE KEY uq_sk_game_event (game_id, event_id)
) ENGINE=InnoDB;

INSERT INTO play_event_sk
  (game_id, event_id, sort_order, period, period_type, time_in_period_s, situation_code,
   type_desc_key, detail_key, owner_team_id, x_coord, y_coord, zone_code)
SELECT pe.game_id, pe.event_id, pe.sort_order, pe.period, pe.period_type, pe.time_in_period_s,
       pe.situation_code, pe.type_desc_key, pe.detail_key, pe.owner_team_id,
       pe.x_coord, pe.y_coord, pe.zone_code
FROM play_event AS pe
JOIN game AS g ON g.game_id = pe.game_id
ORDER BY g.game_date, pe.sort_order, pe.game_id;

ANALYZE TABLE play_event_sk;
