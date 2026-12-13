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
