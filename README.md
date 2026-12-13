# Anime List scraper

This component visits the JavaScript-rendered search page and writes one JSON object per anime to `data/raw/anime_raw.jsonl`.

From this directory:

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
