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
import os
import sys
import time
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps
from rembg import new_session, remove
from scipy import ndimage

import build_data as bd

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
MAX_CANDIDATES = 4
GOOD_ENOUGH = 0.7
RETRY_BELOW = 0.3  # below this score, also try the heavier cutout model and keep the better result
SECOND_MODEL = "birefnet-general-lite"
SKIP_WORDS = ("interior", "inside", "room", "font", "baptist", "sign", "plaque", "statue", "moroni", "map",
              "logo", "painting", "drawing", "rendering", "aerial", "drone", "construction", "groundbreaking",
              "model", "door", "detail", "window", "panorama", "visitor")
REVIEW = OUT / "review"  # --all: thumbnails and paged review sheets, worst score first
PICKS = OUT / "picks.json"  # optional {"temple-id": "File_name.jpg"} to pin a photo by hand


def fetch(url: str) -> bytes:
    for attempt in range(4):
        r = requests.get(url, headers=UA, timeout=60)
        if r.status_code == 429 or r.status_code >= 500:
            wait = r.headers.get("Retry-After", "")
            time.sleep(min(int(wait), 30) if wait.isdigit() else 10 * (attempt + 1))
            continue
        r.raise_for_status()
        time.sleep(3)  # stay well under Wikimedia's download limits
        return r.content
    r.raise_for_status()
    return b""


def category_files(category: str) -> list[str]:
    data = bd.api_get(bd.COMMONS_API, {
        "action": "query", "list": "categorymembers", "cmtitle": "Category:" + category,
        "cmtype": "file", "cmlimit": 60,
    })
    names = []
    for m in data.get("query", {}).get("categorymembers", []):
        name = m["title"][5:]
        low = name.lower()
        if low.endswith((".jpg", ".jpeg", ".png")) and not any(w in low for w in SKIP_WORDS):
            names.append(name)
    return names


def search_files(name: str) -> list[str]:
    data = bd.api_get(bd.COMMONS_API, {
        "action": "query", "list": "search", "srsearch": f'"{name}"', "srnamespace": 6, "srlimit": 30,
    })
    names = []
    for m in data.get("query", {}).get("search", []):
        n = m["title"][5:]
        low = n.lower()
        if low.endswith((".jpg", ".jpeg", ".png")) and not any(w in low for w in SKIP_WORDS):
            names.append(n)
    return names


def candidates(t: dict, picks: dict) -> list[dict]:
    if t["id"] in picks:
        info = bd.commons_info([picks[t["id"]].replace("_", " ")])
        return list(info.values())
    out = [t["photo"]] if t.get("photo") else []
    if True:
        try:
            names = category_files(t["commonsCategory"]) if t.get("commonsCategory") else search_files(t["name"])
            names = [n for n in names if not out or n.replace(" ", "_") != out[0]["file"]]
            info = bd.commons_info(names[:20])
            extra = [p for p in info.values() if (p.get("width") or 0) >= 800 and (p.get("width") or 0) >= (p.get("height") or 0) * 0.8]
            out += extra[: MAX_CANDIDATES - len(out)]
        except Exception as e:
            print(f"{t['name']}: category lookup failed: {e}")
    return out


def score(mask: np.ndarray, raw: np.ndarray) -> float:
    """Higher is better: a solid building fully inside the frame, little clutter."""
    h, w = mask.shape
    ys, xs = np.where(mask)
    bw, bh = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
    solidity = mask.sum() / float(bw * bh)
    side = (mask[:, :3].sum() + mask[:, -3:].sum()) / float(2 * 3 * h)
    top = mask[:3, :].sum() / float(3 * w)
    clutter = max(0.0, raw.sum() - mask.sum()) / float(mask.sum())
    coverage = mask.mean()
    aspect = bw / float(bh)
    s = solidity - 3 * side - 3 * top - 1.5 * clutter
    if not 0.08 <= coverage <= 0.65:
        s -= 0.5
    if not 0.6 <= aspect <= 3.5:
        s -= 0.3
    return round(float(s), 3)


