# Rowtrace

See how a table gets made. Rowtrace reads a folder of SQL files and draws each one as a flow chart: the tables it starts from, every filter, join and grouping, and what each step does to the rows.

It runs on your computer, and your code stays there.

## Run it

You need Python 3.10 or later.

```
git clone https://github.com/kashu0404/Rowtrace
cd Rowtrace
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py examples
```

Your browser opens with the tables in that folder. To use your own code, give it the path to your SQL: `python app.py path/to/your/sql`. On Windows, activate with `.venv\Scripts\activate`.

## What it reads

One query per file, written as a `SELECT` or `CREATE TABLE ... AS SELECT`, in Postgres-style SQL. It doesn't show `UNION`, nested queries, `HAVING`, `LIMIT` or `SELECT DISTINCT` yet, and the page says so when a query uses them.

## How it works

| File | What it does |
| --- | --- |
| `rowtrace.py` | Finds the filters, joins and groupings in a query, using SQLGlot |
| `effects.py` | Says what each kind of step does to the rows |
| `graph.py` | Turns the steps into cards and arrows |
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

Run `npm test` for its tests. When you're done, `npm run build` updates `web/dist`, the version that `app.py` serves.
