from __future__ import annotations

import csv
import html
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable

import requests
from bs4 import BeautifulSoup


FEED_URL = "https://feeds.bbci.co.uk/news/rss.xml"
OUTPUT_FILE = Path("bbc_news.csv")
REQUEST_TIMEOUT = 20
MAX_ITEMS = 30
SESSION = requests.Session()
SESSION.trust_env = False


@dataclass
class NewsItem:
    serial_number: int
    article: str
    title: str
    gender: str
    date: str


def fetch_url(url: str) -> str:
    response = SESSION.get(
        url,
        timeout=REQUEST_TIMEOUT,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            )
        },
    )
    response.raise_for_status()
    return response.text


def clean_text(value: str) -> str:
    value = html.unescape(value or "")
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def parse_pub_date(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""

    formats = [
        "%a, %d %b %Y %H:%M:%S %Z",
        "%a, %d %b %Y %H:%M:%S %z",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return value


def parse_feed(feed_xml: str) -> list[dict[str, str]]:
    root = ET.fromstring(feed_xml)
    channel = root.find("channel")
    if channel is None:
        return []

    entries: list[dict[str, str]] = []
    for item in channel.findall("item"):
        title = clean_text(item.findtext("title", default=""))
        link = clean_text(item.findtext("link", default=""))
        description = clean_text(item.findtext("description", default=""))
        pub_date = parse_pub_date(item.findtext("pubDate", default=""))
        category = clean_text(item.findtext("category", default=""))

        if not title and not link:
            continue

        entries.append(
            {
                "title": title,
                "link": link,
                "description": description,
                "pub_date": pub_date,
                "category": category,
            }
        )

    return entries


def extract_article_text(url: str, fallback: str) -> str:
    if not url:
        return fallback

    try:
        page_html = fetch_url(url)
    except requests.RequestException:
        return fallback

    soup = BeautifulSoup(page_html, "html.parser")

    article_tag = soup.find("article")
    if article_tag is None:
        article_tag = soup.find("main")

    if article_tag is None:
        return fallback

    paragraphs = [
        clean_text(p.get_text(" ", strip=True))
        for p in article_tag.find_all("p")
    ]
    paragraphs = [p for p in paragraphs if p]

    if not paragraphs:
        return fallback

    return " ".join(paragraphs)


def extract_section(url: str, fallback: str) -> str:
    if not url:
        return fallback

    try:
        page_html = fetch_url(url)
    except requests.RequestException:
        return fallback

    soup = BeautifulSoup(page_html, "html.parser")

    for property_name in ("article:section", "section"):
        meta = soup.find("meta", attrs={"property": property_name})
        if meta and meta.get("content"):
            section = clean_text(meta.get("content", ""))
            if section:
                return section

    return fallback


def build_rows(entries: Iterable[dict[str, str]]) -> list[NewsItem]:
    rows: list[NewsItem] = []
    for index, entry in enumerate(entries, start=1):
        article_text = extract_article_text(entry["link"], entry["description"])
        section = extract_section(entry["link"], entry["category"] or "BBC News")
        rows.append(
            NewsItem(
                serial_number=index,
                article=article_text,
                title=entry["title"],
                gender=section,
                date=entry["pub_date"],
            )
        )
    return rows


def write_csv(rows: Iterable[NewsItem], output_file: Path) -> None:
    with output_file.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["serial_number", "article", "title", "gender", "date"])
        for row in rows:
            writer.writerow(
                [
                    row.serial_number,
                    row.article,
                    row.title,
                    row.gender,
                    row.date,
                ]
            )


def main() -> int:
    try:
        feed_xml = fetch_url(FEED_URL)
        entries = parse_feed(feed_xml)[:MAX_ITEMS]
        rows = build_rows(entries)
        write_csv(rows, OUTPUT_FILE)
    except requests.RequestException as exc:
        print(f"Failed to fetch BBC News data: {exc}", file=sys.stderr)
        return 1
    except ET.ParseError as exc:
        print(f"Failed to parse BBC feed: {exc}", file=sys.stderr)
        return 1

    print(f"Saved {len(rows)} rows to {OUTPUT_FILE.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