def silhouette(photo: Image.Image, session) -> tuple[Image.Image, float, float]:
    cut = remove(photo, session=session)  # RGBA with background removed
    alpha = np.array(cut.split()[-1]) > 128
    raw = alpha.copy()
    # Keep the largest connected shape (the building), fill holes such as windows.
    labels, n = ndimage.label(alpha)
    if n == 0:
        raise ValueError("nothing found")
    sizes = ndimage.sum(alpha, labels, range(1, n + 1))
    mask = labels == (int(np.argmax(sizes)) + 1)
    mask = ndimage.binary_fill_holes(mask)
    mask = ndimage.binary_opening(mask, iterations=2)
    coverage = float(mask.mean())
    quality = score(mask, raw)
    ys, xs = np.where(mask)
    box = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    img = Image.fromarray(np.where(mask, 0, 255).astype("uint8"), "L").crop(box)
    img = ImageOps.contain(img, (SIZE - 40, SIZE - 40))
    canvas = Image.new("L", (SIZE, SIZE), 255)
    canvas.paste(img, ((SIZE - img.width) // 2, SIZE - 20 - img.height))
    return canvas, coverage, quality


def main() -> int:
    data = json.loads(DATA.read_text())
    temples = {t["id"]: t for t in data["temples"]}
    all_mode = "--all" in sys.argv
    ids = [i for i, t in temples.items() if t["game"]["eligible"]] if all_mode else SAMPLE
    OUT.mkdir(exist_ok=True)
    (REVIEW / "thumbs").mkdir(parents=True, exist_ok=True)
    max_cands = 3 if all_mode else MAX_CANDIDATES
    session = new_session("isnet-general-use")
    second = None  # loaded only if a photo needs it
    picks = json.loads(PICKS.read_text()) if PICKS.exists() else {}
    credits, rows, problems = [], [], []
    done = {}
    if all_mode and (OUT / "credits.json").exists():
        # Resume: keep silhouettes already made (re-running continues where the last run stopped).
        done = {c["id"]: c for c in json.loads((OUT / "credits.json").read_text())
                if (OUT / f"{c['id']}.png").exists()}
    deadline = time.time() + int(os.environ.get("SIL_MINUTES", "25")) * 60
    for tid in ids:
        if tid in done:
            continue
        if time.time() > deadline:
            problems.append(f"{tid}: stopped, out of time for this run")
            continue
        t = temples.get(tid)
        if not t:
            problems.append(f"{tid}: not in data file (name may differ)")
            continue
        best = None
        tried = 0
        cands = candidates(t, picks)[:max_cands]
        print(f"{t['name']}: {len(cands)} candidate photos", flush=True)
        for p in cands:
            try:
                photo = Image.open(io.BytesIO(fetch(p["thumbUrl"] or p["url"]))).convert("RGB")
                photo.thumbnail((900, 900))
                sil, coverage, quality = silhouette(photo, session)
                if quality < RETRY_BELOW:
                    try:
                        second = second or new_session(SECOND_MODEL)
                        alt = silhouette(photo, second)
                        print(f"  {p['file']}: first model {quality}, second model {alt[2]}", flush=True)
                        if alt[2] > quality:
                            sil, coverage, quality = alt
                    except Exception as e:
                        print(f"  second model failed: {e}", flush=True)
                tried += 1
                print(f"  {p['file']}: score {quality}", flush=True)
            except Exception as e:  # keep going, report at the end
                print(f"{t['name']} / {p['file']}: {e}")
                continue
            if best is None or quality > best[3]:
                best = (p, photo, sil, quality, coverage)
            if quality >= GOOD_ENOUGH:
                break
            time.sleep(1)
        if best is None:
            problems.append(f"{t['name']}: no usable free photo")
            continue
        p, photo, sil, quality, coverage = best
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
            "qualityScore": quality,
            "photosTried": tried,
        })
        thumb = photo.copy()
        thumb.thumbnail((400, 400))
        thumb.save(REVIEW / "thumbs" / f"{tid}.jpg", quality=80)
        done[tid] = credits[-1]
        if all_mode:
            write_credits(done)
        else:
            rows.append((f"{t['name']} [{quality}]", t["game"]["difficulty"], photo, sil))
            write_credits({c["id"]: c for c in credits})
            review_sheet(rows).save(OUT / "review-sheet.png", optimize=True)

    if all_mode:
        write_credits(done)
        paged_sheets(done)
    else:
        write_credits({c["id"]: c for c in credits})
        if rows:
            review_sheet(rows).save(OUT / "review-sheet.png", optimize=True)
    left = [i for i in ids if i not in done] if all_mode else []
    print(f"Made {len(credits)} silhouettes this run; {len(done)} in total; {len(left)} still to do")
    for line in problems:
        print("Skipped:", line)
    (OUT / "build-report.txt").write_text(
        f"Made {len(credits)} silhouettes this run; {len(done)} in total; {len(left)} still to do\n"
        + "".join(f"Skipped: {l}\n" for l in problems)
    )
    return 0


def write_credits(by_id: dict) -> None:
    items = sorted(by_id.values(), key=lambda c: c["name"])
    (OUT / "credits.json").write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n")


def paged_sheets(by_id: dict, per_sheet: int = 24) -> None:
    """review/sheet-01.png ...: photo beside silhouette, lowest score first, so problems come first."""
    for old in REVIEW.glob("sheet-*.png"):
        old.unlink()
    items = sorted(by_id.values(), key=lambda c: c["qualityScore"])
    for n in range(0, len(items), per_sheet):
        rows = []
        for c in items[n:n + per_sheet]:
            thumb = REVIEW / "thumbs" / f"{c['id']}.jpg"
            photo = Image.open(thumb).convert("RGB") if thumb.exists() else Image.new("RGB", (300, 300), "gray")
            sil = Image.open(OUT / f"{c['id']}.png")
            rows.append((f"{c['name'].replace(' Temple', '')} [{c['qualityScore']}]", c["difficulty"], photo, sil))
        review_sheet(rows, cols=4).save(REVIEW / f"sheet-{n // per_sheet + 1:02d}.png", optimize=True)


def review_sheet(rows, cols: int = 3) -> Image.Image:
    cell, label_h = 300, 34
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
