PY ?= python

.PHONY: fetch transform load validate experiments mongo app test sql all

fetch:
	$(PY) -m pipeline.fetch
transform:
	$(PY) -m pipeline.transform
load:
	$(PY) -m pipeline.load_mysql
validate:
	$(PY) -m pipeline.validate
experiments:
	$(PY) -m experiments.run_experiments
mongo:
	$(PY) -m mongo.load_mongo && $(PY) -m mongo.compare
app:
	streamlit run app/streamlit_app.py
test:
	$(PY) -m unittest discover -s tests -t . -v
sql:
	$(PY) -m tools.export_sql

all: transform load validate experiments mongo
