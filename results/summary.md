# Experiment results

server_ms = top-level 'actual time' from EXPLAIN ANALYZE (no network). median_ms = client wall time incl. fetching rows, median of warm runs. Counters are for one execution.


## E1 · Q1 game timeline: clustered PK range + filesort vs. index-provided order  (owner: Member B)

**What to look for:** pk_only: ref on PRIMARY, then 'Using filesort' on ~330 rows (internal sort). game_sort: 'Backward index scan', no filesort, reads stop after 50 rows (compare Handler_read_prev/next).

| query | params | hint | design | rows | server_ms | median_ms | plan | rnd_next | key/next/prev | merge_passes | tmp_disk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q1 | default | optimizer | pk_only | 50 | 0.315 | 1.03 | `pe:ref/PRIMARY/rows=349/Using filesort` | 0 | 1/349/0 | 0 | 0 |
| Q1 | default | optimizer | game_sort | 50 | 0.14 | 0.8 | `pe:ref/idx_pe_game_sort/rows=349/Backward index scan` | 0 | 1/0/49 | 0 | 0 |

## E2 · Q2 late goals: single-column vs. composite indexes, column order, selectivity  (owner: Member B)

**What to look for:** none/period: full scan (type ALL) + filesort. type: ref, still filesort, and for faceoff the optimizer may prefer a full scan. type_period_time: range on time after two equalities, rows come out in index order (Backward index scan, no filesort). period_time_type: only period+time can seek; type is checked by ICP ('Using index condition').

| query | params | hint | design | rows | server_ms | median_ms | plan | rnd_next | key/next/prev | merge_passes | tmp_disk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q2 | goal (selective) | optimizer | none | 1217 | 278.0 | 291.44 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 0 | 0 |
| Q2 | faceoff (unselective) | optimizer | none | 5901 | 600.0 | 598.69 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 1 | 0 |
| Q2 | goal (selective) | optimizer | type | 1217 | 87.5 | 57.66 | `pe:ref/idx_pe_type/rows=32660/Using where; Using filesort` | 0 | 1/17376/0 | 0 | 0 |
| Q2 | faceoff (unselective) | optimizer | type | 5901 | 225.0 | 209.66 | `pe:ref/idx_pe_type/rows=334818/Using where; Using filesort` | 0 | 1/159011/0 | 1 | 0 |
| Q2 | goal (selective) | optimizer | period | 1217 | 292.0 | 317.05 | `pe:ref/idx_pe_period/rows=504060/Using where; Using filesort` | 0 | 1/285935/0 | 0 | 0 |
| Q2 | faceoff (unselective) | optimizer | period | 5901 | 756.0 | 565.91 | `pe:ref/idx_pe_period/rows=504060/Using where; Using filesort` | 0 | 1/285935/0 | 1 | 0 |
| Q2 | goal (selective) | optimizer | type_period_time | 1217 | 4.82 | 7.45 | `pe:range/idx_pe_type_period_time/rows=1217/Using index condition; Backward index scan` | 0 | 1/0/1217 | 0 | 0 |
| Q2 | faceoff (unselective) | optimizer | type_period_time | 5901 | 9.08 | 16.9 | `pe:range/idx_pe_type_period_time/rows=5901/Using index condition; Backward index scan` | 0 | 1/0/5901 | 0 | 0 |
| Q2 | goal (selective) | optimizer | period_time_type | 1217 | 11.1 | 14.19 | `pe:range/idx_pe_period_time_type/rows=73072/Using index condition; Backward index scan; Using MRR` | 0 | 1/0/1217 | 0 | 0 |
| Q2 | faceoff (unselective) | optimizer | period_time_type | 5901 | 12.5 | 18.86 | `pe:range/idx_pe_period_time_type/rows=73722/Using index condition; Backward index scan; Using MRR` | 0 | 1/0/5901 | 0 | 0 |

## E3 · Q3 shot box: two range predicates on a composite B+ tree index  (owner: Member B)

**What to look for:** xy: key_len covers only x_coord, y is filtered by ICP; every event type in the x range is read. yx: same story with y. type_xy: equality then x range, far fewer rows. Wide box: optimizer may drop the index for a full scan.

