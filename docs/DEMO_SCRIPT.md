# Demo script (Tuesday, December 1)

## Today, before the demo

1. **Start the fetch now.** It is the slowest step: `python -m pipeline.fetch` (~75 min, resumable).
   Low on time: `--seasons 20242025` (~40 min).
2. `python -m pipeline.transform`, `python -m pipeline.load_mysql`, `python -m pipeline.validate`
3. `python -m experiments.run_experiments`. Read `results/summary.md` together and confirm
   each "what to look for" line matches what MySQL actually did. Where it does not, that is a
   finding: write down why.
4. `python -m mongo.load_mongo`, `python -m mongo.compare`
5. `streamlit run app/streamlit_app.py`. Click through every tab once.
6. Run on a laptop with MySQL and MongoDB **local**. No wifi dependency.
7. Backup: keep `results/summary.md` and `results/plans/` open in a tab in case something
   breaks live.
8. Rehearse once with a timer. Every member explains one part they did not build.

## Run order (~12 min; trim the Index lab part if the slot is shorter)

| # | Who | Show | Say |
|---|---|---|---|
| 1 | A | Terminal: `data/raw/pbp/` cache, then `pipeline/transform.py` docstring | API -> cached JSON -> flatten (clock to seconds, role fields to rows, coordinate rotation) -> CSV -> LOAD DATA. Validation: goal events match final scores. |
| 2 | A | App > Database | Row counts and MB. 7 tables, 2 bridges. Composite PK on play_event keeps a game's events together in the clustered B+ tree. Point at the event-type skew chart: it drives the selectivity results. |
| 3 | all | App > Query workload | Run Q1 (pick a game), Q3 (rink scatter), Q6, Q9. Say the real-world question first, then open the plan. |
| 4 | B | App > Index lab > E2 | Design `none` -> full scan + filesort. Then `type_period_time` -> range, Backward index scan, no filesort. Switch params to faceoff: the optimizer may give up on the index. Then `period_time_type`: only period+time seek, type via ICP. |
| 5 | B | Index lab > E3 | `xy`: key_len covers x only; y filtered by index condition pushdown. Two ranges on one B+ tree: only the first narrows the search. |
| 6 | C | Index lab > E6 | Optimizer plan: nested-loop joins with index lookups. Hint `no index pe/ep` -> "Inner hash join". Compare server ms. MySQL has no sort-merge join: explain in theory. |
| 7 | C | Index lab > E8 | `sort_buffer 32KB` -> Sort_merge_passes > 0 (external merge sort). 64MB -> 0 passes. Q13_TOP with LIMIT 100 -> priority queue, no merge. |
| 8 | A | App > Video notes | Insert a note on a goal (Q11), it appears in Q12, mark it reviewed (UPDATE). |
| 9 | A | App > MongoDB | Show one game document. Run the comparison: one read vs. 3-table join; $unwind + $group vs. GROUP BY; $push vs. INSERT. Trade-offs list. |

## Questions to drill (everyone should answer these)

- **Why did MySQL skip the index for faceoffs?** Faceoffs are a large share of all events. Going
  through a secondary index means one clustered-index lookup per matching row (random I/O). Past
  a selectivity point a sequential full scan is cheaper, and the cost model knows that.
- **Why does the composite PK make every secondary index bigger?** InnoDB secondary index entries
  store the PK as the row pointer. Here that is (game_id, event_id) = 6 bytes vs. 4 for an INT
  surrogate, in every secondary index entry.
- **Why can only one range column use the index (Q3)?** Entries are sorted by x, then y within
  equal x. Inside an x range, y values are not contiguous, so the tree can only bound x. y is then
  checked on each index entry (Using index condition) before reading the row.
- **Why does (type, period, time) remove the filesort in Q2 but (period, time, type) does not
  narrow by type?** Equality columns first, then the range/sort column. Once a range column
  appears, later columns cannot be used to seek.
- **What does "Backward index scan" mean?** The B+ tree leaves are doubly linked, so MySQL
  can read the index in descending order and skip the sort.
- **Using index vs. Using index condition vs. Using filesort?** Covering index, no table rows
  read / filter pushed down to the index entries / an explicit sort step.
- **When does MySQL use a hash join?** Since 8.0.18, for equi-joins where no index can be used
  for the inner table. Build a hash table on the smaller input, probe with the other. Otherwise
  nested-loop with index lookups.
- **External sort?** If rows do not fit in sort_buffer_size, MySQL sorts chunks, writes sorted runs
  to temporary files and merges them. Sort_merge_passes counts merge passes.
- **Why is game (or player) too small to show timing differences?** ~2,800 and ~1,200 rows fit in
  a few pages. The plan still changes, which is the point.
- **Why rotate coordinates?** Teams switch ends each period. Without rotation, "shots from the
  slot" would need two boxes or an ABS() that no index can use.
- **Why is there a stub player row?** A few event participants never appear on a roster.
  The FK needs the parent row; the stub keeps referential integrity.
