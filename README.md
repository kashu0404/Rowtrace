# Rowtrace

[![Tests](https://github.com/kashu0404/Rowtrace/actions/workflows/tests.yml/badge.svg)](https://github.com/kashu0404/Rowtrace/actions/workflows/tests.yml)

See how a table gets made. Rowtrace reads a folder of SQL files and draws each one as a flow chart: the tables it starts from, every filter, join and grouping, and what each step does to the rows. It also links the files together, so you can follow a table back to where its data starts.

It runs on your computer, and your code stays there.

![The steps that make the revenue table, with the number of rows after each one. The inner join is selected, and the panel beside it shows 792 rows in and 681 out.](docs/steps.png)

Pick a step to see what it does to the rows and which line of SQL it comes from.

## Run it

You need Python 3.11 or later.

```
git clone https://github.com/kashu0404/Rowtrace
cd Rowtrace
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py examples
```

Your browser opens on a page where you can search the tables in that folder. Try `region_report`, then **Across files**, to see a table that's built on two others. To use your own code, give it the path to your SQL: `python app.py path/to/your/sql`. On Windows, activate with `.venv\Scripts\activate`.

## See real row counts

Rowtrace can run your SQL on sample data and show how many rows come out of each step, like 1,000 rows in and 825 out. The examples come with some made-up data in `examples/data`.

For your own SQL, add one CSV or Parquet file for each source table, named after the table: `raw_orders.csv` for `raw_orders`. It can go anywhere in the folder you open, or somewhere else if you add `--data path/to/data`. Use a small sample, up to 200 MB a file.

DuckDB runs the queries on your computer, on a copy of the data. It isn't Postgres, so a few functions may not work, and the page says so when a table can't be made. Some steps can't be counted, such as a query inside `EXISTS` that uses the row outside it.

## What it reads

Postgres-style SQL: `SELECT`, `CREATE TABLE ... AS`, `CREATE VIEW ... AS` and `INSERT INTO ... SELECT`, with one or several statements in a file. It follows joins, filters, groupings, totals, `HAVING`, `DISTINCT`, `LIMIT`, `UNION`, recursive `WITH`, and queries inside other queries.

It doesn't draw `PIVOT`, `ON CONFLICT`, or changes made by `UPDATE`, `DELETE` and `MERGE`. When it leaves one of these out, the page says the chart is incomplete.

## How well it works

It draws all 121 of the TPC-H and TPC-DS benchmark queries in full. That means the chart has no warnings, and its steps, joins and tables match a separate count made from the SQL. It doesn't check the wording of the explanations. To run it yourself, use `python tests/benchmark.py`, which downloads the queries the first time.

## How it links files

A file makes the table named in its `CREATE TABLE` or `INSERT INTO`, or else the table with the same name as the file. That's how Rowtrace links files. If two files could make the same table, it shows both names instead of guessing.

![The region_report table traced back through the customers and revenue tables to three source tables.](docs/across-files.png)

## How it works

| File | What it does |
| --- | --- |
| `rowtrace.py` | Splits a file into statements and describes each kind of step, using SQLGlot |
| `effects.py` | Says what each kind of step does to the rows |
| `graph.py` | Follows the rows through a query, and turns that into cards and arrows |
| `lineage.py` | Works out which statement makes each table, and follows the links back |
| `samples.py` | Runs the SQL on sample data and counts the rows, using DuckDB |
| `app.py` | The local server (FastAPI) |
| `web/` | The page (React and TypeScript) |

## Work on it

Run the Python tests with `python -m pytest`.

To change the page you also need Node 22.12 or later. Keep `python app.py examples` running, and in a second terminal run:

```
cd web
npm install
npm run dev
```

Run `npm test` for its tests. When you're done, `npm run build` updates `web/dist`, the version that `app.py` serves. Commit it with your change.

GitHub runs all the tests and the benchmark on every push and pull request, and checks that `web/dist` matches the code. The steps are in `.github/workflows/tests.yml`.