| query | params | hint | design | rows | server_ms | median_ms | plan | rnd_next | key/next/prev | merge_passes | tmp_disk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q3 | inner slot | optimizer | none | 48666 | 325.0 | 265.03 | `pe:ALL/-/rows=1008121/Using where` | 897310 | 1/0/0 | 0 | 0 |
| Q3 | whole offensive zone | optimizer | none | 138595 | 265.0 | 378.7 | `pe:ALL/-/rows=1008121/Using where` | 897310 | 1/0/0 | 0 | 0 |
| Q3 | inner slot | optimizer | xy | 48666 | 246.0 | 272.56 | `pe:ALL/-/rows=1008121/Using where` | 897310 | 1/0/0 | 0 | 0 |
| Q3 | whole offensive zone | optimizer | xy | 138595 | 255.0 | 386.06 | `pe:ALL/-/rows=1008121/Using where` | 897310 | 1/0/0 | 0 | 0 |
| Q3 | inner slot | optimizer | yx | 48666 | 249.0 | 259.32 | `pe:ALL/-/rows=1008121/Using where` | 897310 | 1/0/0 | 0 | 0 |
| Q3 | whole offensive zone | optimizer | yx | 138595 | 264.0 | 390.2 | `pe:ALL/-/rows=1008121/Using where` | 897310 | 1/0/0 | 0 | 0 |
| Q3 | inner slot | optimizer | type_xy | 48666 | 76.8 | 132.48 | `pe:range/idx_pe_type_xy/rows=118700/Using index condition` | 0 | 1/48666/0 | 0 | 0 |
| Q3 | whole offensive zone | optimizer | type_xy | 138595 | 275.0 | 386.84 | `pe:range/idx_pe_type_xy/rows=279202/Using index condition` | 0 | 1/138595/0 | 0 | 0 |

## E4 · Q4 OR across two columns: index merge vs. UNION ALL rewrite  (owner: Member B)

**What to look for:** Q4 with the FK indexes: 'index_merge' + 'Using union(...)' then filesort, or a full scan (game has only ~2,800 rows). UNION ALL: each branch is a ref/range on its own index. Small table: talk about the plan, not the ms.

| query | params | hint | design | rows | server_ms | median_ms | plan | rnd_next | key/next/prev | merge_passes | tmp_disk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q4 | two seasons | optimizer | fk_single | 44 | 0.843 | 4.38 | `g:index_merge/ix_game_home,ix_game_away/rows=181/Using union(ix_game_home,ix_game_away); Using where; Using filesort` | 0 | 186/184/0 | 0 | 0 |
| Q4 | one month | optimizer | fk_single | 2 | 0.472 | 0.76 | `g:index_merge/ix_game_home,ix_game_away/rows=181/Using union(ix_game_home,ix_game_away); Using where; Using filesort` | 0 | 186/184/0 | 0 | 0 |
| Q4 | two seasons | optimizer | composite_date | 44 | 1.05 | 2.52 | `g:index_merge/ix_game_home,ix_game_away/rows=181/Using union(ix_game_home,ix_game_away); Using where; Using filesort` | 0 | 186/184/0 | 0 | 0 |
| Q4 | one month | optimizer | composite_date | 2 | 0.569 | 1.43 | `g:index_merge/ix_game_home,ix_game_away/rows=181/Using union(ix_game_home,ix_game_away); Using where; Using filesort` | 0 | 186/184/0 | 0 | 0 |
| Q4_UNION | two seasons | optimizer | fk_single | 44 | 0.832 | 2.66 | `g:ref/ix_game_home/rows=92/Using where \| g:ref/ix_game_away/rows=92/Using where \| <union1,2>:ALL/-/rows=None/Using temporary; Using filesort` | 45 | 2/184/0 | 0 | 0 |
| Q4_UNION | one month | optimizer | fk_single | 2 | 0.696 | 1.0 | `g:ref/ix_game_home/rows=92/Using where \| g:ref/ix_game_away/rows=92/Using where \| <union1,2>:ALL/-/rows=None/Using temporary; Using filesort` | 3 | 2/184/0 | 0 | 0 |
| Q4_UNION | two seasons | optimizer | composite_date | 44 | 1.19 | 3.55 | `g:ref/ix_game_home/rows=92/Using where \| g:ref/ix_game_away/rows=92/Using where \| <union1,2>:ALL/-/rows=None/Using temporary; Using filesort` | 45 | 2/184/0 | 0 | 0 |
| Q4_UNION | one month | optimizer | composite_date | 2 | 0.0783 | 0.66 | `g:range/idx_g_home_date/rows=8/Using index condition; Using where \| g:range/idx_g_away_date/rows=5/Using index condition; Using where \| <union1,2>:ALL/-/rows=None/Using temporary; Using filesort` | 3 | 2/13/0 | 0 | 0 |

