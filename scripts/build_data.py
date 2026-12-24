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
            time.sleep(min(int(wait), 30) if wait.isdigit() else 5 * (attempt + 1))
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
        ded_i = next((i for i, h in enumerate(headers) if "dedicat" in h and "date" in h and "scheduled" not in h), None)
        sched_i = next((i for i, h in enumerate(headers) if "dedication scheduled" in h and "date" in h), None)
        by_i = first_col(headers, ("dedicat", "by"), "by")
        closed_i = first_col(headers, "closed", "closure")
        reopen_i = first_col(headers, "reopen", "rededicat")
        section = section_heading(table)
        log(f"List table '{section}' headers: {headers}")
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
                "dedicationScheduled": parse_date(get(sched_i)) if sched_i is not None else None,
                "renovationClosed": parse_date(get(closed_i)) if closed_i is not None else None,
                "renovationReopened": parse_date(get(reopen_i)) if reopen_i is not None else None,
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
    by_title = {norm_title(t["wikipediaTitle"]): t for t in temples if t.get("wikipediaTitle")}

    def match(cell):
        title = temple_link(cell)
        if title and norm_title(title) in by_title:
            return by_title[norm_title(title)]
        name = clean(cell.get_text(" "))
        for cand in (name, name + " Temple"):
            if slugify(cand) in by_id:
                return by_id[slugify(cand)]
        return None

    int_cols = {"baptistries": "baptistries", "endowment rooms": "endowmentRooms", "sealing rooms": "sealingRooms"}
    text_cols = {"endowment style": "endowmentStyle", "style": "style", "designer": "designer"}
    hits = unmatched = 0
    for table in soup.select("table.wikitable"):
        headers, body = expand_table(table)
        name_i = first_col(headers, "name", "temple")
        log(f"Comparison table headers: {headers}")
        if name_i is None:
            continue
        for row in body:
            if name_i >= len(row):
                continue
            t = match(row[name_i])
            if not t:
                unmatched += 1
                continue
            hits += 1
            for i, h in enumerate(headers):
                if i >= len(row) or i == name_i:
                    continue
                text = clean(row[i].get_text(" "))
                if not text or text in ("—", "-", "N/A", "TBA", "TBD"):
                    continue
                if h == "height":
                    v = number_from(text, r"(?:ft|feet|′)")
                    if v:
                        t["heightFt"] = v
                elif h in int_cols:
                    m = re.match(r"(\d+)", text)
                    if m:
                        t[int_cols[h]] = int(m.group(1))
                elif h in text_cols:
                    t[text_cols[h]] = text
                elif h == "announcement / date":
                    t["announced"] = parse_date(text) or t.get("announced")
                elif h == "groundbreaking / date":
                    t["groundbreaking"] = parse_date(text) or t.get("groundbreaking")
                elif h == "dedication / date" and not t.get("dedicated"):
                    t["dedicated"] = parse_date(text)
                elif "rededication" in h and h.endswith("/ date"):
                    d = parse_date(text)
                    if d and d not in t.setdefault("rededications", []):
                        t["rededications"].append(d)
    for t in temples:
        if t.get("rededications"):
            t["rededications"].sort()
    log(f"Comparison page: matched {hits} rows, {unmatched} unmatched")


def norm_title(title: str) -> str:
    return title.replace("_", " ").strip().lower()


def batched(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i : i + n]


def query_all(url: str, params: dict) -> list[dict]:
    """action=query with continuation; returns merged pages plus redirect/normalize maps."""
    pages: dict[str, dict] = {}
    alias: dict[str, str] = {}
    cont: dict = {}
    while True:
        data = api_get(url, {**params, **cont})
        q = data.get("query", {})
        for r in q.get("redirects", []) + q.get("normalized", []):
            alias[r["to"]] = r["from"]
        for page in q.get("pages", []):
            cur = pages.setdefault(page["title"], {})
            for k, v in page.items():
                if isinstance(v, list) and isinstance(cur.get(k), list):
                    cur[k].extend(v)
                else:
                    cur.setdefault(k, v)
        if "continue" not in data:
            break
        cont = data["continue"]
        time.sleep(0.5)
    return list(pages.values()), alias


