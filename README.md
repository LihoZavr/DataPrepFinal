# Anime List pipeline

Three stages, each a plain script: `src/scraper.py` (raw JSONL) → `src/cleaner.py` (clean CSV) → `src/loader.py` (SQLite `data/output.db`). `airflow_dag.py` runs them in that order once a day.

| Stage | Output |
|---|---|
| scrape | `data/raw/anime_raw.jsonl`, `data/raw/anime_raw.meta.json`, `data/raw/scraper.log` |
| clean | `data/clean/anime_clean.csv`, `data/clean/anime_clean.meta.json`, `data/clean/cleaner.log` |
| load | `data/output.db` (tables `anime`, `genre`, `anime_genre`) |

## Website

Source: [Anime List search](https://anime.significanthobbies.com/search), a catalogue of anime titles with ratings. The page is rendered by JavaScript in the browser: the HTML returned by the server has no anime cards, they appear only after the scripts run, and the next result page is loaded in place by clicking the **Next** button (the URL does not change). Because of this the scraper uses Playwright with a real Chromium browser: it waits for the cards to render, reads them, clicks **Next** and waits until the first card changes.

Each search page shows 40 cards. From every card the scraper takes:

| Field | Example |
|---|---|
| `anime_id` (from the card link `/anime/<id>`) | `52991` |
| title | `Frieren: Beyond Journey's End` |
| score | `9.3` |
| year | `2023` |
| format | `TV`, `Movie`, `ONA`, `OVA`, `Special`, `TV Special` |
| genres (up to three badges per card) | `Adventure`, `Drama` |
| members | `1523k users` |

## Scraper

The scraper visits the JavaScript-rendered search page and writes one JSON object per anime to `data/raw/anime_raw.jsonl`.

From this directory:

On Linux/macOS (on Windows use `py` and `.venv\Scripts\python`):

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python src/scraper.py
```

By default it reads eight result pages and requires at least 300 unique records. For a short check, run `.venv/bin/python src/scraper.py --pages 1 --min-records 1 --output data/raw/check.jsonl`. Each run replaces its output file only after the scrape succeeds. The JSONL file contains raw score, year, genre, format, and member values for the cleaning stage. `data/raw/anime_raw.meta.json` records the page counts and missing-value counts; `data/raw/scraper.log` records each run. Genre badges on search cards show up to three genres per title.

## Cleaning and SQLite

```bash
python3 src/cleaner.py   # data/raw/anime_raw.jsonl -> data/clean/anime_clean.csv
python3 src/loader.py    # data/clean/anime_clean.csv -> data/output.db
```

`src/cleaner.py` drops duplicate `anime_id` rows (keeping the latest `scraped_at`), converts score to a number, year and member counts to integers (`1523k users` → `1523000`), normalizes whitespace in text, and deduplicates and sorts genres (stored as `Action|Drama` in the CSV). Missing-value rule: a row without `anime_id` or title is dropped; any other empty or unparseable value is written as NULL, never imputed. Counts of dropped rows and NULLs go to `data/clean/anime_clean.meta.json`, and each run is logged in `data/clean/cleaner.log`.

`src/loader.py` applies `sql/schema.sql` (tables `anime`, `genre`, `anime_genre`) and upserts rows by `anime_id`, replacing each title's genre links, so running it again never creates duplicates. Both scripts use only the Python standard library.

## Airflow (scrape → clean → load)

`airflow_dag.py` defines the DAG `anime_pipeline` with three sequential tasks `scrape → clean → load`:

- schedule `@daily` (at most one run per 24 hours), `catchup=False`, `max_active_runs=1`;
- each task retries twice, 5 minutes apart, with a 30-minute timeout;
- every task writes its own log in Airflow: page and record counts from the scraper, raw/dropped/clean counts from the cleaner, table counts from the loader. The `load` task also prints the number of rows in `anime` and fails if there are fewer than 200.

Airflow does not run natively on Windows, so the reproducible way to start it is Docker (Docker Desktop on Windows/macOS). The image (`Dockerfile`) is `apache/airflow:2.10.5-python3.12` plus Playwright and Chromium; `docker-compose.yml` runs `airflow standalone` and mounts this folder at `/opt/airflow/project`, so the DAG writes results straight into `data/` here.

```bash
docker compose up -d --build                                   # first build takes a few minutes
docker compose exec airflow cat /opt/airflow/standalone_admin_password.txt   # password for user "admin"
```

Web UI: http://localhost:8080 (user `admin`). To run the DAG from the command line:

```bash
docker compose exec airflow airflow dags unpause anime_pipeline
docker compose exec airflow airflow dags trigger anime_pipeline
docker compose exec airflow airflow dags list-runs -d anime_pipeline
docker compose exec airflow airflow tasks states-for-dag-run anime_pipeline <run_id>
```

Task logs are in `airflow/logs/` (not committed). The final database is `data/output.db`. Stop with `docker compose down`.

To run the same steps by hand without Airflow:

```bash
python src/scraper.py && python src/cleaner.py && python src/loader.py
```

## Expected output

After a full run (by hand or through the DAG):

- `data/raw/anime_raw.jsonl`: about 320 JSON lines (8 pages × 40 cards), one per anime, with raw text values;
- `data/clean/anime_clean.csv`: about 320 rows with typed values (`score` float, `year` and `members` integers, genres joined by `|`); `data/clean/anime_clean.meta.json` gives the raw, dropped and clean counts;
- `data/output.db`: SQLite database with
  - `anime`: one row per title (at least 200; 320 on the confirmed run),
  - `genre`: one row per genre name (18),
  - `anime_genre`: title–genre links (688);
- running the pipeline again replaces the files and upserts the rows, so the row counts do not grow.

Example query:

```sql
SELECT g.name, COUNT(*) AS titles, ROUND(AVG(a.score), 2) AS avg_score
FROM anime a
JOIN anime_genre ag ON ag.anime_id = a.anime_id
JOIN genre g ON g.genre_id = ag.genre_id
GROUP BY g.name
ORDER BY titles DESC;
```

### Confirmed run

`docs/airflow_run/` holds the proof of two full DAG runs on 2026-12-13 (one scheduled, one manual), both `success`: `run_status.txt` (run and task states) and each task's Airflow log. Each run: 8 pages / 320 records scraped → 320 clean rows (0 dropped, 0 duplicates) → `anime` = 320 rows, `genre` = 18, `anime_genre` = 688. The second load left the counts unchanged, so a repeated load creates no duplicates.