## E5 · Q5 name search: prefix LIKE vs. leading wildcard  (owner: Member B)

**What to look for:** prefix: range on idx_p_name and no filesort (index order = ORDER BY). leading wildcard: the B+ tree cannot seek, so full scan + filesort.

| query | params | hint | design | rows | server_ms | median_ms | plan | rnd_next | key/next/prev | merge_passes | tmp_disk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q5 | 'Mc%' (prefix) | optimizer | none | 21 | 1.76 | 2.77 | `p:ALL/-/rows=1212/Using where; Using filesort` | 1213 | 1/0/0 | 0 | 0 |
| Q5 | 'S%' (wide prefix) | optimizer | none | 123 | 1.34 | 2.57 | `p:ALL/-/rows=1212/Using where; Using filesort` | 1213 | 1/0/0 | 0 | 0 |
| Q5 | '%son%' (leading wildcard) | optimizer | none | 84 | 1.59 | 2.3 | `p:ALL/-/rows=1212/Using where; Using filesort` | 1213 | 1/0/0 | 0 | 0 |
| Q5 | 'Mc%' (prefix) | optimizer | name | 21 | 0.0727 | 0.69 | `p:range/idx_p_name/rows=21/Using index condition` | 0 | 1/21/0 | 0 | 0 |
| Q5 | 'S%' (wide prefix) | optimizer | name | 123 | 0.357 | 2.21 | `p:range/idx_p_name/rows=123/Using index condition` | 0 | 1/123/0 | 0 | 0 |
| Q5 | '%son%' (leading wildcard) | optimizer | name | 84 | 1.29 | 2.43 | `p:ALL/-/rows=1212/Using where; Using filesort` | 1213 | 1/0/0 | 0 | 0 |

## E6 · Q6 four-table join: join order, nested-loop vs. hash join, relation size  (owner: Member C)

**What to look for:** Optimizer: nested-loop joins with eq_ref/ref lookups on PKs, driving from the most selective table (watch it switch to play_event once type_owner is visible). Forced order: starts from every player, many more lookups. NO_INDEX: 'Inner hash join' in the TREE plan, full scans of 900K+1.5M rows.