def add_coords_and_images(temples: list[dict]) -> None:
    by_title = {t["wikipediaTitle"]: t for t in temples if t.get("wikipediaTitle")}
    for chunk in batched(list(by_title), 50):
        pages, alias = query_all(
            WP_API,
            {
                "action": "query",
                "titles": "|".join(chunk),
                "redirects": 1,
                "prop": "coordinates|pageimages|pageprops",
                "piprop": "name",
                "pilimit": 50,
                "ppprop": "wikibase_item",
                "coprimary": "all",
                "colimit": "max",
            },
        )
        for page in pages:
            orig = page["title"]
            seen = set()
            while orig in alias and orig not in seen:
                seen.add(orig)
                orig = alias[orig]
            t = by_title.get(orig) or by_title.get(page["title"])
            if not t:
                continue
            t["wikipediaTitle"] = page["title"]
            t["wikipediaUrl"] = "https://en.wikipedia.org/wiki/" + page["title"].replace(" ", "_")
            coords = page.get("coordinates") or []
            coords.sort(key=lambda c: 0 if c.get("primary") else 1)
            if coords:
                t["location"] = {"lat": round(coords[0]["lat"], 6), "lon": round(coords[0]["lon"], 6), "source": "wikipedia"}
            if page.get("pageimage"):
                t["_pageimage"] = page["pageimage"]
            if page.get("pageprops", {}).get("wikibase_item"):
                t["wikidataId"] = page["pageprops"]["wikibase_item"]
        time.sleep(0.5)

    try:
        enrich_wikidata(temples)
    except Exception as e:  # rate limits here shouldn't cost the photos
        log(f"Wikidata step skipped: {e}")
        for t in temples:
            t.pop("_countryId", None)

    # Photo license check on Commons. Files that only exist on English Wikipedia
    # are usually fair-use renderings, so they come back missing here and are skipped.
    files = sorted({t["_pageimage"] for t in temples if t.get("_pageimage")})
    info = commons_info(files)
    skipped = 0
    for t in temples:
        f = t.pop("_pageimage", None)
        t.setdefault("location", None)
        t["photo"] = None
        if not f:
            continue
        p = info.get(f.replace("_", " "))
        if not p:
            skipped += 1
            continue
        t["photo"] = p
    # Hand-checked newest photos chosen by silhouettes_v2.py win over Wikipedia's lead photo.
    picks_file = ROOT / "data" / "photo-picks.json"
    if picks_file.exists():
        picks = json.loads(picks_file.read_text())
        for t in temples:
            if t.get("id") in picks:
                t["photo"] = picks[t["id"]]
    log(f"Photos: {sum(1 for t in temples if t['photo'])} free, {skipped} skipped as non-free or not on Commons")


def commons_info(files: list[str]) -> dict[str, dict]:
    """License-checked photo records keyed by file name (spaces, no 'File:')."""
    out: dict[str, dict] = {}
    for chunk in batched(files, 20):
        time.sleep(2)
        pages, _ = query_all(
            COMMONS_API,
            {
                "action": "query",
                "titles": "|".join("File:" + f for f in chunk),
                "prop": "imageinfo",
                "iiprop": "url|extmetadata|size|mime",
                "iiurlwidth": 960,
            },
        )
        for page in pages:
            if page.get("missing") or not page.get("imageinfo"):
                continue
            ii = page["imageinfo"][0]
            meta = ii.get("extmetadata", {})
            lic = clean(BeautifulSoup(meta.get("LicenseShortName", {}).get("value", ""), "html.parser").get_text())
            if meta.get("NonFree", {}).get("value") or not FREE_LICENSE.search(lic):
                continue
            name = page["title"][5:]
            out[name] = {
                "file": name.replace(" ", "_"),
                "pageUrl": ii.get("descriptionurl"),
                "url": ii.get("url", "").split("?")[0],
                "thumbUrl": (ii.get("thumburl") or "").split("?")[0] or None,
                "width": ii.get("width"),
                "height": ii.get("height"),
                "mime": ii.get("mime"),
                "author": clean(BeautifulSoup(meta.get("Artist", {}).get("value", ""), "html.parser").get_text()) or None,
                "license": lic,
                "licenseUrl": meta.get("LicenseUrl", {}).get("value"),
            }
    return out


