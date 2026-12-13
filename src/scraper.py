"""Collect anime metadata from the JavaScript-rendered Anime List search page."""

import argparse
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import Error as PlaywrightError, sync_playwright


SEARCH_URL = "https://anime.significanthobbies.com/search"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
CARD_SELECTOR = 'a[href^="/anime/"] h4'


def extract_cards(page, page_number: int, scraped_at: str) -> list[dict]:
    """Read the rendered card elements, including their hover-only genre badges."""
    cards = page.locator(CARD_SELECTOR).evaluate_all(
        """headings => headings.map(heading => {
            const card = heading.closest('div.group');
            if (!card) return null;
            const link = heading.closest('a[href^="/anime/"]');
            const score = card.querySelector('div[class*="top-2"][class*="left-2"] span');
            const format = card.querySelector('div[class*="top-2"][class*="right-2"] span');
            const genres = [...card.querySelectorAll('div[class*="flex-wrap"] span')]
                .map(element => element.textContent.trim()).filter(Boolean);
            const metadata = card.querySelector('p[class*="min-h-8"]');
            const parts = [...(metadata?.querySelectorAll('span') || [])]
                .map(element => element.textContent.trim())
                .filter(value => value && value !== '•');
            return {
                path: link?.getAttribute('href') || '',
                title: heading.textContent.trim(),
                score_raw: score?.textContent.trim() || '',
                year_raw: parts.find(value => /^\\d{4}$/.test(value)) || '',
                format_raw: format?.textContent.trim() || '',
                genres_raw: genres,
                members_raw: parts.find(value => /users?$/i.test(value)) || ''
            };
        }).filter(Boolean)"""
    )

    records = []
    for card in cards:
        match = re.fullmatch(r"/anime/(\d+)", card["path"])
        if not match or not card["title"]:
            logging.warning("Skipping card without an ID or title: %s", card)
            continue
        records.append(
            {
                "anime_id": int(match.group(1)),
                "title": card["title"],
                "score_raw": card["score_raw"],
                "year_raw": card["year_raw"],
                "format_raw": card["format_raw"],
                "genres_raw": card["genres_raw"],
                "members_raw": card["members_raw"],
                "source_url": urljoin(SEARCH_URL, card["path"]),
                "scraped_at": scraped_at,
                "page": page_number,
            }
        )
    return records


def scrape(max_pages: int, headed: bool) -> list[dict]:
    scraped_at = datetime.now(timezone.utc).isoformat()
    unique_records = {}

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not headed)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            for attempt in range(1, 4):
                try:
                    page.goto(SEARCH_URL, wait_until="domcontentloaded", timeout=45000)
                    page.locator(CARD_SELECTOR).first.wait_for(timeout=45000)
                    break
                except PlaywrightError:
                    if attempt == 3:
                        raise
                    logging.warning("Search page did not load; retrying (%d/3)", attempt)
                    page.wait_for_timeout(attempt * 2000)

            for page_number in range(1, max_pages + 1):
                current = extract_cards(page, page_number, scraped_at)
                if not current:
                    raise RuntimeError(f"Page {page_number} has no usable anime cards")
                for record in current:
                    unique_records.setdefault(record["anime_id"], record)
                logging.info(
                    "Page %d: %d cards, %d unique records total",
                    page_number,
                    len(current),
                    len(unique_records),
                )

                if page_number == max_pages:
                    break
                next_button = page.get_by_role("button", name="Next")
                if next_button.is_disabled():
                    logging.info("Last search page reached")
                    break
                first_id = current[0]["anime_id"]
                next_button.click()
                page.wait_for_function(
                    """oldId => {
                        const heading = document.querySelector('a[href^="/anime/"] h4');
                        const href = heading?.closest('a')?.getAttribute('href');
                        return href && href !== `/anime/${oldId}`;
                    }""",
                    arg=first_id,
                    timeout=45000,
                )
                page.wait_for_timeout(350)
        finally:
            browser.close()

    return list(unique_records.values())


def main() -> None:
    parser = argparse.ArgumentParser(description="Scrape anime search results into JSONL")
    parser.add_argument("--pages", type=int, default=8, help="Maximum pages to visit (default: 8)")
    parser.add_argument("--min-records", type=int, default=300, help="Minimum unique records required (default: 300)")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "data/raw/anime_raw.jsonl")
    parser.add_argument("--headed", action="store_true", help="Show the browser window")
    args = parser.parse_args()

    if args.pages < 1 or args.min_records < 1:
        parser.error("--pages and --min-records must be positive")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    records = scrape(args.pages, args.headed)
    if len(records) < args.min_records:
        raise RuntimeError(
            f"Collected {len(records)} unique records, below the required {args.min_records}. "
            "Try more pages or review the site's current filters."
        )

    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
    temporary.replace(output)
    logging.info("Saved %d unique records to %s", len(records), output)


if __name__ == "__main__":
    main()