| query | params | hint | design | rows | server_ms | median_ms | plan | rnd_next | key/next/prev | merge_passes | tmp_disk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q6 | one season | optimizer | fk_only | 10 | 107.0 | 100.82 | `g:ALL/-/rows=2798/Using where; Using temporary; Using filesort \| pe:ref/PRIMARY/rows=360/Using where \| ep:eq_ref/PRIMARY/rows=1/Using where \| p:eq_ref/PRIMARY/rows=1` | 2823 | 2086/420073/0 | 0 | 0 |
| Q6 | one season | forced join order p>ep>pe>g | fk_only | 10 | 324.0 | 256.84 | `p:ALL/-/rows=1212/Using temporary; Using filesort \| ep:ref/ix_ep_player/rows=876/Using where; Using index \| pe:eq_ref/PRIMARY/rows=1/Using where \| g:eq_ref/PRIMARY/rows=1/Using where` | 1237 | 19376/1417191/0 | 0 | 0 |
| Q6 | one season | no index pe/ep (hash join) | fk_only | 10 | 31433.0 | 17666.11 | `g:ALL/-/rows=2798/Using where; Using temporary; Using filesort \| pe:ALL/-/rows=1008121/Using where; Using join buffer (hash join) \| ep:ALL/-/rows=1044301/Using where; Using join buffer (hash join) \| p:eq_ref/PRIMARY/rows=1` | 2317325 | 509/0/0 | 0 | 0 |
| Q6 | two seasons | optimizer | fk_only | 10 | 207.0 | 197.56 | `g:ALL/-/rows=2798/Using where; Using temporary; Using filesort \| pe:ref/PRIMARY/rows=360/Using where \| ep:eq_ref/PRIMARY/rows=1/Using where \| p:eq_ref/PRIMARY/rows=1` | 2830 | 4258/833749/0 | 0 | 0 |
| Q6 | two seasons | forced join order p>ep>pe>g | fk_only | 10 | 288.0 | 276.19 | `p:ALL/-/rows=1212/Using temporary; Using filesort \| ep:ref/ix_ep_player/rows=876/Using where; Using index \| pe:eq_ref/PRIMARY/rows=1/Using where \| g:eq_ref/PRIMARY/rows=1/Using where` | 1244 | 19674/1417191/0 | 0 | 0 |
| Q6 | two seasons | no index pe/ep (hash join) | fk_only | 10 | 28177.0 | 18942.71 | `g:ALL/-/rows=2798/Using where; Using temporary; Using filesort \| pe:ALL/-/rows=1008121/Using where; Using join buffer (hash join) \| ep:ALL/-/rows=1044301/Using where; Using join buffer (hash join) \| p:eq_ref/PRIMARY/rows=1` | 2317332 | 1071/0/0 | 0 | 0 |
| Q6 | one season | optimizer | type_owner | 10 | 3.72 | 5.23 | `pe:range/idx_pe_type_owner/rows=614/Using where; Using index; Using temporary; Using filesort \| g:eq_ref/PRIMARY/rows=1/Using where \| ep:eq_ref/PRIMARY/rows=1/Using where \| p:eq_ref/PRIMARY/rows=1` | 24 | 973/613/0 | 0 | 0 |
| Q6 | one season | forced join order p>ep>pe>g | type_owner | 10 | 288.0 | 271.0 | `p:ALL/-/rows=1212/Using temporary; Using filesort \| ep:ref/ix_ep_player/rows=876/Using where; Using index \| pe:eq_ref/PRIMARY/rows=1/Using where \| g:eq_ref/PRIMARY/rows=1/Using where` | 1237 | 19376/1417191/0 | 0 | 0 |
| Q6 | one season | no index pe/ep (hash join) | type_owner | 10 | 35227.0 | 22624.34 | `g:ALL/-/rows=2798/Using where; Using temporary; Using filesort \| pe:ALL/-/rows=1008121/Using where; Using join buffer (hash join) \| ep:ALL/-/rows=1044301/Using where; Using join buffer (hash join) \| p:eq_ref/PRIMARY/rows=1` | 2317325 | 509/0/0 | 0 | 0 |
| Q6 | two seasons | optimizer | type_owner | 10 | 2.3 | 6.68 | `pe:range/idx_pe_type_owner/rows=614/Using where; Using index; Using temporary; Using filesort \| g:eq_ref/PRIMARY/rows=1/Using where \| ep:eq_ref/PRIMARY/rows=1/Using where \| p:eq_ref/PRIMARY/rows=1` | 31 | 1832/613/0 | 0 | 0 |
| Q6 | two seasons | forced join order p>ep>pe>g | type_owner | 10 | 295.0 | 275.29 | `p:ALL/-/rows=1212/Using temporary; Using filesort \| ep:ref/ix_ep_player/rows=876/Using where; Using index \| pe:eq_ref/PRIMARY/rows=1/Using where \| g:eq_ref/PRIMARY/rows=1/Using where` | 1244 | 19674/1417191/0 | 0 | 0 |
| Q6 | two seasons | no index pe/ep (hash join) | type_owner | 10 | 31387.0 | 22414.97 | `g:ALL/-/rows=2798/Using where; Using temporary; Using filesort \| pe:ALL/-/rows=1008121/Using where; Using join buffer (hash join) \| ep:ALL/-/rows=1044301/Using where; Using join buffer (hash join) \| p:eq_ref/PRIMARY/rows=1` | 2317332 | 1071/0/0 | 0 | 0 |
| Q6 | one season | optimizer | type_owner+role_player | 10 | 3.23 | 4.32 | `pe:range/idx_pe_type_owner/rows=614/Using where; Using index; Using temporary; Using filesort \| g:eq_ref/PRIMARY/rows=1/Using where \| ep:eq_ref/PRIMARY/rows=1/Using where \| p:eq_ref/PRIMARY/rows=1` | 24 | 973/613/0 | 0 | 0 |
| Q6 | one season | forced join order p>ep>pe>g | type_owner+role_player | 10 | 30.5 | 31.8 | `p:ALL/-/rows=1212/Using temporary; Using filesort \| ep:ref/idx_ep_role_player/rows=98/Using where; Using index \| pe:eq_ref/PRIMARY/rows=1/Using where \| g:eq_ref/PRIMARY/rows=1/Using where` | 1237 | 19376/17376/0 | 0 | 0 |
| Q6 | one season | no index pe/ep (hash join) | type_owner+role_player | 10 | 27610.0 | 32010.21 | `g:ALL/-/rows=2798/Using where; Using temporary; Using filesort \| pe:ALL/-/rows=1008121/Using where; Using join buffer (hash join) \| ep:ALL/-/rows=1044301/Using where; Using join buffer (hash join) \| p:eq_ref/PRIMARY/rows=1` | 2317325 | 509/0/0 | 0 | 0 |
| Q6 | two seasons | optimizer | type_owner+role_player | 10 | 4.97 | 5.58 | `pe:range/idx_pe_type_owner/rows=614/Using where; Using index; Using temporary; Using filesort \| g:eq_ref/PRIMARY/rows=1/Using where \| ep:eq_ref/PRIMARY/rows=1/Using where \| p:eq_ref/PRIMARY/rows=1` | 31 | 1832/613/0 | 0 | 0 |
| Q6 | two seasons | forced join order p>ep>pe>g | type_owner+role_player | 10 | 34.8 | 29.02 | `p:ALL/-/rows=1212/Using temporary; Using filesort \| ep:ref/idx_ep_role_player/rows=98/Using where; Using index \| pe:eq_ref/PRIMARY/rows=1/Using where \| g:eq_ref/PRIMARY/rows=1/Using where` | 1244 | 19674/17376/0 | 0 | 0 |
| Q6 | two seasons | no index pe/ep (hash join) | type_owner+role_player | 10 | 33476.0 | 31938.6 | `g:ALL/-/rows=2798/Using where; Using temporary; Using filesort \| pe:ALL/-/rows=1008121/Using where; Using join buffer (hash join) \| ep:ALL/-/rows=1044301/Using where; Using join buffer (hash join) \| p:eq_ref/PRIMARY/rows=1` | 2317332 | 1071/0/0 | 0 | 0 |