WIKIDATA_API = "https://www.wikidata.org/w/api.php"


def enrich_wikidata(temples: list[dict]) -> None:
    """Country, coordinate fallback, elevation (where Wikidata has it) and Commons category."""
    ids = [t["wikidataId"] for t in temples if t.get("wikidataId")]
    entities: dict[str, dict] = {}
    for chunk in batched(ids, 50):
        data = api_get(WIKIDATA_API, {"action": "wbgetentities", "ids": "|".join(chunk), "props": "claims"})
        entities.update(data.get("entities", {}))
        time.sleep(0.5)

    def first(claims, prop):
        for c in claims.get(prop, []):
            v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
            if v is not None:
                return v
        return None

    country_ids = set()
    for t in temples:
        e = entities.get(t.get("wikidataId") or "", {})
        claims = e.get("claims", {})
        if not claims:
            continue
        coord = first(claims, "P625")
        if coord and not t.get("location"):
            t["location"] = {"lat": round(coord["latitude"], 6), "lon": round(coord["longitude"], 6), "source": "wikidata"}
        cat = first(claims, "P373")
        if cat:
            t["commonsCategory"] = cat
        elev = first(claims, "P2044")
        if elev and "amount" in elev:
            unit = elev.get("unit", "")
            v = float(elev["amount"])
            if unit.endswith("Q3710"):  # foot
                v = v * 0.3048
            t["_wdElevationM"] = round(v, 1)
        country = first(claims, "P17")
        if country:
            t["_countryId"] = country["id"]
            country_ids.add(country["id"])

    labels: dict[str, str] = {}
    for chunk in batched(sorted(country_ids), 50):
        data = api_get(WIKIDATA_API, {"action": "wbgetentities", "ids": "|".join(chunk), "props": "labels", "languages": "en"})
        for qid, e in data.get("entities", {}).items():
            labels[qid] = e.get("labels", {}).get("en", {}).get("value", "")
    for t in temples:
        cid = t.pop("_countryId", None)
        if cid and labels.get(cid):
            t["country"] = labels[cid]
    log(f"Wikidata: {len(entities)} items, country for {sum(1 for t in temples if t.get('country'))}")


US_STATES = [
    "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado", "Connecticut", "Delaware", "Florida",
    "Georgia", "Hawaii", "Idaho", "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana", "Maine",
    "Maryland", "Massachusetts", "Michigan", "Minnesota", "Mississippi", "Missouri", "Montana", "Nebraska",
    "Nevada", "New Hampshire", "New Jersey", "New Mexico", "New York", "North Carolina", "North Dakota", "Ohio",
    "Oklahoma", "Oregon", "Pennsylvania", "Rhode Island", "South Carolina", "South Dakota", "Tennessee", "Texas",
    "Utah", "Vermont", "Virginia", "Washington", "West Virginia", "Wisconsin", "Wyoming",
]
REGIONS = US_STATES + [
    "Alberta", "British Columbia", "Manitoba", "New Brunswick", "Nova Scotia", "Ontario", "Quebec", "Saskatchewan",
    "Chihuahua", "Sonora", "Baja California", "Nuevo León", "Jalisco", "Puebla",
]


