# NHL Play-by-Play Database: Physical Design and Query Processing in MySQL

DSCI 551 · Fall 2026 · Kavin Phabiani, Peter Park, Vince Cohen

Every recorded event from the 2023-24 and 2024-25 NHL seasons (regular season and playoffs),
pulled from the NHL's public API, loaded into a 7-table MySQL schema and used to study indexing,
sorting, joins and query plans. A Streamlit app runs the workload and switches index designs
live. A MongoDB copy of one season compares the document model with the relational one.

2,798 games · 897,309 events · 1,417,191 event-player rows · 2.44M rows · about 620 MB in MySQL.

---

## Fast path: running in about 10 minutes

Skip the 40-minute API download by loading the cleaned CSVs from the team Google Drive.

### 1. Install the prerequisites (once)

| Tool    | Version                              | Mac (Homebrew)                                        |
| ------- | ------------------------------------ | ----------------------------------------------------- |
| Python  | 3.10 or newer                        | `brew install python`                                 |
| MySQL   | **8.0.20 or newer** (9.x works)      | `brew install mysql` then `brew services start mysql` |
| MongoDB | 6 or newer (only for the NoSQL part) | see [MongoDB setup](#mongodb-setup)                   |

MySQL must be 8.0.20 or newer for `EXPLAIN ANALYZE`, hash joins, invisible indexes and the
optimizer hints the experiments use. Check it:

```
mysql -u root -e "SELECT VERSION();"
```

If that asks for a password or says `Access denied`, add `-p` to every `mysql` command in this
README. A fresh Homebrew install has no root password.

### 2. Get the code and the Python packages

```
git clone https://github.com/vincecohen17/dsci-551-final-project.git
cd dsci-551-final-project
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Open `.env` and set `MYSQL_PASSWORD`. With no root password, leave it empty: `MYSQL_PASSWORD=`

Windows: use `.venv\Scripts\activate` and `copy .env.example .env`.

### 3. Tune MySQL (once)

```
mysql -u root -e "SET PERSIST local_infile = 1;"
mysql -u root -e "SET PERSIST innodb_buffer_pool_size = 1073741824;"
```

- `local_infile` lets the loader use `LOAD DATA LOCAL INFILE` (about 2 minutes instead of 10+).
  Without it the loader falls back to batched INSERTs on its own.
- The 1 GB buffer pool matters. The default 128 MB is smaller than `play_event`'s indexes,
  and timings get up to 60x slower and noisy under memory pressure.
- `SET PERSIST` keeps both settings across MySQL restarts.

### 4. Load the data

Download `nhl551_clean_data.zip` from the team Drive folder, then:

```
mkdir -p data/clean
unzip -o ~/Downloads/nhl551_clean_data.zip -d data/clean
python -m pipeline.load_mysql
python -m pipeline.validate
```

`load_mysql` **drops and recreates** the `nhl551` database on your machine. It takes about 2
minutes and stops with an error if any table loads fewer rows than its CSV.

Validate should end with **2,798 of 2,798 games match** and **0** in every orphan check.

### 5. Open the app

```
streamlit run app/streamlit_app.py
```

Go to http://localhost:8501. The MongoDB tab shows a warning until MongoDB is set up (below).
Everything else works without it.

---

## MongoDB setup

Mac, with Homebrew. MongoDB's tap must be approved once:

```
brew tap mongodb/brew
brew trust mongodb/brew
brew install mongodb-community
mkdir -p ~/mongo-nhl
nohup mongod --dbpath ~/mongo-nhl --logpath ~/mongo-nhl/mongod.log --nounixsocket > /dev/null 2>&1 &
python -c "from nhl551.mongo_ops import get_db; print(get_db().list_collection_names())"
```

It's connected when the last line prints `[]`. Then load one season and run the comparison:

```
python -m mongo.load_mongo
python -m mongo.compare
```

Why it's started this way:

- MongoDB 9 on macOS refuses `--fork`, so `nohup ... &` runs it in the background.
- `--nounixsocket` avoids a permission error on a leftover `/tmp/mongodb-27017.sock` from an older
  install. Python connects over the network port, so the socket isn't needed.
- `~/mongo-nhl` is a fresh data folder. An old Homebrew data folder from MongoDB 6 won't open in
  MongoDB 9.
- This copy of `mongod` doesn't survive a reboot. Rerun the `nohup mongod ...` line after
  restarting. Stop it with `pkill mongod`.

Docker alternative: `docker run -d -p 27017:27017 --name mongo-nhl mongo:7`

---

## Full path: rebuilding from the NHL API

Only needed to rebuild the data from scratch.

```
python -m pipeline.fetch --sleep 0.3
python -m pipeline.transform
python -m pipeline.load_mysql
python -m pipeline.validate
```

| Step       | Time                                                                                                           | Output                                   |
| ---------- | -------------------------------------------------------------------------------------------------------------- | ---------------------------------------- |
| fetch      | ~35 min at `--sleep 0.3` (2,798 games + 1,212 player profiles). Resumable: rerun it and it skips cached files. | `data/raw/`                              |
| transform  | ~1 min                                                                                                         | `data/clean/*.csv`                       |
| load_mysql | ~2 min                                                                                                         | database `nhl551` + 16 candidate indexes |
| validate   | ~1 min                                                                                                         | `results/validation.md`                  |

Quick smoke test first: `python -m pipeline.fetch --max-games 20`, then the other three steps.
The smoke test still downloads every player profile for those games (about 750, ~6 minutes).

To share the data with the team after a rebuild:

```
cd data/clean
zip ../../nhl551_clean_data.zip *.csv
cd ../..
```

Upload `nhl551_clean_data.zip` to the team Drive folder. `data/` is in `.gitignore` because the
CSVs are too big for GitHub.

---

## Running the experiments

```
python -m experiments.run_experiments
```

About 25 to 30 minutes on a laptop that is otherwise idle. Writes:

| File                      | What it holds                                                          |
| ------------------------- | ---------------------------------------------------------------------- |
| `results/summary.md`      | One table per experiment + what to look for. Start here.               |
| `results/experiments.csv` | Every variant: plan, server and client time, Handler/sort counters     |
| `results/plans/<E>/`      | SQL, EXPLAIN, EXPLAIN FORMAT=TREE and EXPLAIN ANALYZE for each variant |
| `results/index_sizes.csv` | InnoDB index sizes                                                     |

Useful options:

- `--only E2,E6` runs a subset. It saves to `summary_E2_E6.md` and `experiments_E2_E6.csv` and
  never overwrites the full results.
- `--analyze-runs 3` takes the median server time over 3 EXPLAIN ANALYZE runs (steadier numbers).
- `--reps 9` uses 9 timed client runs instead of 5.
- For final report numbers: `python -m experiments.run_experiments --reps 9 --analyze-runs 3`

Most of the runtime is E6's "no index pe/ep (hash join)" variants, which are slow on purpose
(~30 s per run). Close MongoDB, Streamlit and other heavy apps first, or the timings get noisy.

After experimenting, put the recommended indexes back:

```
python -m tools.set_design final
```

| Exp | Query             | What it compares                                                        | Owner |
| --- | ----------------- | ----------------------------------------------------------------------- | ----- |
| E1  | Q1 game timeline  | clustered PK range + filesort vs. index-provided order                  | B     |
| E2  | Q2 late goals     | single vs. composite, column order, goal vs. faceoff selectivity        | B     |
| E3  | Q3 shot box       | two range columns: (x,y) vs. (y,x) vs. (type,x,y), narrow vs. wide box  | B     |
| E4  | Q4 OT games       | OR → index merge vs. UNION ALL rewrite                                  | B     |
| E5  | Q5 name search    | prefix LIKE vs. leading wildcard                                        | B     |
| E6  | Q6 top scorers    | join order, nested-loop vs. hash join, one vs. two seasons              | C     |
| E7  | Q7 per month      | GROUP BY temp table + sort, covering index                              | C     |
| E8  | Q13 distance sort | `sort_buffer_size` vs. `Sort_merge_passes` (external sort), LIMIT top-N | C     |
| E9  | Q8 traded players | covering index on the roster bridge                                     | C     |
| E10 | Q9 shooting %     | full scan vs. range vs. covering index                                  | C     |
| E11 | Q10 pairs         | self-join on 1.4M rows, nested loop vs. hash join                       | C     |
| E12 | Q12 open notes    | selective status filter                                                 | A     |
| E13 | Q1 vs. Q1_SK      | composite clustered key vs. surrogate AUTO_INCREMENT key, index sizes   | A     |

How designs switch: the baseline is the primary keys plus one index per foreign key
(`sql/schema.sql`). Every candidate index in `nhl551/indexes.py` is created **INVISIBLE**, and
an experiment makes the chosen ones visible (`ALTER TABLE ... ALTER INDEX ... VISIBLE`), so designs
switch in milliseconds without rebuilding.

---

## Starting again after a reboot

MySQL starts on its own. MongoDB and the app don't:

```
cd dsci-551-final-project
source .venv/bin/activate
nohup mongod --dbpath ~/mongo-nhl --logpath ~/mongo-nhl/mongod.log --nounixsocket > /dev/null 2>&1 &
streamlit run app/streamlit_app.py
```

---

## Troubleshooting

| Symptom                                                                      | Fix                                                                                                                                                         |
| ---------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `cp: password: Not a directory`, or another odd error after pasting commands | zsh doesn't treat `#` as a comment. Paste commands without trailing `# ...` notes.                                                                          |
| `Access denied for user 'root'`                                              | Put your MySQL password in `.env` and add `-p` to `mysql` commands                                                                                          |
| `mysql: command not found`                                                   | `brew install mysql` then `brew services start mysql`, or use `/usr/local/mysql/bin/mysql` if MySQL came from mysql.com                                     |
| `ModuleNotFoundError: No module named 'pipeline'`                            | Run commands from the repo root with the venv active (`source .venv/bin/activate`)                                                                          |
| Loader stops with "CSV has N rows but M were loaded"                         | Read the warning lines it prints. That check exists because a too-small column type once made MySQL skip rows silently.                                     |
| `LOAD DATA LOCAL refused`                                                    | Run `mysql -u root -e "SET PERSIST local_infile = 1;"`, or ignore it: the loader switches to INSERTs (slower)                                               |
| MongoDB `Connection refused`                                                 | Start `mongod` with the `nohup` line above. If it still fails: `tail -n 15 ~/mongo-nhl/mongod.log`                                                          |
| `Refusing to load formula ... untrusted tap`                                 | `brew trust mongodb/brew`, then rerun `brew install mongodb-community`                                                                                      |
| `--fork is incompatible with macOS`                                          | Use the `nohup ... &` line instead of `--fork`                                                                                                              |
| `Failed to unlink socket file /tmp/mongodb-27017.sock`                       | Add `--nounixsocket` (already in the `nohup` line)                                                                                                          |
| Every query suddenly 10–60x slower                                           | Buffer pool too small or the machine is busy. Check `mysql -u root -e "SELECT @@innodb_buffer_pool_size/1048576;"`, which should be 1024. Close heavy apps. |
| Plan column shows `None:None/-/rows=None`                                    | Old code: MySQL 9 defaults `EXPLAIN` to tree format. `git pull` (the code now asks for `FORMAT=TRADITIONAL`).                                               |
| Index lab left the wrong indexes visible                                     | Click **Restore final design** in the app, or `python -m tools.set_design final`                                                                            |

Offline tests (no database needed): `python -m unittest discover -s tests -t . -v`

---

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
docs/                DEMO_SCRIPT.md, DEMO_NUMBERS.md, REPORT_GUIDE.md
results/             validation, experiment results and saved plans (committed)
```

## Notes and known limits

- The NHL endpoints are not officially documented. Every response is cached, and `fetch.py` falls
  back to direct HTTP if an `nhl-api-py` method changes. Tested with nhl-api-py 3.8.0.
- Coordinates are rotated so the event owner always attacks +x (net at x = 89). Blocked shots are
  owned by the blocking team, so their coordinates are from the blocker's side.
- `video_note` holds 5,000 synthetic rows (`analyst = 'seed_script'`, about 10% open) so the Q12
  experiment has data.
- `game` (2,798 rows) and `player` (1,212 rows) are small. For Q4 and Q5, compare plans rather
  than milliseconds.
- MongoDB holds one season (2024-25) by default. Change `MONGO_SEASON` in `.env` to load another.
