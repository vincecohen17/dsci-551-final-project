# NHL Play-by-Play Database: Physical Design and Query Processing in MySQL

DSCI 551 · Fall 2026 · Kavin Phabiani, Peter Park, Vince Cohen

Every recorded event from NHL games in 2023-24 and 2024-25 (regular season + playoffs), pulled
from the NHL's public API with `nhl-api-py`, loaded into a 7-table MySQL schema, and used to
study indexing, sorting, joins and query plans. A Streamlit app runs the workload and switches
physical designs live. A MongoDB component stores one season as one document per game.

## Requirements

- Python 3.10+
- MySQL **8.0.20 or newer** (8.4 LTS is fine). Needed for CHECK constraints, `EXPLAIN ANALYZE`,
  hash joins, invisible indexes and the `NO_INDEX` / `JOIN_ORDER` hints.
- MongoDB 6+ for the NoSQL part (local install or `docker run -d -p 27017:27017 mongo:7`)
- Allow fast loading once, as a MySQL admin: `SET GLOBAL local_infile = 1;`
  (if you skip this, the loader falls back to batched INSERTs automatically)

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                     # then fill in your MySQL password
```

## Run it, in order

| Step | Command | Time | Output |
|---|---|---|---|
| 1. Fetch | `python -m pipeline.fetch` | ~75 min for 2 seasons at 1 req/s (resumable) | `data/raw/` JSON cache |
| 2. Transform | `python -m pipeline.transform` | ~1-2 min | `data/clean/*.csv` |
| 3. Load | `python -m pipeline.load_mysql` | ~1-3 min | database `nhl551` + candidate indexes |
| 4. Validate | `python -m pipeline.validate` | seconds | `results/validation.md` |
| 5. Experiments | `python -m experiments.run_experiments` | ~5-15 min | `results/summary.md`, `experiments.csv`, `plans/` |
| 6. MongoDB | `python -m mongo.load_mongo` then `python -m mongo.compare` | ~2 min | `games` collection, `results/mongo_compare.csv` |
| 7. App | `streamlit run app/streamlit_app.py` | | http://localhost:8501 |

Quick smoke test first: `python -m pipeline.fetch --max-games 20` then steps 2-4.
Short on time: `python -m pipeline.fetch --seasons 20242025` (one season, ~40 min).
`make all` runs steps 2-6 if you have `make`.

Offline tests (no database needed): `python -m unittest discover -s tests -t . -v`

## Repository layout

```
nhl551/              shared code
  config.py          settings from .env
  db.py              connection, EXPLAIN helpers, counters, timing, index visibility
  queries.py         the query workload Q1-Q13 (single source of truth)
  indexes.py         candidate indexes + FINAL_DESIGN
  experiments.py     experiments E1-E13 and run_variant()
  mongo_ops.py       MongoDB document model, operations, side-by-side timing
pipeline/            fetch.py -> transform.py -> load_mysql.py -> validate.py
sql/                 schema.sql, surrogate_key.sql, queries.sql + indexes.sql (generated)
experiments/         run_experiments.py (writes results/)
mongo/               load_mongo.py, compare.py
app/                 streamlit_app.py
tools/               export_sql.py (regenerate sql/), set_design.py (switch indexes)
tests/               offline unit tests
docs/                DEMO_SCRIPT.md, REPORT_GUIDE.md
```

## How the physical-design experiments work

The baseline design is the primary keys plus one index per foreign key (`sql/schema.sql`).
Every candidate index in `nhl551/indexes.py` is created **INVISIBLE**. An experiment makes a
chosen set visible (`ALTER TABLE ... ALTER INDEX ... VISIBLE`), so designs switch in
milliseconds without rebuilding. For each query x design x workload condition x hint, the
runner saves the tabular `EXPLAIN`, `EXPLAIN FORMAT=TREE`, `EXPLAIN ANALYZE`, server time,
client time (median of warm runs) and the session counters one execution caused
(`Handler_read_*`, `Sort_merge_passes`, temp tables).

| Exp | Query | What it compares | Owner |
|---|---|---|---|
| E1 | Q1 game timeline | clustered PK range + filesort vs. index-provided order | B |
| E2 | Q2 late goals | single vs. composite, column order, goal vs. faceoff selectivity | B |
| E3 | Q3 shot box | two range columns: (x,y) vs. (y,x) vs. (type,x,y), narrow vs. wide box | B |
| E4 | Q4 OT games | OR -> index merge vs. UNION ALL rewrite | B |
| E5 | Q5 name search | prefix LIKE vs. leading wildcard | B |
| E6 | Q6 top scorers | join order, nested-loop vs. hash join, one vs. two seasons | C |
| E7 | Q7 per month | GROUP BY temp table + sort, covering index | C |
| E8 | Q13 distance sort | `sort_buffer_size` vs. `Sort_merge_passes` (external sort), LIMIT top-N | C |
| E9 | Q8 traded players | covering index on the roster bridge | C |
| E10 | Q9 shooting % | full scan vs. range vs. covering index | C |
| E11 | Q10 pairs | self-join on 1.5M rows, nested loop vs. hash join | C |
| E12 | Q12 open notes | selective status filter | A |
| E13 | Q1 vs. Q1_SK | composite clustered key vs. surrogate AUTO_INCREMENT key, index sizes | A |

After running, `python -m tools.set_design final` (or `none`) sets the visible indexes for the app.
Update `FINAL_DESIGN` in `nhl551/indexes.py` if the results change your recommendation.

## Notes and known limits

- The NHL endpoints are not officially documented. Every response is cached, so a field rename
  only affects new downloads. `fetch.py` falls back to direct HTTP if an `nhl-api-py` method changes.
  After installing, pin the working version: `pip freeze | grep nhl-api-py >> requirements.txt`.
- Coordinates are rotated so the event owner attacks +x (net at x = 89). Blocked shots are owned
  by the blocking team, so their coordinates are from the blocker's side.
- `video_note` is seeded with 5,000 synthetic rows (`analyst = 'seed_script'`, ~10% open) so the
  Q12 experiment has data. Say so in the report.
- `game` (~2,800 rows) and `player` (~1,200 rows) are small. For Q4 and Q5 discuss the plan
  choice, not milliseconds.
