"""Load data/clean/anime_clean.csv into the SQLite database data/output.db.

The load is idempotent: anime rows are upserted by anime_id, and each title's
genre links are replaced, so running it again never creates duplicates.
"""

import argparse
import csv
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = PROJECT_ROOT / "data" / "clean" / "anime_clean.csv"
DEFAULT_DATABASE = PROJECT_ROOT / "data" / "output.db"
SCHEMA_PATH = PROJECT_ROOT / "sql" / "schema.sql"
GENRE_SEPARATOR = "|"

UPSERT_ANIME = """
INSERT INTO anime (anime_id, title, score, year, format, members, source_url, scraped_at, loaded_at)
VALUES (:anime_id, :title, :score, :year, :format, :members, :source_url, :scraped_at, :loaded_at)
ON CONFLICT (anime_id) DO UPDATE SET
    title = excluded.title,
    score = excluded.score,
    year = excluded.year,
    format = excluded.format,
    members = excluded.members,
    source_url = excluded.source_url,
    scraped_at = excluded.scraped_at,
    loaded_at = excluded.loaded_at
"""


def empty_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def to_int(value: str | None) -> int | None:
    value = empty_to_none(value)
    return int(value) if value is not None else None


def to_float(value: str | None) -> float | None:
    value = empty_to_none(value)
    return float(value) if value is not None else None


def read_rows(path: Path, loaded_at: str) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            genres = empty_to_none(row.get("genres"))
            rows.append(
                {
                    "anime_id": to_int(row["anime_id"]),
                    "title": empty_to_none(row["title"]),
                    "score": to_float(row.get("score")),
                    "year": to_int(row.get("year")),
                    "format": empty_to_none(row.get("format")),
                    "members": to_int(row.get("members")),
                    "source_url": empty_to_none(row.get("source_url")),
                    "scraped_at": empty_to_none(row.get("scraped_at")),
                    "loaded_at": loaded_at,
                    "genres": genres.split(GENRE_SEPARATOR) if genres else [],
                }
            )
    return rows


def genre_id(connection: sqlite3.Connection, name: str) -> int:
    connection.execute("INSERT OR IGNORE INTO genre (name) VALUES (?)", (name,))
    return connection.execute("SELECT genre_id FROM genre WHERE name = ?", (name,)).fetchone()[0]


def load(rows: list[dict], database: Path) -> None:
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        with connection:
            for row in rows:
                connection.execute(UPSERT_ANIME, row)
                connection.execute("DELETE FROM anime_genre WHERE anime_id = ?", (row["anime_id"],))
                connection.executemany(
                    "INSERT INTO anime_genre (anime_id, genre_id) VALUES (?, ?)",
                    [(row["anime_id"], genre_id(connection, name)) for name in row["genres"]],
                )
        counts = {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("anime", "genre", "anime_genre")
        }
        logging.info("Loaded %d CSV rows into %s; table counts: %s", len(rows), database, counts)
    finally:
        connection.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args()
    loaded_at = datetime.now(timezone.utc).isoformat()
    load(read_rows(args.input, loaded_at), args.database)


if __name__ == "__main__":
    main()