## E7 · Q7 grouping ~600 (team, month) groups: temporary table and sort  (owner: Member C)

**What to look for:** 'Using temporary; Using filesort': GROUP BY aggregates in an internal temp table, then the small result is sorted. With the covering index the play_event side shows 'Using index' (game_id rides along as PK suffix).

| query | params | hint | design | rows | server_ms | median_ms | plan | rnd_next | key/next/prev | merge_passes | tmp_disk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q7 | default | optimizer | fk_only | 239 | 228.0 | 212.89 | `g:ALL/-/rows=2798/Using where; Using temporary; Using filesort \| pe:ref/PRIMARY/rows=360/Using where \| t:eq_ref/PRIMARY/rows=1` | 3039 | 114068/451857/0 | 0 | 0 |
| Q7 | default | optimizer | type_owner (covering) | 239 | 226.0 | 205.05 | `g:ALL/-/rows=2798/Using where; Using temporary; Using filesort \| pe:ref/PRIMARY/rows=360/Using where \| t:eq_ref/PRIMARY/rows=1` | 3039 | 114068/451857/0 | 0 | 0 |

## E8 · External merge sort: sort_buffer_size vs. Sort_merge_passes; LIMIT -> top-N  (owner: Member C)

**What to look for:** ORDER BY a computed distance cannot use any index, so MySQL always sorts. Sorting ~250K+ rows: small buffers -> many sorted runs merged from disk (Sort_merge_passes > 0), passes shrink as the buffer grows, 0 when it fits. Q13_TOP (LIMIT 100) uses a priority queue: 0 merge passes at any size. Compare server_ms (EXPLAIN ANALYZE); client time includes row transfer.

