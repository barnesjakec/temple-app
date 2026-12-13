"""Build data/temples.json from Wikipedia and Wikimedia Commons.

Sources (no Church websites are read):
  - Wikipedia "List of temples of The Church of Jesus Christ of Latter-day Saints"
    for name, status, floor area, site area and dedication.
  - Wikipedia "Comparison of temples of The Church of Jesus Christ of Latter-day Saints"
    for height and announcement / groundbreaking dates where present.
  - Wikipedia GeoData for coordinates, and each article's lead image when it is
    a free file on Wikimedia Commons (author and license recorded per photo).

Run: python scripts/build_data.py  (writes data/temples.json and data/build-report.txt)
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "temples.json"
REPORT = ROOT / "data" / "build-report.txt"

WP_API = "https://en.wikipedia.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
LIST_PAGE = "List of temples of The Church of Jesus Christ of Latter-day Saints"
COMPARE_PAGE = "Comparison of temples of The Church of Jesus Christ of Latter-day Saints"

SESSION = requests.Session()
SESSION.headers["User-Agent"] = "TempleAppDataBuilder/0.1 (private hobby app; weekly data refresh)"

FREE_LICENSE = re.compile(r"^(cc0|cc[- ]by|public domain|pd\b|pd-|gfdl|attribution)", re.I)

STATUS_MAP = [
    (re.compile(r"renovat", re.I), "renovation"),
    (re.compile(r"dedication scheduled|rededication scheduled", re.I), "dedication_scheduled"),
    (re.compile(r"groundbreaking", re.I), "groundbreaking_scheduled"),
    (re.compile(r"construction", re.I), "construction"),
    (re.compile(r"announced", re.I), "announced"),
    (re.compile(r"operating|dedicated", re.I), "operating"),
    (re.compile(r"closed", re.I), "closed"),
]

log_lines: list[str] = []


def log(msg: str) -> None:
    print(msg)
    log_lines.append(msg)


def api_get(url: str, params: dict, tries: int = 8) -> dict:
    params = {"format": "json", "formatversion": "2", "maxlag": "5", **params}
    for attempt in range(tries):
        r = SESSION.get(url, params=params, timeout=60)
        if r.status_code == 429 or r.status_code >= 500 or "maxlag" in r.text[:200]:
            wait = r.headers.get("Retry-After", "")
            time.sleep(int(wait) if wait.isdigit() else 5 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.json()
    r.raise_for_status()
    return {}


def page_html(title: str) -> BeautifulSoup:
    data = api_get(WP_API, {"action": "parse", "page": title, "prop": "text", "redirects": 1})
    return BeautifulSoup(data["parse"]["text"], "html.parser")


def clean(text: str) -> str:
    text = re.sub(r"\[[^\]]*\]", "", text)  # footnote markers
    return re.sub(r"\s+", " ", text).strip()


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def number_from(text: str, unit_pattern: str) -> float | None:
    m = re.search(r"([\d,]+(?:\.\d+)?)\s*" + unit_pattern, text)
    return float(m.group(1).replace(",", "")) if m else None


def parse_date(text: str) -> str | None:
    text = clean(text)
    for fmt in ("%B %d, %Y", "%d %B %Y", "%B %Y", "%Y"):
        m = re.search(
            {
                "%B %d, %Y": r"[A-Z][a-z]+ \d{1,2}, \d{4}",
                "%d %B %Y": r"\d{1,2} [A-Z][a-z]+ \d{4}",
                "%B %Y": r"[A-Z][a-z]+ \d{4}",
                "%Y": r"\b\d{4}\b",
            }[fmt],
            text,
        )
        if m:
            try:
                d = dt.datetime.strptime(m.group(0), fmt).date()
                return d.isoformat() if fmt in ("%B %d, %Y", "%d %B %Y") else d.isoformat()[: 7 if fmt == "%B %Y" else 4]
            except ValueError:
                continue
    return None


def expand_table(table) -> tuple[list[str], list[list]]:
    """Return flattened header names and body rows as lists of <td>/<th> cells,
    with rowspan/colspan expanded so every row lines up with the headers."""
    rows = table.find_all("tr")
    grid: list[list] = []
    pending: dict[int, tuple[object, int]] = {}
    for tr in rows:
        cells = tr.find_all(["td", "th"], recursive=False)
        row: list = []
        col = 0
        it = iter(cells)
        while True:
            if col in pending:
                cell, left = pending[col]
                row.append(cell)
                if left - 1 > 0:
                    pending[col] = (cell, left - 1)
                else:
                    del pending[col]
                col += 1
                continue
            cell = next(it, None)
            if cell is None:
                break
            span = int(re.sub(r"\D", "", cell.get("colspan", "1")) or 1)
            rspan = int(re.sub(r"\D", "", cell.get("rowspan", "1")) or 1)
            for _ in range(span):
                row.append(cell)
                if rspan > 1:
                    pending[col] = (cell, rspan - 1)
                col += 1
        grid.append(row)

    header_rows = []
    for row in grid:
        if row and all(c.name == "th" for c in row):
            header_rows.append(row)
        else:
            break
    width = max((len(r) for r in grid), default=0)
    headers = []
    for i in range(width):
        parts = []
        for hr in header_rows:
            if i < len(hr):
                t = clean(hr[i].get_text(" "))
                if t and (not parts or parts[-1] != t):
                    parts.append(t)
        headers.append(" / ".join(parts).lower())
    body = [r for r in grid[len(header_rows):] if any(c.name == "td" for c in r)]
    return headers, body


def find_col(headers: list[str], *needles: str) -> int | None:
    for i, h in enumerate(headers):
        if all(n in h for n in needles):
            return i
    return None


def first_col(headers: list[str], *options) -> int | None:
    """First match among options; each option is a string or a tuple of needles."""
    for opt in options:
        i = find_col(headers, *((opt,) if isinstance(opt, str) else opt))
        if i is not None:
            return i
    return None


def status_of(label: str, section: str) -> str:
    for text in (label, section):
        for pat, key in STATUS_MAP:
            if text and pat.search(text):
                return key
    return "other"


def section_heading(table) -> str:
    h = table.find_previous(["h2", "h3"])
    return clean(h.get_text(" ")) if h else ""


def temple_link(cell):
    for a in cell.find_all("a", href=True):
        href = a["href"]
        if href.startswith("/wiki/") and ":" not in href[6:] and "temple" in href.lower():
            return a.get("title") or a.get_text()
    return None


def parse_list() -> list[dict]:
    soup = page_html(LIST_PAGE)
    temples: dict[str, dict] = {}
    for table in soup.select("table.wikitable"):
        headers, body = expand_table(table)
        name_i = find_col(headers, "name")
        if name_i is None:
            continue
        status_i = find_col(headers, "status")
        num_i = first_col(headers, "nº", "no.", "#")
        floor_i = first_col(headers, "floor", "area")
        site_i = find_col(headers, "site")
        ded_i = first_col(headers, ("dedicat", "date"), "dedicat")
        by_i = first_col(headers, ("dedicat", "by"), "by")
        section = section_heading(table)
        for row in body:
            if name_i >= len(row):
                continue
            name_cell = row[name_i]
            name = clean(name_cell.get_text(" "))
            if not name or "temple" not in name.lower():
                continue
            title = temple_link(name_cell)
            label = clean(row[status_i].get_text(" ")) if status_i is not None and status_i < len(row) else ""
            get = lambda i: clean(row[i].get_text(" ")) if i is not None and i < len(row) else ""
            t = {
                "id": slugify(name),
                "name": name,
                "number": int(get(num_i)) if get(num_i).isdigit() else None,
                "status": status_of(label, section),
                "statusLabel": label or section,
                "listSection": section,
                "wikipediaTitle": title,
                "floorAreaSqFt": number_from(get(floor_i), r"sq\s*ft"),
                "siteAreaAcres": number_from(get(site_i), r"acres?") if site_i is not None else None,
                "dedicated": parse_date(get(ded_i)) if ded_i is not None else None,
                "dedicatedBy": get(by_i) or None,
            }
            # The first table a temple appears in wins (dedicated temples table first).
            temples.setdefault(t["id"], t)
    log(f"List page: {len(temples)} temples")
    by_section: dict[str, int] = {}
    for t in temples.values():
        by_section[t["listSection"]] = by_section.get(t["listSection"], 0) + 1
    log("List sections: " + "; ".join(f"{k}: {v}" for k, v in by_section.items()))
    odd = [t["name"] for t in temples.values() if not t.get("wikipediaTitle")]
    log(f"Rows without a temple article link ({len(odd)}): {odd[:40]}")
    return list(temples.values())


def parse_comparison(temples: list[dict]) -> None:
    try:
        soup = page_html(COMPARE_PAGE)
    except Exception as e:  # page is optional
        log(f"Comparison page skipped: {e}")
        return
    by_id = {t["id"]: t for t in temples}
    hits = 0
    for table in soup.select("table.wikitable"):
        headers, body = expand_table(table)
        name_i = first_col(headers, "name", "temple")
        log(f"Comparison table headers: {headers}")
        if name_i is None:
            continue
        cols = {
            "heightFt": find_col(headers, "height"),
            "announced": find_col(headers, "announce"),
            "groundbreaking": find_col(headers, "groundbreak"),
            "style": first_col(headers, "style", "design"),
            "spires": find_col(headers, "spire"),
        }
        for row in body:
            if name_i >= len(row):
                continue
            t = by_id.get(slugify(clean(row[name_i].get_text(" "))))
            if not t:
                continue
            hits += 1
            for key, i in cols.items():
                if i is None or i >= len(row):
                    continue
                text = clean(row[i].get_text(" "))
                if not text:
                    continue
                if key == "heightFt":
                    v = number_from(text, r"(?:ft|feet|′)")
                    if v:
                        t["heightFt"] = v
                elif key in ("announced", "groundbreaking"):
                    d = parse_date(text)
                    if d:
                        t[key] = d
                else:
                    t[key] = text
    log(f"Comparison page: matched {hits} rows")


def batched(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i : i + n]


def add_coords_and_images(temples: list[dict]) -> None:
    titled = [t for t in temples if t.get("wikipediaTitle")]
    by_title = {t["wikipediaTitle"]: t for t in titled}
    for chunk in batched(list(by_title), 50):
        data = api_get(
            WP_API,
            {
                "action": "query",
                "titles": "|".join(chunk),
                "redirects": 1,
                "prop": "coordinates|pageimages|pageprops",
                "piprop": "name",
                "ppprop": "wikibase_item",
                "colimit": "max",
            },
        )
        q = data.get("query", {})
        alias = {r["to"]: r["from"] for r in q.get("redirects", [])}
        alias.update({n["to"]: n["from"] for n in q.get("normalized", [])})
        for page in q.get("pages", []):
            orig = page["title"]
            while orig in alias:
                orig = alias[orig]
            t = by_title.get(orig) or by_title.get(page["title"])
            if not t:
                continue
            t["wikipediaTitle"] = page["title"]
            t["wikipediaUrl"] = "https://en.wikipedia.org/wiki/" + page["title"].replace(" ", "_")
            coords = page.get("coordinates")
            if coords:
                t["location"] = {"lat": round(coords[0]["lat"], 6), "lon": round(coords[0]["lon"], 6)}
            if page.get("pageimage"):
                t["_pageimage"] = page["pageimage"]
            if page.get("pageprops", {}).get("wikibase_item"):
                t["wikidataId"] = page["pageprops"]["wikibase_item"]
        time.sleep(0.5)

    # Photo license check on Commons. Files that only exist on English Wikipedia
    # are usually fair-use renderings, so they come back missing here and are skipped.
    files = sorted({t["_pageimage"] for t in temples if t.get("_pageimage")})
    info: dict[str, dict] = {}
    for chunk in batched(files, 20):
        time.sleep(2)
        data = api_get(
            COMMONS_API,
            {
                "action": "query",
                "titles": "|".join("File:" + f for f in chunk),
                "prop": "imageinfo",
                "iiprop": "url|extmetadata|size",
                "iiurlwidth": 1280,
            },
        )
        norm = {n["to"]: n["from"] for n in data.get("query", {}).get("normalized", [])}
        for page in data.get("query", {}).get("pages", []):
            if page.get("missing") or "imageinfo" not in page:
                continue
            title = norm.get(page["title"], page["title"])
            info[title[5:]] = page["imageinfo"][0]
        time.sleep(0.5)

    skipped = 0
    for t in temples:
        f = t.pop("_pageimage", None)
        t.setdefault("location", None)
        t["photo"] = None
        if not f:
            continue
        ii = info.get(f) or info.get(f.replace("_", " "))
        if not ii:
            skipped += 1
            continue
        meta = ii.get("extmetadata", {})
        lic = clean(BeautifulSoup(meta.get("LicenseShortName", {}).get("value", ""), "html.parser").get_text())
        if meta.get("NonFree", {}).get("value") or not FREE_LICENSE.search(lic):
            skipped += 1
            continue
        t["photo"] = {
            "file": f,
            "pageUrl": ii.get("descriptionurl"),
            "url": ii.get("url"),
            "thumbUrl": ii.get("thumburl"),
            "width": ii.get("width"),
            "height": ii.get("height"),
            "author": clean(BeautifulSoup(meta.get("Artist", {}).get("value", ""), "html.parser").get_text()) or None,
            "license": lic,
            "licenseUrl": meta.get("LicenseUrl", {}).get("value"),
        }
    log(f"Photos: {sum(1 for t in temples if t['photo'])} free, {skipped} skipped as non-free or not on Commons")


EASY = {
    "salt-lake-temple", "washington-d-c-temple", "laie-hawaii-temple", "nauvoo-illinois-temple",
    "san-diego-california-temple", "kirtland-temple", "mesa-arizona-temple", "manti-utah-temple",
    "los-angeles-california-temple", "st-george-utah-temple", "idaho-falls-idaho-temple",
}


def game_hints(temples: list[dict]) -> None:
    """Starting difficulty: famous one-of-a-kind shapes are easy, small standard
    designs (floor area under 15,000 sq ft, dedicated 1998-2003) are hard,
    the rest medium. Jake can move any temple."""
    for t in temples:
        eligible = bool(t.get("photo")) and t["status"] in ("operating", "renovation", "dedication_scheduled", "closed")
        year = int(t["dedicated"][:4]) if t.get("dedicated") else None
        area = t.get("floorAreaSqFt")
        if t["id"] in EASY:
            level = "easy"
        elif area and area < 15000 and year and 1998 <= year <= 2003:
            level = "hard"
        else:
            level = "medium"
        t["game"] = {"eligible": eligible, "difficulty": level, "lookalikeGroup": "small-standard-1998" if level == "hard" else None}


def main() -> int:
    temples = parse_list()
    if len(temples) < 300:
        log(f"STOP: only {len(temples)} temples parsed, expected about 385. Not writing the file.")
        REPORT.write_text("\n".join(log_lines) + "\n")
        return 1
    parse_comparison(temples)
    try:
        add_coords_and_images(temples)
    except requests.HTTPError as e:
        log(f"WARNING: coordinates/photos step stopped early: {e}")
        for t in temples:
            t.pop("_pageimage", None)
            t.setdefault("location", None)
            t.setdefault("photo", None)
    game_hints(temples)
    temples.sort(key=lambda t: t["name"].lower())

    counts: dict[str, int] = {}
    for t in temples:
        counts[t["status"]] = counts.get(t["status"], 0) + 1
    log("Status counts: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    log(f"With coordinates: {sum(1 for t in temples if t['location'])}")
    log(f"With height: {sum(1 for t in temples if t.get('heightFt'))}")
    log(f"With floor area: {sum(1 for t in temples if t.get('floorAreaSqFt'))}")

    out = {
        "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "sources": {
            "list": "https://en.wikipedia.org/wiki/" + LIST_PAGE.replace(" ", "_"),
            "comparison": "https://en.wikipedia.org/wiki/" + COMPARE_PAGE.replace(" ", "_"),
            "textLicense": "Facts from Wikipedia (CC BY-SA 4.0). Photos: see each photo's license.",
        },
        "statusCounts": counts,
        "temples": temples,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    REPORT.write_text("\n".join(log_lines) + "\n")
    log(f"Wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