COUNTRIES = [
    "United States", "Canada", "Mexico", "Guatemala", "El Salvador", "Honduras", "Nicaragua", "Costa Rica",
    "Panama", "Belize", "Dominican Republic", "Haiti", "Jamaica", "Puerto Rico", "Cuba", "Trinidad and Tobago",
    "Bahamas", "Barbados", "Colombia", "Venezuela", "Ecuador", "Peru", "Bolivia", "Chile", "Argentina",
    "Uruguay", "Paraguay", "Brazil", "Guyana", "Suriname", "United Kingdom", "England", "Scotland", "Wales",
    "Northern Ireland", "Ireland", "Portugal", "Spain", "France", "Belgium", "Netherlands", "Germany",
    "Switzerland", "Austria", "Italy", "Denmark", "Norway", "Sweden", "Finland", "Poland", "Czech Republic",
    "Hungary", "Ukraine", "Russia", "Romania", "Bulgaria", "Greece", "Cyprus", "Turkey", "Israel", "Lebanon",
    "United Arab Emirates", "UAE", "Bahrain", "Kazakhstan", "Mongolia", "India", "Pakistan", "Sri Lanka",
    "Bangladesh", "Nepal", "Thailand", "Cambodia", "Vietnam", "Laos", "Malaysia", "Singapore", "Indonesia",
    "Philippines", "Taiwan", "China", "Hong Kong", "Japan", "South Korea", "Korea", "Australia", "New Zealand",
    "Papua New Guinea", "Fiji", "Samoa", "American Samoa", "Tonga", "Tahiti", "French Polynesia", "Vanuatu",
    "Kiribati", "Marshall Islands", "Micronesia", "Guam", "Solomon Islands", "New Caledonia", "Nigeria", "Ghana",
    "Ivory Coast", "Côte d'Ivoire", "Sierra Leone", "Liberia", "Benin", "Togo", "Cameroon", "Gabon",
    "Republic of the Congo", "DR Congo", "Democratic Republic of the Congo", "Congo", "Angola", "Zambia",
    "Zimbabwe", "Mozambique", "Malawi", "Madagascar", "South Africa", "Botswana", "Namibia", "Kenya", "Uganda",
    "Tanzania", "Rwanda", "Burundi", "Ethiopia", "Cape Verde", "Senegal", "Mali", "Burkina Faso", "Niger",
    "Egypt", "Morocco", "Tunisia", "Cabo Verde", "Guinea", "Equatorial Guinea", "Lesotho", "Eswatini",
]


# Temples whose names don't follow "City Region Temple".
PLACE_OVERRIDES = {
    "salt-lake-temple": ("Salt Lake City", "Utah", "United States"),
    "washington-d-c-temple": ("Kensington", "Maryland", "United States"),
    "kirtland-temple": ("Kirtland", "Ohio", "United States"),
    "nauvoo-temple": ("Nauvoo", "Illinois", "United States"),
    "far-west-temple": ("Far West", "Missouri", "United States"),
    "adam-ondi-ahman-temple": ("Adam-ondi-Ahman", "Missouri", "United States"),
    "temple-lot": ("Independence", "Missouri", "United States"),
}


def add_places(temples: list[dict]) -> None:
    """City and state/province from the temple's name ('Boise Idaho Temple'),
    country from Wikidata. Names that don't follow the pattern keep city only."""
    for t in temples:
        base = re.sub(r"\s*\(.*?\)\s*", " ", t["name"])
        base = re.sub(r"\s+Temple\s*$", "", base).strip()
        country = t.get("country")
        region = None
        for r in sorted(REGIONS, key=len, reverse=True):
            if base.endswith(" " + r):
                region, base = r, base[: -len(r) - 1].strip()
                break
        if region in US_STATES and not country:
            t["country"] = country = "United States"
        if not country and region in REGIONS[50:58]:
            t["country"] = country = "Canada"
        if not country:
            for c in sorted(COUNTRIES, key=len, reverse=True):
                if base.endswith(" " + c) or base == c:
                    t["country"] = country = c
                    break
        if country:
            for c in sorted({country, "Mexico", "DR Congo", "Congo", "England", "Scotland"}, key=len, reverse=True):
                if base.endswith(" " + c):
                    base = base[: -len(c) - 1].strip()
                    break
        t["city"] = base or None
        t["region"] = region
        if t["id"] in PLACE_OVERRIDES:
            t["city"], t["region"], t["country"] = PLACE_OVERRIDES[t["id"]]
    log(f"Places: region for {sum(1 for t in temples if t.get('region'))}, country for {sum(1 for t in temples if t.get('country'))}")