| query | params | hint | design | rows | server_ms | median_ms | plan | rnd_next | key/next/prev | merge_passes | tmp_disk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q13 | default | optimizer | sort_buffer 32KB | 243598 | 939.0 | 8256.34 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 76 | 0 |
| Q13 | default | optimizer | sort_buffer 256KB (default) | 243598 | 614.0 | 3643.31 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 10 | 0 |
| Q13 | default | optimizer | sort_buffer 2MB | 243598 | 6452.0 | 4628.88 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 1 | 0 |
| Q13 | default | optimizer | sort_buffer 64MB | 243598 | 404.0 | 1283.97 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 0 | 0 |
| Q13_TOP | default | optimizer | sort_buffer 32KB | 100 | 326.0 | 338.08 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 0 | 0 |
| Q13_TOP | default | optimizer | sort_buffer 256KB (default) | 100 | 333.0 | 311.64 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 0 | 0 |
| Q13_TOP | default | optimizer | sort_buffer 2MB | 100 | 327.0 | 310.16 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 0 | 0 |
| Q13_TOP | default | optimizer | sort_buffer 64MB | 100 | 336.0 | 316.55 | `pe:ALL/-/rows=1008121/Using where; Using filesort` | 897310 | 1/0/0 | 0 | 0 |

## E9 · Q8 traded players: covering index on the roster bridge  (owner: Member C)

**What to look for:** With the covering index game_roster shows 'Using index': player_id, team_id and game_id (PK suffix) are all in the index, no clustered-row reads.

| query | params | hint | design | rows | server_ms | median_ms | plan | rnd_next | key/next/prev | merge_passes | tmp_disk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q8 | default | optimizer | fk_only | 114 | 125.0 | 878.79 | `g:ALL/-/rows=2798/Using where; Using temporary; Using filesort \| gr:ref/PRIMARY/rows=40 \| t:eq_ref/PRIMARY/rows=1 \| p:eq_ref/PRIMARY/rows=1` | 2799 | 86658/55913/0 | 1 | 0 |
| Q8 | default | optimizer | player_team (covering) | 114 | 121.0 | 130.3 | `g:ALL/-/rows=2798/Using where; Using temporary; Using filesort \| gr:ref/PRIMARY/rows=40 \| t:eq_ref/PRIMARY/rows=1 \| p:eq_ref/PRIMARY/rows=1` | 2799 | 86658/55913/0 | 1 | 0 |

## E10 · Q9 shooting percentage: full scan vs. range vs. covering index  (owner: Member C)

**What to look for:** type: range on ~30% of events plus a clustered-row lookup each (may lose to a full scan). covering: 'Using index', no table rows touched. Then the GROUP BY temp table and filesort.

| query | params | hint | design | rows | server_ms | median_ms | plan | rnd_next | key/next/prev | merge_passes | tmp_disk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q9 | default | optimizer | none | 31 | 387.0 | 359.42 | `pe:ALL/-/rows=1008121/Using where; Using temporary; Using filesort` | 897462 | 163400/0/0 | 0 | 0 |
| Q9 | default | optimizer | type | 31 | 364.0 | 352.64 | `pe:ALL/-/rows=1008121/Using where; Using temporary; Using filesort` | 897462 | 163400/0/0 | 0 | 0 |
| Q9 | default | optimizer | covering | 31 | 173.0 | 156.08 | `pe:range/idx_pe_shot_cover/rows=327292/Using where; Using index; Using temporary; Using filesort` | 152 | 163401/164322/0 | 0 | 0 |

## E11 · Q10 self-join on the 1.5M-row event_player  (owner: Member C)

