"""Gather more photo options for temples whose silhouettes came out badly.

For each temple in WEAK, finds up to 12 free, license-checked Commons photos
(the temple's own Commons category first, then a file search), and writes
silhouettes/scout/<id>.png: a numbered contact sheet of small thumbnails, plus
silhouettes/scout/<id>.json listing the file behind each number. A person then
picks the best outside view and pins it in silhouettes/picks.json.

Run: python scripts/scout_photos.py
"""
from __future__ import annotations

import io
import json
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

import build_data as bd
import make_silhouettes as ms

WEAK = [
    "salt-lake-temple", "laie-hawaii-temple", "idaho-falls-idaho-temple", "boise-idaho-temple",
    "anchorage-alaska-temple", "bismarck-north-dakota-temple", "medford-oregon-temple",
    "spokane-washington-temple",
]
OUT = ms.OUT / "scout"
PER_TEMPLE = 12
THUMB = 330


def license_checked(names: list[str]) -> list[dict]:
    out = []
    for chunk in bd.batched(names, 20):
        time.sleep(2)
        pages, _ = bd.query_all(bd.COMMONS_API, {
            "action": "query", "titles": "|".join("File:" + n for n in chunk),
            "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": THUMB,
        })
        for page in pages:
            if page.get("missing") or not page.get("imageinfo"):
                continue
            ii = page["imageinfo"][0]
            meta = ii.get("extmetadata", {})
            lic = bd.clean(bd.BeautifulSoup(meta.get("LicenseShortName", {}).get("value", ""), "html.parser").get_text())
            if meta.get("NonFree", {}).get("value") or not bd.FREE_LICENSE.search(lic):
                continue
            w, h = ii.get("width") or 0, ii.get("height") or 0
            if w < 800 or w < h * 0.8:  # need a decent size, landscape or square
                continue
            out.append({"file": page["title"][5:].replace(" ", "_"), "thumb": (ii.get("thumburl") or "").split("?")[0],
                        "width": w, "height": h, "license": lic})
    return out


def main() -> int:
    data = json.loads(ms.DATA.read_text())
    temples = {t["id"]: t for t in data["temples"]}
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 28)
    except OSError:
        font = ImageFont.load_default()
    for tid in WEAK:
        t = temples.get(tid)
        if not t:
            print(f"{tid}: not in data file")
            continue
        names: list[str] = []
        for get in (lambda: ms.category_files(t["name"]), lambda: ms.search_files(t["name"])):
            try:
                for n in get():
                    if n not in names:
                        names.append(n)
            except Exception as e:
                print(f"{t['name']}: lookup failed: {e}", flush=True)
        found = license_checked(names[:40])[:PER_TEMPLE]
        print(f"{t['name']}: {len(names)} files seen, {len(found)} usable options", flush=True)
        tiles = []
        for k, p in enumerate(found, 1):
            try:
                img = Image.open(io.BytesIO(ms.fetch(p["thumb"]))).convert("RGB")
            except Exception as e:
                print(f"  {p['file']}: {e}", flush=True)
                continue
            p["number"] = k
            tiles.append((k, ImageOps.fit(img, (THUMB, THUMB))))
        cols = 4
        rows = max(1, (len(tiles) + cols - 1) // cols)
        sheet = Image.new("RGB", (cols * (THUMB + 10) + 10, rows * (THUMB + 10) + 60), "white")
        draw = ImageDraw.Draw(sheet)
        draw.text((10, 12), t["name"], fill="black", font=font)
        for i, (k, img) in enumerate(tiles):
            x, y = 10 + (i % cols) * (THUMB + 10), 60 + (i // cols) * (THUMB + 10)
            sheet.paste(img, (x, y))
            draw.rectangle((x, y, x + 46, y + 40), fill="yellow")
            draw.text((x + 6, y + 4), str(k), fill="black", font=font)
        sheet.save(OUT / f"{tid}.png", optimize=True)
        (OUT / f"{tid}.json").write_text(json.dumps([p for p in found if "number" in p], indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