def add_elevation(temples: list[dict]) -> None:
    """Ground elevation at each temple's coordinates from the Open-Meteo elevation API
    (Copernicus 90 m terrain model, CC BY 4.0). Falls back to Wikidata's value."""
    located = [t for t in temples if t.get("location")]
    got = 0
    for chunk in batched(located, 100):
        try:
            r = SESSION.get(
                "https://api.open-meteo.com/v1/elevation",
                params={
                    "latitude": ",".join(str(t["location"]["lat"]) for t in chunk),
                    "longitude": ",".join(str(t["location"]["lon"]) for t in chunk),
                },
                timeout=60,
            )
            r.raise_for_status()
            for t, v in zip(chunk, r.json().get("elevation", [])):
                if v is not None:
                    t["elevationM"] = round(float(v), 1)
                    t["elevationSource"] = "Copernicus DEM via Open-Meteo"
                    got += 1
        except Exception as e:
            log(f"Elevation lookup failed for a batch: {e}")
        time.sleep(1)
    for t in temples:
        wd = t.pop("_wdElevationM", None)
        if "elevationM" not in t and wd is not None:
            t["elevationM"], t["elevationSource"] = wd, "Wikidata"
    log(f"Elevation: {sum(1 for t in temples if 'elevationM' in t)} temples ({got} from terrain model)")


def add_derived(temples: list[dict]) -> None:
    """Values the superlatives sort on, worked out once here."""
    import math

    def days(a, b):
        try:
            return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days
        except (TypeError, ValueError):
            return None  # partial dates (year or month only) are skipped

    pts = [t for t in temples if t.get("location") and t["status"] not in ("other",)]
    for t in pts:
        la1, lo1 = math.radians(t["location"]["lat"]), math.radians(t["location"]["lon"])
        best, best_t = None, None
        for u in pts:
            if u is t:
                continue
            la2, lo2 = math.radians(u["location"]["lat"]), math.radians(u["location"]["lon"])
            a = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
            d = 6371.0 * 2 * math.asin(math.sqrt(a))
            if best is None or d < best:
                best, best_t = d, u
        if best is not None:
            t["nearestTemple"] = {"id": best_t["id"], "km": round(best, 1)}
    for t in temples:
        w = days(t.get("announced"), t.get("dedicated"))
        if w is not None and w >= 0:
            t["daysAnnouncedToDedicated"] = w
        b = days(t.get("groundbreaking"), t.get("dedicated"))
        if b is not None and b >= 0:
            t["daysGroundbreakingToDedicated"] = b
        t["rededicationCount"] = len(t.get("rededications", []))
        c, r = t.get("renovationClosed"), t.get("renovationReopened")
        if c and r:
            d = days(c, r)
            if d is not None and d >= 0:
                t["daysClosedForRenovation"] = d
        # Filled in by hand later; null means not tagged yet.
        t["handTagged"] = {"spireCount": None, "hasAngelMoroniStatue": None, "exteriorStone": None}
    slc = next((t for t in temples if t["id"] == "salt-lake-temple" and t.get("location")), None)
    if slc:
        la1, lo1 = math.radians(slc["location"]["lat"]), math.radians(slc["location"]["lon"])
        for t in temples:
            if not t.get("location"):
                continue
            la2, lo2 = math.radians(t["location"]["lat"]), math.radians(t["location"]["lon"])
            a = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
            t["kmFromSaltLake"] = round(6371.0 * 2 * math.asin(math.sqrt(a)), 1)


