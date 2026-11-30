# Demo numbers (full data, Nov 30)

Server times are from EXPLAIN ANALYZE on a MacBook Air. Full tables are in `results/summary.md`.
E8 was rerun with a 1 GB buffer pool and the median of 3 runs (`results/summary_E8.md`).

## The database (Member A)
- 2,798 games (2023-24 and 2024-25, regular season and playoffs), 897,309 events,
  1,417,191 event-player rows, 111,901 roster rows, 1,212 players. 2.44M rows, 618 MB.
- **All 2,798 games** pass the goals-vs-final-score check, including 159 shootouts. 0 FK orphans.
- Skew: faceoff 17.7% of events, goal 1.9%, shootout-complete 0.02%.
- Bug we caught: `event_id` started as SMALLINT (max 65,535). LOAD DATA LOCAL clipped larger IDs and
  silently skipped the duplicate keys. Fixed with INT plus a row-count check after every load.
- play_event: 137 MB data vs. 272 MB indexes. Invisible candidate indexes are still maintained.

## Filtering and ordering (Member B)
| Q2 late goals | server ms | what the plan shows |
|---|---|---|
| no index | 278 | full scan of 897K rows + filesort |
| (type) | 87.5 | ref on type, still filesort |
| (period) | 292 | **slower than no index**: period = 3 matches ~1/3 of rows, each needs a clustered lookup |
| (type, period, time) | **4.8** | range, Backward index scan, no filesort (58x faster) |
| (period, time, type) | 11.1 | range on period+time, type checked by index condition pushdown |

Faceoffs instead of goals: 600 ms with no index vs. 9.1 ms with (type, period, time).

| Q3 shot box (inner slot, 48,666 rows) | server ms |
|---|---|
| no index | 325 |
| (x, y) | 246: only x narrows the B+ tree, y filtered by ICP |
| (y, x) | 249: same problem, other column |
| (type, x, y) | **77**: equality first, then the x range |
| whole offensive zone (139K rows) | ~255-275 with any design: too unselective to help |

Q5 name search: `'Mc%'` 1.76 ms vs. 0.07 ms with (last_name, first_name). `'%son%'` gains nothing.
Q4: the game table is only 2,798 rows, so every variant is under 1.2 ms. Talk about the plan, not the time.

## Joins, grouping and sorting (Member C)
| Q6 Toronto's top scorers | server ms |
|---|---|
| FK indexes only (optimizer) | 107 |
| + (type, owner_team_id) | **3.7**: optimizer now starts from Toronto's ~250 goals (29x) |
| forced bad join order p > ep > pe > g | 288-324 |
| indexes removed, hash join | **~30,000**: full scans of 897K and 1.4M rows |

| Other | before | after |
|---|---|---|
| Q9 shooting %, covering index | 387 ms | **173 ms** (type-only index: 364 ms, barely helps at ~30% selectivity) |
| Q10 self-join, (role, player_id) | 378 ms | **93 ms** |
| Q10 forced hash join | | 353 ms: competitive because one side is only scorers |
| Q7 covering index | 228 ms | 226 ms: no gain, the cost is 240K joins to `game` + grouping |

E8 external sort (Q13, 243,598 shot attempts ordered by distance):
- 64 MB sort buffer: ~409 ms, sorted in memory. 32 KB: ~942 ms. Middle sizes were noisy on the laptop.
- Merge passes per buffer size: fill in from the `merge_passes` column of `results/summary_E8.md`.
- Q13_TOP (LIMIT 100): ~326 ms at **every** buffer size. A priority queue keeps only the top 100, so it never spills.

## MySQL vs. MongoDB (Member A)
| operation | MySQL | MongoDB |
|---|---|---|
| Q1 one full game with names | 8.0 ms | **0.8 ms**: one pre-joined document |
| Q6 team's top scorers | **3.1 ms** | 15.6 ms: $unwind every play |
| Q8 traded players | 138 ms | **17 ms**: contradicts our prediction (one season only, 1,398 small rosters) |
| Q11 add a note | 52 ms | **0.9 ms**: InnoDB flushes its log to disk on commit |

MongoDB: 1,398 documents, 104 KB average (16 MB limit), 142 MB for one season.

## Environment finding
MySQL's buffer pool defaulted to 128 MB, smaller than play_event's indexes alone. Under memory
pressure (MongoDB running, the E13 table copy) every query slowed by up to 60x. Raising it to 1 GB
restored the timings. That is the I/O cost model from class showing up for real.
