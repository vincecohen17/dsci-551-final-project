# Where each final-report section comes from (due Dec 10)

| Section | Source in this repo |
|---|---|
| A. Introduction | Proposal section B |
| B. Data | `pipeline/fetch.py` + `pipeline/transform.py` docstrings (sources, cleaning), `results/validation.md` (size, counts, score check) |
| C. Database design | `sql/schema.sql` comments, ER diagram from the proposal. Key decisions: composite clustered PK, two bridge tables, clock in seconds, rotated coordinates, ENUM role |
| D. Query workload | `sql/queries.sql` (question + SQL for every query) |
| E. Physical design | `nhl551/indexes.py` (candidates and purpose), `FINAL_DESIGN` (implemented), `results/index_sizes.csv` |
| F. Query processing and performance | `results/summary.md` tables, plans from `results/plans/`. For each analyzed query: question, plan before, plan after, server ms, counters, why it changed |
| G. NoSQL | `nhl551/mongo_ops.py` docstring (document model), `results/mongo_compare.csv` |
| H. Findings | Surprises in `summary.md` where MySQL did not do what "look_for" predicted. Those are the most interesting paragraphs |
| I. Contributions | Replace "Member A/B/C" from the proposal with real names |
| J. Code | Upload the repo (without `data/`) to Google Drive, put the share link here |

Tips for section F (the biggest one):
- Quote server_ms (EXPLAIN ANALYZE), not client ms, when comparing designs. Client time includes
  sending rows over the connection.
- Use Handler_read_rnd_next (rows read by full scans) and Handler_read_key/next/prev (index
  reads) as evidence. They do not depend on cache warmth.
- Run `python -m experiments.run_experiments --reps 9` for the final numbers.
- State that `video_note` rows are synthetic (seeded).