def wikitext_plain(v: str) -> str:
    v = re.sub(r"<ref[^>]*/>", "", v)
    v = re.sub(r"<ref[^>]*>.*?</ref>", "", v, flags=re.S)
    v = re.sub(r"<!--.*?-->", "", v, flags=re.S)
    v = re.sub(r"<br\s*/?>", ", ", v)
    v = re.sub(r"<[^>]+>", "", v)
    # {{convert|6800|sqft|...}} -> 6800 sqft
    v = re.sub(r"\{\{\s*convert\s*\|([^|}]+)\|([^|}]+)[^}]*\}\}", r"\1 \2", v, flags=re.I)
    v = re.sub(r"\{\{\s*(?:start date|dts|date)[^|}]*\|([^}]*)\}\}", lambda m: " ".join(p for p in m.group(1).split("|") if "=" not in p), v, flags=re.I)
    v = re.sub(r"\{\{\s*(?:plainlist|ubl|unbulleted list|flatlist|hlist)\s*\|", "", v, flags=re.I)
    v = re.sub(r"\{\{[^{}]*\}\}", "", v)
    v = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", v)
    v = re.sub(r"\[https?://\S+\s+([^\]]*)\]", r"\1", v)
    v = re.sub(r"'''?", "", v)
    v = re.sub(r"^\s*\*\s*", "", v, flags=re.M)
    v = v.replace("}}", "").replace("{{", "")
    return re.sub(r"\s+", " ", v).strip(" ,;")


def infobox_params(text: str) -> dict[str, str]:
    m = re.search(r"\{\{\s*Infobox[^|\n]*temple", text, flags=re.I)
    if not m:
        return {}
    # walk to the matching closing braces
    depth, i = 0, m.start()
    while i < len(text):
        if text.startswith("{{", i):
            depth, i = depth + 1, i + 2
            continue
        if text.startswith("}}", i):
            depth, i = depth - 1, i + 2
            if depth == 0:
                break
            continue
        i += 1
    body = text[m.start() + 2 : i - 2]
    # split on top-level pipes
    parts, buf, d = [], [], 0
    j = 0
    while j < len(body):
        two = body[j : j + 2]
        if two in ("{{", "[["):
            d += 1; buf.append(two); j += 2; continue
        if two in ("}}", "]]"):
            d -= 1; buf.append(two); j += 2; continue
        if body[j] == "|" and d == 0:
            parts.append("".join(buf)); buf = []; j += 1; continue
        buf.append(body[j]); j += 1
    parts.append("".join(buf))
    out = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            k = k.strip().lower().replace(" ", "_")
            v = wikitext_plain(v)
            if k and v:
                out[k] = v
    return out


INFOBOX_FIELDS = {
    # data-file field: infobox keys to try, in order
    "exteriorFinish": ("exterior_finish", "finish", "exterior"),
    "architect": ("architect", "designer", "architects"),
    "architecturalStyle": ("architectural_style", "style", "design"),
    "openHouse": ("open_house", "open_house_dates", "open_house_date"),
    "openHouseAttendance": ("open_house_attendance", "attendance", "visitors"),
    "ordinanceRooms": ("ordinance_rooms", "endowment_rooms", "instruction_rooms"),
    "sealingRoomsInfobox": ("sealing_rooms",),
    "siteAreaInfobox": ("site", "site_area"),
    "dedicatedByInfobox": ("dedicated_by", "dedicator"),
}


