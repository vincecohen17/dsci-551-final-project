# Experiment results

server_ms = top-level 'actual time' from EXPLAIN ANALYZE (no network). median_ms = client wall time incl. fetching rows, median of warm runs. Counters are for one execution.


## E8 · External merge sort: sort_buffer_size vs. Sort_merge_passes; LIMIT -> top-N  (owner: Member C)

**What to look for:** ORDER BY a computed distance cannot use any index, so MySQL always sorts. Sorting ~250K+ rows: small buffers -> many sorted runs merged from disk (Sort_merge_passes > 0), passes shrink as the buffer grows, 0 when it fits. Q13_TOP (LIMIT 100) uses a priority queue: 0 merge passes at any size. Compare server_ms (EXPLAIN ANALYZE); client time includes row transfer.

| query | params | hint | design | rows | server_ms | median_ms | plan | rnd_next | key/next/prev | merge_passes | tmp_disk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q13 | default | optimizer | sort_buffer 32KB | 243598 | 23871.0 | 30898.7 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 76 | 0 |
| Q13 | default | optimizer | sort_buffer 256KB (default) | 243598 | 19350.0 | 37007.53 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 10 | 0 |
| Q13 | default | optimizer | sort_buffer 2MB | 243598 | 19122.0 | 21963.02 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 1 | 0 |
| Q13 | default | optimizer | sort_buffer 64MB | 243598 | 33760.0 | 31836.01 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 0 | 0 |
| Q13_TOP | default | optimizer | sort_buffer 32KB | 100 | 17946.0 | 20323.86 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 0 | 0 |
| Q13_TOP | default | optimizer | sort_buffer 256KB (default) | 100 | 20625.0 | 17586.76 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 0 | 0 |
| Q13_TOP | default | optimizer | sort_buffer 2MB | 100 | 21375.0 | 20549.56 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 0 | 0 |
| Q13_TOP | default | optimizer | sort_buffer 64MB | 100 | 20971.0 | 18295.46 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 0 | 0 |

## Index sizes (MB)

| table | index | MB |
| --- | --- | --- |
| event_player | PRIMARY | 111.67 |
| event_player | idx_ep_role_player | 29.56 |
| event_player | ix_ep_player | 53.63 |
| game | PRIMARY | 0.20 |
| game | idx_g_away_date | 0.06 |
| game | idx_g_home_date | 0.06 |
| game | ix_game_away | 0.06 |
| game | ix_game_home | 0.06 |
| game_roster | PRIMARY | 4.52 |
| game_roster | idx_gr_player_team | 2.52 |
| game_roster | ix_gr_player | 2.52 |
| game_roster | ix_gr_team | 2.52 |
| play_event | PRIMARY | 136.72 |
| play_event | idx_pe_game_sort | 17.55 |
| play_event | idx_pe_period | 14.52 |
| play_event | idx_pe_period_time_type | 26.56 |
| play_event | idx_pe_shot_cover | 38.61 |
| play_event | idx_pe_type | 23.56 |
| play_event | idx_pe_type_owner | 29.58 |
| play_event | idx_pe_type_period_time | 26.56 |
| play_event | idx_pe_type_xy | 27.56 |
| play_event | idx_pe_xy | 18.55 |
| play_event | idx_pe_yx | 18.55 |
| play_event | ix_pe_owner | 30.58 |
| play_event_sk | PRIMARY | 63.59 |
| play_event_sk | uq_sk_game_event | 28.58 |
| player | PRIMARY | 0.09 |
| player | idx_p_name | 0.05 |
| team | PRIMARY | 0.02 |
| team | uq_team_abbrev | 0.02 |
| video_note | PRIMARY | 1.52 |
| video_note | idx_vn_status | 0.08 |
| video_note | ix_vn_event | 0.14 |