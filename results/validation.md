# Database validation

## Row counts and size
| table_name   |   row_count |   data_mb |   index_mb |
|:-------------|------------:|----------:|-----------:|
| team         |          33 |       0   |        0   |
| player       |        1212 |       0.1 |        0   |
| game         |        2798 |       0.2 |        0.3 |
| game_roster  |      111901 |       4.5 |        7.5 |
| play_event   |      897309 |     136.7 |      272.2 |
| event_player |     1417191 |     111.7 |       83.2 |
| video_note   |        5000 |       1.5 |        0.2 |

Total: 2,435,444 rows, 618.1 MB (data + indexes; InnoDB sizes are page-based estimates)

## Games by season and type
|   season | game_type   |   games |   overtime |   shootout |
|---------:|:------------|--------:|-----------:|-----------:|
| 20232024 | playoff     |      88 |         16 |          0 |
| 20232024 | regular     |    1312 |        190 |         82 |
| 20242025 | playoff     |      86 |         20 |          0 |
| 20242025 | regular     |    1312 |        194 |         77 |

## Events per game
|   min_events |   avg_events |   max_events |
|-------------:|-------------:|-------------:|
|          232 |          321 |          549 |

## Event-type skew (selectivity of type_desc_key)
| type_desc_key       |   events |   pct |
|:--------------------|---------:|------:|
| faceoff             |   159011 | 17.72 |
| shot-on-goal        |   146988 | 16.38 |
| hit                 |   129233 | 14.4  |
| stoppage            |   124894 | 13.92 |
| blocked-shot        |    95216 | 10.61 |
| missed-shot         |    79234 |  8.83 |
| giveaway            |    63594 |  7.09 |
| takeaway            |    32953 |  3.67 |
| penalty             |    20460 |  2.28 |
| goal                |    17376 |  1.94 |
| period-start        |     9141 |  1.02 |
| period-end          |     9140 |  1.02 |
| delayed-penalty     |     7092 |  0.79 |
| game-end            |     2798 |  0.31 |
| shootout-complete   |      159 |  0.02 |
| failed-shot-attempt |       20 |  0    |

## Goals vs. final score
2,798 of 2,798 games match (regulation + OT goal events, plus 1 for the shootout winner).


## Foreign-key orphan checks
| check                      |   orphans |
|:---------------------------|----------:|
| event_player -> player     |         0 |
| event_player -> play_event |         0 |
| play_event -> game         |         0 |
| play_event.owner -> team   |         0 |
| game_roster -> player      |         0 |
| game_roster -> team        |         0 |