**What to look for:** Optimizer: scorers found by scan or by (role, player_id) range, partner rows via the PK prefix (game_id, event_id) -> nested loop with ref lookups. NO_INDEX(a): 'Inner hash join', build on one side, probe with the other.

| query | params | hint | design | rows | server_ms | median_ms | plan | rnd_next | key/next/prev | merge_passes | tmp_disk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q10 | default | optimizer | fk_only | 20 | 378.0 | 340.1 | `ps:ALL/-/rows=1212/Using temporary; Using filesort \| s:ref/ix_ep_player/rows=876/Using where; Using index \| a:ref/PRIMARY/rows=1/Using where \| pa:eq_ref/PRIMARY/rows=1` | 12188 | 74308/1479670/0 | 0 | 0 |
| Q10 | default | no index on a (hash join) | fk_only | 20 | 353.0 | 300.47 | `a:ALL/-/rows=1044301/Using where; Using temporary; Using filesort \| pa:eq_ref/PRIMARY/rows=1 \| s:eq_ref/PRIMARY/rows=1/Using where \| ps:eq_ref/PRIMARY/rows=1` | 1428167 | 88358/0/0 | 0 | 0 |
| Q10 | default | optimizer | role_player | 20 | 92.6 | 86.78 | `s:ref/idx_ep_role_player/rows=34102/Using where; Using index; Using temporary; Using filesort \| a:ref/PRIMARY/rows=1/Using where \| ps:eq_ref/PRIMARY/rows=1 \| pa:eq_ref/PRIMARY/rows=1` | 10975 | 73962/79855/0 | 0 | 0 |
| Q10 | default | no index on a (hash join) | role_player | 20 | 316.0 | 286.08 | `a:ALL/-/rows=1044301/Using where; Using temporary; Using filesort \| pa:eq_ref/PRIMARY/rows=1 \| s:eq_ref/PRIMARY/rows=1/Using where \| ps:eq_ref/PRIMARY/rows=1` | 1428167 | 88358/0/0 | 0 | 0 |

## E12 · Q12 open notes: selective status filter on the application table  (owner: Member A)

**What to look for:** ~10% of seeded notes are open. With idx_vn_status the plan starts from the open notes (ref) then eq_ref into play_event and game; sort on game_date.

| query | params | hint | design | rows | server_ms | median_ms | plan | rnd_next | key/next/prev | merge_passes | tmp_disk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q12 | default | optimizer | fk_only | 25 | 5.73 | 7.97 | `vn:ALL/-/rows=4865/Using where; Using temporary; Using filesort \| g:eq_ref/PRIMARY/rows=1 \| pe:eq_ref/PRIMARY/rows=1/Using where` | 5001 | 1033/0/0 | 0 | 0 |
| Q12 | default | optimizer | status | 25 | 4.11 | 5.56 | `vn:ref/idx_vn_status/rows=517/Using index condition; Using temporary; Using filesort \| g:eq_ref/PRIMARY/rows=1 \| pe:eq_ref/PRIMARY/rows=1/Using where` | 0 | 1033/517/0 | 0 | 0 |

## E13 · Clustering: composite (game_id, event_id) PK vs. surrogate AUTO_INCREMENT key  (owner: Member A)

**What to look for:** Both filesort ~330 rows. Q1 reads one contiguous PK range. Q1_SK finds the game through the secondary unique index, then does one clustered-index lookup per row, spread over many pages. Also compare index sizes (results/index_sizes.csv): secondary indexes on play_event carry 8 bytes of PK (two INTs) vs. 4 on play_event_sk.

| query | params | hint | design | rows | server_ms | median_ms | plan | rnd_next | key/next/prev | merge_passes | tmp_disk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q1 | default | optimizer | as built | 50 | 1.52 | 3.09 | `pe:ref/PRIMARY/rows=349/Using filesort` | 0 | 1/349/0 | 0 | 0 |
| Q1_SK | default | optimizer | as built | 50 | 2.2 | 2.04 | `pe:ref/uq_sk_game_event/rows=349/Using filesort` | 0 | 1/349/0 | 0 | 0 |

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