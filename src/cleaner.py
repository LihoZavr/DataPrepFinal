"""Clean the raw anime JSONL file and write a typed CSV for the loading stage.

Missing-value rules (no values are invented):
- A record without a valid anime_id or a non-empty title is dropped.
- Any other field that is empty or cannot be parsed becomes NULL (an empty CSV cell).
- Duplicate anime_id rows keep the most recently scraped record.
"""

import argparse
import csv
import json
import logging
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = PROJECT_ROOT / "data" / "raw" / "anime_raw.jsonl"
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "clean" / "anime_clean.csv"
LOG_PATH = PROJECT_ROOT / "data" / "clean" / "cleaner.log"

COLUMNS = [
    "anime_id",
    "title",
    "score",
    "year",
    "format",
    "genres",
    "members",
    "source_url",
    "scraped_at",
]
GENRE_SEPARATOR = "|"
SCORE_RANGE = (0.0, 10.0)
YEAR_RANGE = (1900, datetime.now(timezone.utc).year + 2)
MEMBER_MULTIPLIERS = {"": 1, "k": 1_000, "m": 1_000_000}


def normalize_text(value) -> str | None:
    """Return NFC text with trimmed, collapsed whitespace, or None if empty."""
    if value is None:
        return None
    text = unicodedata.normalize("NFC", str(value))
    text = re.sub(r"\s+", " ", text).strip()
    return text or None


def parse_anime_id(value) -> int | None:
    text = normalize_text(value)
    if text is None or not re.fullmatch(r"\d+", text):
        return None
    anime_id = int(text)
    return anime_id if anime_id > 0 else None


def parse_score(value) -> float | None:
    text = normalize_text(value)
    if text is None:
        return None
    try:
        score = float(text.replace(",", "."))
    except ValueError:
        return None
    low, high = SCORE_RANGE
    return round(score, 2) if low <= score <= high else None


def parse_year(value) -> int | None:
    text = normalize_text(value)
    if text is None or not re.fullmatch(r"\d{4}", text):
        return None
    year = int(text)
    low, high = YEAR_RANGE
    return year if low <= year <= high else None


def parse_members(value) -> int | None:
    """Turn strings such as '1523k users', '1.2M users' or '8,431 users' into an integer."""
    text = normalize_text(value)
    if text is None:
        return None
    match = re.fullmatch(r"([\d.,]+)\s*([km]?)\s*(?:users?|members?)?", text.lower())
    if not match:
        return None
    number_text, suffix = match.groups()
    number_text = number_text.replace(",", "")
    try:
        number = float(number_text)
    except ValueError:
        return None
    members = round(number * MEMBER_MULTIPLIERS[suffix])
    return members if members >= 0 else None


def normalize_genres(value) -> list[str]:
    """Return unique, whitespace-normalized genres in alphabetical order."""
    if value is None:
        return []
    if isinstance(value, str):
        value = re.split(r"[,|;]", value)
    genres = {}
    for item in value:
        genre = normalize_text(item)
        if genre:
            genres.setdefault(genre.casefold(), genre)
    return sorted(genres.values(), key=str.casefold)


def parse_timestamp(value) -> str | None:
    text = normalize_text(value)
    if text is None:
        return None
    try:
        return datetime.fromisoformat(text).astimezone(timezone.utc).isoformat()
    except ValueError:
        return None


def clean_record(raw: dict) -> dict | None:
    anime_id = parse_anime_id(raw.get("anime_id"))
    title = normalize_text(raw.get("title"))
    if anime_id is None or title is None:
        return None
    return {
        "anime_id": anime_id,
        "title": title,
        "score": parse_score(raw.get("score_raw")),
        "year": parse_year(raw.get("year_raw")),
        "format": normalize_text(raw.get("format_raw")),
        "genres": normalize_genres(raw.get("genres_raw")),
        "members": parse_members(raw.get("members_raw")),
        "source_url": normalize_text(raw.get("source_url")),
        "scraped_at": parse_timestamp(raw.get("scraped_at")),
    }


def read_jsonl(path: Path) -> tuple[list[dict], int]:
    records, bad_lines = [], 0
    with path.open(encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                bad_lines += 1
                logging.warning("Line %d is not valid JSON and is skipped", line_number)
    return records, bad_lines


def deduplicate(records: list[dict]) -> list[dict]:
    """Keep one row per anime_id: the latest scraped_at, or the first seen on a tie."""
    best = {}
    for record in records:
        current = best.get(record["anime_id"])
        if current is None or (record["scraped_at"] or "") > (current["scraped_at"] or ""):
            best[record["anime_id"]] = record
    return sorted(best.values(), key=lambda row: row["anime_id"])


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    **row,
                    "genres": GENRE_SEPARATOR.join(row["genres"]),
                }
            )
    temporary.replace(path)


def null_counts(rows: list[dict]) -> dict:
    counts = {}
    for column in COLUMNS:
        counts[column] = sum(
            1 for row in rows if row[column] is None or row[column] == []
        )
    return counts


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(LOG_PATH, encoding="utf-8")],
    )

    raw_records, bad_lines = read_jsonl(args.input)
    cleaned = [clean_record(raw) for raw in raw_records]
    valid = [row for row in cleaned if row is not None]
    rows = deduplicate(valid)
    write_csv(rows, args.output)

    summary = {
        "input": str(args.input.relative_to(PROJECT_ROOT) if args.input.is_relative_to(PROJECT_ROOT) else args.input),
        "output": str(args.output.relative_to(PROJECT_ROOT) if args.output.is_relative_to(PROJECT_ROOT) else args.output),
        "cleaned_at": datetime.now(timezone.utc).isoformat(),
        "raw_records": len(raw_records),
        "invalid_json_lines": bad_lines,
        "dropped_missing_id_or_title": len(cleaned) - len(valid),
        "dropped_duplicates": len(valid) - len(rows),
        "clean_records": len(rows),
        "null_values": null_counts(rows),
        "missing_value_rule": (
            "Rows without anime_id or title are dropped; other empty or unparseable "
            "fields are stored as NULL. Values are never imputed."
        ),
    }
    meta_path = args.output.with_suffix(".meta.json")
    meta_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    logging.info(
        "Cleaned %d raw records into %d rows (%d dropped, %d duplicates) -> %s",
        len(raw_records),
        len(rows),
        summary["dropped_missing_id_or_title"],
        summary["dropped_duplicates"],
        summary["output"],
    )


if __name__ == "__main__":
    main()
