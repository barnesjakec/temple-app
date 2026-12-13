"""Make game silhouettes from each temple's free Commons photo.

Reads data/temples.json (built by build_data.py). For each temple listed in
SAMPLE (or every game-eligible temple with --all), downloads the photo,
cuts the building out with rembg, fills it solid black on white, and writes
silhouettes/<id>.png plus silhouettes/credits.json (photographer, license and
source link for every silhouette, which is an adaptation of that photo).
Also writes silhouettes/review-sheet.png: photo beside silhouette, for review.

Run: python scripts/make_silhouettes.py [--all]
"""
from __future__ import annotations

import io
import json
import sys
import time
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps
from rembg import new_session, remove
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "temples.json"
OUT = ROOT / "silhouettes"

# Sample across levels: famous shapes (easy), distinctive (medium),
# small standard-design lookalikes from around 2000 (hard).
SAMPLE = [
    "salt-lake-temple", "washington-d-c-temple", "laie-hawaii-temple", "nauvoo-illinois-temple",
    "san-diego-california-temple",
    "bern-switzerland-temple", "manti-utah-temple", "oakland-california-temple",
    "idaho-falls-idaho-temple", "boise-idaho-temple",
    "anchorage-alaska-temple", "bismarck-north-dakota-temple", "medford-oregon-temple",
    "columbia-river-washington-temple", "spokane-washington-temple",
]

SIZE = 512
UA = {"User-Agent": "TempleAppDataBuilder/0.1 (private hobby app; silhouette build)"}


def silhouette(photo: Image.Image, session) -> tuple[Image.Image, float]:
    cut = remove(photo, session=session)  # RGBA with background removed
    alpha = np.array(cut.split()[-1]) > 128
    # Keep the largest connected shape (the building), fill holes such as windows.
    labels, n = ndimage.label(alpha)
    if n == 0:
        raise ValueError("nothing found")
    sizes = ndimage.sum(alpha, labels, range(1, n + 1))
    mask = labels == (int(np.argmax(sizes)) + 1)
    mask = ndimage.binary_fill_holes(mask)
    mask = ndimage.binary_opening(mask, iterations=2)
    coverage = float(mask.mean())
    ys, xs = np.where(mask)
    box = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    img = Image.fromarray(np.where(mask, 0, 255).astype("uint8"), "L").crop(box)
    img = ImageOps.contain(img, (SIZE - 40, SIZE - 40))
    canvas = Image.new("L", (SIZE, SIZE), 255)
    canvas.paste(img, ((SIZE - img.width) // 2, SIZE - 20 - img.height))
    return canvas, coverage


def main() -> int:
    data = json.loads(DATA.read_text())
    temples = {t["id"]: t for t in data["temples"]}
    ids = [i for i, t in temples.items() if t["game"]["eligible"]] if "--all" in sys.argv else SAMPLE
    OUT.mkdir(exist_ok=True)
    session = new_session("isnet-general-use")
    credits, rows, problems = [], [], []
    for tid in ids:
        t = temples.get(tid)
        if not t:
            problems.append(f"{tid}: not in data file (name may differ)")
            continue
        p = t.get("photo")
        if not p:
            problems.append(f"{t['name']}: no free Commons photo")
            continue
        try:
            r = requests.get(p["thumbUrl"] or p["url"], headers=UA, timeout=60)
            r.raise_for_status()
            photo = Image.open(io.BytesIO(r.content)).convert("RGB")
            sil, coverage = silhouette(photo, session)
        except Exception as e:  # keep going, report at the end
            problems.append(f"{t['name']}: {e}")
            continue
        sil.save(OUT / f"{tid}.png", optimize=True)
        credits.append({
            "id": tid,
            "name": t["name"],
            "difficulty": t["game"]["difficulty"],
            "sourceFile": p["file"],
            "sourcePage": p["pageUrl"],
            "author": p["author"],
            "license": p["license"],
            "licenseUrl": p["licenseUrl"],
            "note": "Silhouette adapted from the source photo; shared under the same license where it is share-alike.",
            "buildingCoverage": round(coverage, 3),
        })
        rows.append((t["name"], t["game"]["difficulty"], photo, sil))
        time.sleep(1)

    (OUT / "credits.json").write_text(json.dumps(credits, ensure_ascii=False, indent=1) + "\n")
    if rows:
        review_sheet(rows).save(OUT / "review-sheet.png", optimize=True)
    print(f"Made {len(credits)} silhouettes")
    for line in problems:
        print("Skipped:", line)
    (OUT / "build-report.txt").write_text(
        f"Made {len(credits)} silhouettes\n" + "".join(f"Skipped: {l}\n" for l in problems)
    )
    return 0


def review_sheet(rows) -> Image.Image:
    cell, label_h, cols = 300, 34, 3
    pair_w = cell * 2 + 10
    n_rows = (len(rows) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (pair_w + 30) + 30, n_rows * (cell + label_h + 30) + 30), "white")
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 18)
    except OSError:
        font = ImageFont.load_default()
    for k, (name, level, photo, sil) in enumerate(rows):
        x = 30 + (k % cols) * (pair_w + 30)
        y = 30 + (k // cols) * (cell + label_h + 30)
        sheet.paste(ImageOps.fit(photo, (cell, cell)), (x, y))
        sheet.paste(sil.convert("RGB").resize((cell, cell)), (x + cell + 10, y))
        draw.text((x, y + cell + 6), f"{name} ({level})", fill="black", font=font)
    return sheet


if __name__ == "__main__":
    sys.exit(main())
