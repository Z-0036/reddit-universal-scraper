"""
Batonz.jp M&A listing scraper
Scrapes sell cases filtered by Tokyo area and transfer value < 100M JPY
Outputs to Excel with columns: 事業内容, 地域, 売上高, 純資産, 交渉対象, 譲渡希望額
"""

import requests
from bs4 import BeautifulSoup
import pandas as pd
import time
import re
import sys

BASE_URL = "https://batonz.jp/sell_cases/"

PARAMS = {
    "sort": "high_net_sales",
    "transfer_value_ranges[]": [
        "0_1m", "1m_3m", "3m_5m", "5m_7_5m", "7_5m_10m",
        "10m_20m", "20m_30m", "30m_50m", "50m_75m", "75m_100m"
    ],
    "areas[]": ["15", "14", "13", "16"]
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def build_url(page: int) -> str:
    parts = [f"sort={PARAMS['sort']}"]
    for v in PARAMS["transfer_value_ranges[]"]:
        parts.append(f"transfer_value_ranges%5B%5D={v}")
    for a in PARAMS["areas[]"]:
        parts.append(f"areas%5B%5D={a}")
    if page > 1:
        parts.append(f"page={page}")
    return BASE_URL + "?" + "&".join(parts)


def clean_text(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text.strip())


def parse_listing_page(soup: BeautifulSoup) -> list[dict]:
    records = []

    # Each case card
    cards = soup.select("li.p-case-list__item, div.p-case-list__item, article.p-case-list__item")
    if not cards:
        # Try alternate selectors
        cards = soup.select("[class*='case-list__item'], [class*='caseListItem']")
    if not cards:
        cards = soup.select("li[class*='case']")

    print(f"  Found {len(cards)} cards on page", flush=True)

    for card in cards:
        record = {}

        # 事業内容 (business description)
        title_el = card.select_one(
            "[class*='title'], [class*='name'], [class*='business'], h2, h3, h4"
        )
        record["事業内容"] = clean_text(title_el.get_text()) if title_el else ""

        # 地域 (region)
        area_el = card.select_one(
            "[class*='area'], [class*='region'], [class*='location'], [class*='prefecture']"
        )
        record["地域"] = clean_text(area_el.get_text()) if area_el else ""

        # Extract all dt/dd pairs for structured data
        dts = card.select("dt")
        dds = card.select("dd")
        dd_map = {}
        for dt, dd in zip(dts, dds):
            key = clean_text(dt.get_text())
            val = clean_text(dd.get_text())
            dd_map[key] = val

        # 売上高 (revenue)
        record["売上高"] = (
            dd_map.get("売上高")
            or dd_map.get("年商")
            or _find_by_keywords(card, ["売上高", "年商"])
        )

        # 純資産 (net assets)
        record["純資産"] = (
            dd_map.get("純資産")
            or _find_by_keywords(card, ["純資産"])
        )

        # 交渉対象 (negotiation target)
        record["交渉対象"] = (
            dd_map.get("交渉対象")
            or dd_map.get("譲渡対象")
            or _find_by_keywords(card, ["交渉対象", "譲渡対象"])
        )

        # 譲渡希望額 (desired transfer price)
        record["譲渡希望額"] = (
            dd_map.get("譲渡希望額")
            or dd_map.get("売却希望額")
            or _find_by_keywords(card, ["譲渡希望額", "売却希望額"])
        )

        # Only include records that have at least some data
        if any(record.values()):
            records.append(record)

    return records


def _find_by_keywords(card, keywords: list[str]) -> str:
    """Search card text for label+value patterns."""
    text = card.get_text(separator="\n")
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    for i, line in enumerate(lines):
        for kw in keywords:
            if kw in line:
                # Return the value on the same or next line
                val = line.replace(kw, "").strip().lstrip("：:").strip()
                if val:
                    return val
                if i + 1 < len(lines):
                    return lines[i + 1]
    return ""


def get_total_pages(soup: BeautifulSoup) -> int:
    # Look for pagination
    pager = soup.select("a[class*='pager'], a[class*='page'], nav[class*='page'] a")
    pages = []
    for a in pager:
        txt = a.get_text(strip=True)
        if txt.isdigit():
            pages.append(int(txt))
    return max(pages) if pages else 1


def scrape_all() -> pd.DataFrame:
    all_records = []
    session = requests.Session()
    session.headers.update(HEADERS)

    print("Fetching page 1...", flush=True)
    url = build_url(1)
    resp = session.get(url, timeout=30)
    resp.raise_for_status()
    resp.encoding = "utf-8"

    soup = BeautifulSoup(resp.text, "html.parser")
    total_pages = get_total_pages(soup)
    print(f"Total pages: {total_pages}", flush=True)

    records = parse_listing_page(soup)
    all_records.extend(records)
    print(f"  Extracted {len(records)} records", flush=True)

    for page in range(2, total_pages + 1):
        print(f"Fetching page {page}...", flush=True)
        time.sleep(1.5)
        url = build_url(page)
        resp = session.get(url, timeout=30)
        resp.raise_for_status()
        resp.encoding = "utf-8"
        soup = BeautifulSoup(resp.text, "html.parser")
        records = parse_listing_page(soup)
        all_records.extend(records)
        print(f"  Extracted {len(records)} records", flush=True)

    columns = ["事業内容", "地域", "売上高", "純資産", "交渉対象", "譲渡希望額"]
    df = pd.DataFrame(all_records, columns=columns)
    return df


def debug_html(soup: BeautifulSoup):
    """Print HTML structure to help debug selectors."""
    # Find first card-like element
    for tag in soup.find_all(True):
        cls = " ".join(tag.get("class", []))
        if "case" in cls.lower() or "card" in cls.lower() or "list__item" in cls.lower():
            print(f"TAG: <{tag.name} class='{cls}'>")
            print(tag.prettify()[:2000])
            print("---")
            break


if __name__ == "__main__":
    debug_mode = "--debug" in sys.argv

    if debug_mode:
        session = requests.Session()
        session.headers.update(HEADERS)
        url = build_url(1)
        print(f"Fetching: {url}")
        resp = session.get(url, timeout=30)
        resp.encoding = "utf-8"
        soup = BeautifulSoup(resp.text, "html.parser")
        debug_html(soup)
        # Also dump all class names containing 'case' or 'item'
        seen = set()
        for tag in soup.find_all(True):
            cls = " ".join(tag.get("class", []))
            if ("case" in cls or "item" in cls or "card" in cls) and cls not in seen:
                seen.add(cls)
                print(f"  <{tag.name} class='{cls}'>")
        sys.exit(0)

    print("Starting batonz.jp scraper...")
    df = scrape_all()
    print(f"\nTotal records collected: {len(df)}")

    if df.empty:
        print("No data collected. Run with --debug to inspect HTML structure.")
        sys.exit(1)

    output_path = "/home/user/reddit-universal-scraper/batonz_tokyo_ma.xlsx"
    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="売却案件一覧")
        ws = writer.sheets["売却案件一覧"]
        # Auto-width columns
        for col in ws.columns:
            max_len = max((len(str(cell.value or "")) for cell in col), default=10)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 60)

    print(f"Saved to: {output_path}")
    print(df.head(10).to_string())
