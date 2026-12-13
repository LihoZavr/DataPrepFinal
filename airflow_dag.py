"""Airflow DAG: scrape -> clean -> load for the anime dataset.

Each stage runs the project's own script, so the same commands work by hand
and inside Airflow. Every task's output (page counts, raw/dropped/clean
record counts, table counts) lands in that task's Airflow log.
"""

import os
from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG

try:  # Airflow 3
    from airflow.providers.standard.operators.bash import BashOperator
except ImportError:  # Airflow 2
    from airflow.operators.bash import BashOperator


PROJECT_DIR = Path(os.environ.get("ANIME_PROJECT_DIR", Path(__file__).resolve().parent))
PYTHON = os.environ.get("ANIME_PYTHON", "python")
MIN_ROWS = int(os.environ.get("ANIME_MIN_ROWS", "200"))

default_args = {
    "owner": "data-prep-team",
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "execution_timeout": timedelta(minutes=30),
}

with DAG(
    dag_id="anime_pipeline",
    description="Scrape anime search results, clean them and load into SQLite",
    start_date=datetime(2026, 12, 1),
    schedule="@daily",  # no more than once every 24 hours
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    tags=["anime", "etl"],
) as dag:
    scrape = BashOperator(
        task_id="scrape",
        bash_command=f'set -euo pipefail; cd "{PROJECT_DIR}"; '
        f'{PYTHON} src/scraper.py; '
        'echo "raw lines: $(wc -l < data/raw/anime_raw.jsonl)"',
    )

    clean = BashOperator(
        task_id="clean",
        bash_command=f'set -euo pipefail; cd "{PROJECT_DIR}"; '
        f'{PYTHON} src/cleaner.py; '
        "cat data/clean/anime_clean.meta.json",
    )

    load = BashOperator(
        task_id="load",
        bash_command=f'set -euo pipefail; cd "{PROJECT_DIR}"; '
        f'{PYTHON} src/loader.py; '
        f'{PYTHON} - <<\'EOF\'\n'
        "import sqlite3, sys\n"
        "count = sqlite3.connect('data/output.db').execute('SELECT COUNT(*) FROM anime').fetchone()[0]\n"
        "print(f'anime rows in data/output.db: {count}')\n"
        f"if count < {MIN_ROWS}:\n"
        f"    sys.exit(f'Expected at least {MIN_ROWS} rows, got {{count}}')\n"
        "EOF\n",
    )

    scrape >> clean >> load