def add_infoboxes(temples: list[dict]) -> None:
    by_title = {t["wikipediaTitle"]: t for t in temples if t.get("wikipediaTitle")}
    key_counts: dict[str, int] = {}
    found = 0
    for chunk in batched(list(by_title), 50):
        pages, _ = query_all(WP_API, {
            "action": "query", "titles": "|".join(chunk), "prop": "revisions",
            "rvprop": "content", "rvslots": "main",
        })
        for page in pages:
            t = by_title.get(page["title"])
            revs = page.get("revisions") or []
            if not t or not revs:
                continue
            text = revs[0].get("slots", {}).get("main", {}).get("content", "")
            params = infobox_params(text)
            if not params:
                continue
            found += 1
            for k in params:
                key_counts[k] = key_counts.get(k, 0) + 1
            for field, keys in INFOBOX_FIELDS.items():
                for k in keys:
                    if params.get(k):
                        t[field] = params[k][:300]
                        break
        time.sleep(1)
    for t in temples:
        a = t.pop("openHouseAttendance", None)
        if a:
            n = re.search(r"([\d,]{3,})", a)
            t["openHouseAttendance"] = int(n.group(1).replace(",", "")) if n else None
            if t["openHouseAttendance"] is None:
                del t["openHouseAttendance"]
        for f in ("ordinanceRooms",):
            if t.get(f):
                n = re.match(r"(\d+)", t[f])
                t[f] = int(n.group(1)) if n else t[f]
        if not t.get("sealingRooms") and t.get("sealingRoomsInfobox"):
            n = re.match(r"(\d+)", t["sealingRoomsInfobox"])
            if n:
                t["sealingRooms"] = int(n.group(1))
        t.pop("sealingRoomsInfobox", None)
        if not t.get("dedicatedBy") and t.get("dedicatedByInfobox"):
            t["dedicatedBy"] = t["dedicatedByInfobox"]
        t.pop("dedicatedByInfobox", None)
        if not t.get("siteAreaAcres") and t.get("siteAreaInfobox"):
            t["siteAreaAcres"] = number_from(t["siteAreaInfobox"], r"(?:acres?|acre)")
        t.pop("siteAreaInfobox", None)
        # Written later in the app's own words, each with a link to its Church Newsroom source.
        t["designNotes"] = {"motifs": None, "motifsSource": None, "localTouches": None, "localTouchesSource": None}
    top = sorted(key_counts.items(), key=lambda kv: -kv[1])[:45]
    log(f"Infoboxes: {found} temples; keys seen: {top}")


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
        log(f"STOP: coordinates/photos step failed ({e}). Keeping the previous data file.")
        REPORT.write_text("\n".join(log_lines) + "\n")
        return 1
    try:
        add_infoboxes(temples)
    except Exception as e:
        log(f"Infobox step skipped: {e}")
    add_places(temples)
    add_elevation(temples)
    add_derived(temples)
    game_hints(temples)
    temples.sort(key=lambda t: t["name"].lower())

    counts: dict[str, int] = {}
    for t in temples:
        counts[t["status"]] = counts.get(t["status"], 0) + 1
    log("Status counts: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    log(f"With coordinates: {sum(1 for t in temples if t['location'])}")
    log(f"With height: {sum(1 for t in temples if t.get('heightFt'))}")
    for field in ("floorAreaSqFt", "elevationM", "announced", "groundbreaking", "dedicated", "sealingRooms",
                  "endowmentRooms", "baptistries", "rededications", "country", "region", "commonsCategory",
                  "heightFt", "style", "endowmentStyle", "designer", "dedicatedBy", "renovationClosed",
                  "renovationReopened", "daysAnnouncedToDedicated", "daysGroundbreakingToDedicated",
                  "exteriorFinish", "architect", "architecturalStyle", "openHouse", "openHouseAttendance",
                  "ordinanceRooms", "siteAreaAcres", "photo", "location", "kmFromSaltLake"):
        log(f"With {field}: {sum(1 for t in temples if t.get(field))}")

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
