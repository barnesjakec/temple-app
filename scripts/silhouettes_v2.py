"""Guess the Temple silhouettes, version 2.

For each temple:
  1. Gather free, license-checked photos from the temple's Wikimedia Commons category
     (and its subcategories), plus the Wikipedia lead photo.
  2. Score each photo with a scene-parsing model (SegFormer, ADE20K classes): how much of the
     building is visible, whether trees, people, cars, signs or flags block it, whether it is cut
     off at the frame edge, whether it is an outside daytime view.
  3. Cut the building out of the best photo (scene-parsing mask refined with GrabCut, so thin
     spires and the statue on top survive), find windows and doors inside it, and draw a black
     silhouette with the windows and doors left open.
  4. Write a detailed version (512 px), a simplified game version (256 px) and an SVG.

Old silhouettes in silhouettes/ are left alone; everything goes to silhouettes-v2/.

Run:
  python scripts/silhouettes_v2.py --ids salt-lake-temple,manti-utah-temple
  python scripts/silhouettes_v2.py --all --shard 1/4
  python scripts/silhouettes_v2.py --sheets          (merge credits and draw review sheets only)
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from scipy import ndimage as ndi

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "temples.json"
OLD = ROOT / "silhouettes"
OUT = ROOT / "silhouettes-v2"
PICKS = OUT / "picks.json"  # optional {"temple-id": "File_name.jpg"} to pin a photo by hand
DETAIL_PICKS = OUT / "detail-picks.json"  # optional {"temple-id": "File_name.jpg"}: detail-page photo, by hand
BLOCK = OUT / "blocklist.json"  # optional {"temple-id": ["File_a.jpg", ...]} photos never to use

GAME_STATUSES = ("operating", "renovation", "dedication_scheduled", "closed")
UA = {"User-Agent": "TempleAppSilhouettes/0.2 (private hobby app; github.com/barnesjakec)"}
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
FREE_LICENSE = re.compile(r"^(cc0|cc[- ]by|public domain|pd\b|pd-|gfdl|attribution)", re.I)
SKIP_WORDS = (
    "interior", "inside", "room", "font", "baptis", "sign", "plaque", "statue", "moroni", "map", "logo",
    "painting", "drawing", "rendering", "render", "aerial", "drone", "construction", "groundbreaking", "model",
    "door", "detail", "window", "panorama", "visitor", "chapel", "meetinghouse", "meeting house", "stake center",
    "ward", "night", "dedication", "open house", "openhouse", "cornerstone", "mission", "seminary", "institute",
    "cemetery", "plan", "diagram", "stained", "glass", "mural", "celestial", "sealing", "altar", "garden",
    "crowd", "people", "family", "wedding", "bride", "missionar", "christmas", "lights", "close", "closeup",
    "spire", "steeple", "angel", "tower top", "cropped", "crop", "insignia", "seal", "stamp", "coin",
    "postcard", "post card", "card", "sketch", "engraving", "litho", "illustration", "stereo", "vintage",
    "historic", "souvenir", "scan", "newspaper", "book", "page", "album",
)
SKIP_CAT_WORDS = SKIP_WORDS + ("history", "people", "events", "photographs by", "videos", "audio")
N_CANDIDATES = 14
SCORE_W = 500  # width for scoring photos (a standard Wikimedia thumbnail size)
FINAL_W = 1280  # width for the final cutout (standard size too; other sizes get rate-limited)

BUILDING = {"building", "house", "skyscraper", "tower", "column", "windowpane", "door", "wall", "dome"}
OCCLUDER = {
    "tree", "palm", "plant", "person", "car", "signboard", "flag", "pole", "streetlight", "fence", "railing",
    "bus", "truck", "van", "bicycle", "flower", "traffic light", "sculpture", "trade name", "poster",
    "bannister", "minibike", "boat", "tent", "animal", "bench", "fountain", "awning", "canopy", "umbrella",
}
GROUND = {"grass", "road", "floor", "earth", "sidewalk", "field", "path", "dirt track", "land", "water", "pool",
          "swimming pool", "sand", "runway", "stairs", "stairway", "step"}
INTERIOR = {"ceiling", "floor", "chair", "seat", "painting", "chandelier", "bed", "sofa", "table", "curtain",
            "rug", "cushion", "lamp", "sconce", "shelf"}

SESSION = None
DETAIL_PICK: dict = {}
try:
    OLD_GOOD = json.loads((OLD / "review" / "by-eye.json").read_text())["ratings"]
except Exception:
    OLD_GOOD = {}


def http():
    global SESSION
    if SESSION is None:
        import requests
        SESSION = requests.Session()
        SESSION.headers.update(UA)
    return SESSION


def api_get(url: str, params: dict, tries: int = 8) -> dict:
    params = {"format": "json", "formatversion": "2", "maxlag": "5", **params}
    for attempt in range(tries):
        r = http().get(url, params=params, timeout=60)
        if r.status_code == 429 or r.status_code >= 500 or "maxlag" in r.text[:200]:
            wait = r.headers.get("Retry-After", "")
            time.sleep(min(int(wait), 30) if wait.isdigit() else 5 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.json()
    r.raise_for_status()
    return {}


def fetch(url: str) -> bytes:
    for attempt in range(3):
        r = http().get(url, timeout=60)
        if r.status_code == 429 or r.status_code >= 500:
            wait = r.headers.get("Retry-After", "")
            time.sleep(min(int(wait), 30) if wait.isdigit() else 15 * (attempt + 1))
            continue
        r.raise_for_status()
        time.sleep(1.0)  # stay well under Wikimedia's download limits
        return r.content
    r.raise_for_status()
    return b""


def clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = re.sub(r"\[[^\]]*\]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def batched(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


# ---------------------------------------------------------------- photo sources

def commons_categories(temples: list[dict]) -> dict[str, str]:
    """Temple id -> Commons category, from Wikidata P373 (falls back to a category search later)."""
    by_q = {t["wikidataId"]: t["id"] for t in temples if t.get("wikidataId")}
    out = {}
    for chunk in batched(sorted(by_q), 50):
        data = api_get(WIKIDATA_API, {"action": "wbgetentities", "ids": "|".join(chunk), "props": "claims"})
        ents = data.get("entities", {})
        ents = ents.values() if isinstance(ents, dict) else ents
        for e in ents:
            for c in e.get("claims", {}).get("P373", []):
                v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
                if v:
                    out[by_q[e["id"]]] = v
                    break
        time.sleep(0.5)
    return out


def find_category(name: str) -> str | None:
    tries = [name, name.replace(" Temple", " LDS Temple"), name.replace("St. ", "St ")]
    data = api_get(COMMONS_API, {"action": "query", "prop": "categoryinfo",
                                 "titles": "|".join("Category:" + t for t in tries)})
    for page in data.get("query", {}).get("pages", []):
        if not page.get("missing") and (page.get("categoryinfo") or {}).get("files", 0) > 0:
            return page["title"][9:]
    data = api_get(COMMONS_API, {"action": "query", "list": "search", "srsearch": name,
                                 "srnamespace": 14, "srlimit": 5})
    first = name.split()[0].lower()
    for m in data.get("query", {}).get("search", []):
        title = m["title"][9:]
        low = title.lower()
        if first in low and "temple" in low and not skip_name(title):
            return title
    return None


STEMS = ("baptis", "missionar", "render", "construct", "interior", "dedicat", "illustrat", "engrav", "litho",
         "postcard", "drawing", "painting", "sketch", "window", "door", "statue", "moroni", "chapel", "panoram")


def skip_name(name: str) -> bool:
    """Whole words only, so 'Los Angeles', 'Cardston' and 'Design' are not thrown out."""
    tokens = re.findall(r"[a-z]+", name.lower().rsplit(".", 1)[0])
    joined = " " + " ".join(tokens) + " "
    for w in SKIP_WORDS:
        if " " in w:
            if f" {w} " in joined:
                return True
        elif w in tokens:
            return True
    return any(t.startswith(STEMS) for t in tokens)


def category_members(cat: str, kind: str, limit: int = 200) -> list[str]:
    data = api_get(COMMONS_API, {"action": "query", "list": "categorymembers", "cmtitle": "Category:" + cat,
                                 "cmtype": kind, "cmlimit": limit})
    return [m["title"].split(":", 1)[1] for m in data.get("query", {}).get("categorymembers", [])]


def search_files(name: str) -> list[str]:
    data = api_get(COMMONS_API, {"action": "query", "list": "search", "srsearch": name,
                                 "srnamespace": 6, "srlimit": 40})
    return [m["title"][5:] for m in data.get("query", {}).get("search", [])]


def gather_names(t: dict, cat: str | None) -> list[str]:
    names: list[str] = []
    if cat:
        try:
            names += category_members(cat, "file")
            for sub in category_members(cat, "subcat", 30):
                if skip_name(sub) or any(w in sub.lower() for w in ("history", "people", "events", "photographs by", "videos", "audio", "visitor", "meetinghouse", "chapel", "construction", "interior", "open house", "dedication")):
                    continue
                names += category_members(sub, "file", 100)
                time.sleep(0.3)
        except Exception as e:
            print(f"  category lookup failed: {e}", flush=True)
    if len(names) < 8:
        for q in (t["name"], t["name"].replace(" Temple", "") + " temple"):
            try:
                names += search_files(q)
            except Exception as e:
                print(f"  search failed: {e}", flush=True)
    seen, out = set(), []
    for n in names:
        if n in seen or not n.lower().endswith((".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp")):
            continue
        seen.add(n)
        if not skip_name(n):
            out.append(n)
    # Files whose name says "temple" first: categories also hold the grounds and nearby buildings.
    out.sort(key=lambda n: (0 if "temple" in n.lower() else 1))
    return out


def photo_date(taken: str, uploaded: str | None) -> str | None:
    """Date the photo was taken (YYYY-MM-DD or YYYY), else the upload date."""
    m = re.search(r"(19|20)\d\d(-\d\d(-\d\d)?)?", taken or "")
    if m:
        return m.group(0)
    return (uploaded or "")[:10] or None


def year_of(p: dict) -> int | None:
    d = p.get("date") or ""
    return int(d[:4]) if d[:4].isdigit() else None


def license_info(names: list[str], width: int) -> dict[str, dict]:
    out = {}
    for chunk in batched(names, 25):
        data = api_get(COMMONS_API, {
            "action": "query", "titles": "|".join("File:" + n for n in chunk), "prop": "imageinfo",
            "iiprop": "url|extmetadata|size|mime|timestamp", "iiurlwidth": width,
        })
        for page in data.get("query", {}).get("pages", []):
            if page.get("missing") or not page.get("imageinfo"):
                continue
            ii = page["imageinfo"][0]
            meta = ii.get("extmetadata", {})
            lic = clean(meta.get("LicenseShortName", {}).get("value", ""))
            if meta.get("NonFree", {}).get("value") or not FREE_LICENSE.search(lic):
                continue
            name = page["title"][5:]
            out[name.replace(" ", "_")] = {
                "file": name.replace(" ", "_"),
                "pageUrl": ii.get("descriptionurl"),
                "url": ii.get("url", "").split("?")[0],
                "thumbUrl": (ii.get("thumburl") or "").split("?")[0] or ii.get("url"),
                "width": ii.get("width") or 0,
                "height": ii.get("height") or 0,
                "author": clean(meta.get("Artist", {}).get("value", "")) or None,
                "license": lic,
                "licenseUrl": meta.get("LicenseUrl", {}).get("value"),
                "date": photo_date(clean(meta.get("DateTimeOriginal", {}).get("value", "")), ii.get("timestamp")),
                "mime": ii.get("mime"),
            }
        time.sleep(1)
    return out


def candidates(t: dict, cat: str | None, picks: dict, blocked: set) -> list[dict]:
    if t["id"] in picks:
        info = license_info([picks[t["id"]].replace("_", " ")], SCORE_W)
        return list(info.values())
    names = gather_names(t, cat)
    lead = (t.get("photo") or {}).get("file")
    if lead:
        names = [lead.replace("_", " ")] + [n for n in names if n.replace(" ", "_") != lead]
    names = [n for n in names if n.replace(" ", "_") not in blocked][:120]
    info = license_info(names, SCORE_W)
    usable = [p for p in info.values()
              if p["width"] >= 600 and p["height"] >= 450 and p["width"] >= p["height"] * 0.55]
    # Newest photos first, so renovated and newly finished temples show their current look.
    usable.sort(key=lambda p: (-(year_of(p) or 0), -min(p["width"], 4000)))
    keep = usable[:N_CANDIDATES]
    # Always also score Wikipedia's lead photo, to compare against.
    for p in usable[N_CANDIDATES:]:
        if p["file"] == lead:
            keep.append(p)
    return keep


# ---------------------------------------------------------------- scene parsing

class Parser:
    def __init__(self, name: str = "nvidia/segformer-b5-finetuned-ade-640-640"):
        import torch
        from transformers import SegformerForSemanticSegmentation
        torch.set_num_threads(os.cpu_count() or 2)
        self.torch = torch
        self.model = SegformerForSemanticSegmentation.from_pretrained(name).eval()
        labels = {int(k): v.split(",")[0].strip().lower() for k, v in self.model.config.id2label.items()}
        self.labels = labels
        self.groups = {
            "building": [i for i, n in labels.items() if n in BUILDING],
            "occluder": [i for i, n in labels.items() if n in OCCLUDER],
            "interior": [i for i, n in labels.items() if n in INTERIOR],
            "sky": [i for i, n in labels.items() if n == "sky"],
            "opening": [i for i, n in labels.items() if n in ("windowpane", "door")],
            "ground": [i for i, n in labels.items() if n in GROUND],
        }

    def probs(self, img: Image.Image, long_side: int) -> dict[str, np.ndarray]:
        torch = self.torch
        im = img.copy()
        im.thumbnail((long_side, long_side))
        w, h = im.size
        pw, ph = (w + 31) // 32 * 32, (h + 31) // 32 * 32
        arr = np.asarray(im, dtype=np.float32) / 255.0
        arr = (arr - np.array([0.485, 0.456, 0.406])) / np.array([0.229, 0.224, 0.225])
        pad = np.zeros((ph, pw, 3), np.float32)
        pad[:h, :w] = arr
        x = torch.from_numpy(pad.transpose(2, 0, 1)).unsqueeze(0).float()
        with torch.no_grad():
            logits = self.model(pixel_values=x).logits
            logits = torch.nn.functional.interpolate(logits, size=(ph, pw), mode="bilinear", align_corners=False)
            p = torch.softmax(logits, dim=1)[0, :, :h, :w].numpy()
        out = {g: p[ids].sum(0) for g, ids in self.groups.items()}
        out["argmax"] = p.argmax(0)
        out["size"] = (w, h)
        return out


def colorfulness(img: Image.Image) -> float:
    """Hasler and Suesstrunk: about 0-10 for black-and-white or sepia scans and drawings, 20+ for color photos."""
    a = np.asarray(img, dtype=np.float32)
    rg = a[:, :, 0] - a[:, :, 1]
    yb = 0.5 * (a[:, :, 0] + a[:, :, 1]) - a[:, :, 2]
    return float(np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean()))


def score_photo(pr: dict, img: Image.Image) -> tuple[float, dict]:
    img = img.resize(pr["size"])  # the parser shrinks the photo; score at the same size
    b = pr["building"] > 0.5
    occ = pr["occluder"] > 0.5
    h, w = b.shape
    info: dict = {}
    if b.sum() < 0.03 * h * w:
        return -9.0, {"why": "building too small"}
    lab, n = ndi.label(b)
    sizes = ndi.sum(b, lab, range(1, n + 1))
    main = lab == (int(np.argmax(sizes)) + 1)
    ys, xs = np.where(main)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    frac = main.sum() / float(h * w)
    # Blocking: inside the building's own column span (top of building to bottom of image),
    # how much is tree / person / car / sign rather than building.
    top = np.full(w, h, int)
    cols = np.where(main.any(0))[0]
    top[cols] = main[:, cols].argmax(0)
    rows = np.arange(h)[:, None]
    span = (rows >= top[None, :]) & (rows <= y1)
    blocked = (occ & span).sum() / float(max(1, (main & span).sum() + (occ & span).sum()))
    # Cut off: building touching the left, right or top frame edge.
    edge = (main[:, :2].sum() + main[:, -2:].sum()) / float(4 * (y1 - y0 + 1)) + main[:2, :].sum() / float(2 * (x1 - x0 + 1))
    sky = (pr["sky"] > 0.5).mean()
    interior = (pr["interior"] > 0.5).mean()
    gray = np.asarray(img.convert("L"), dtype=np.float32)
    bright = float(gray.mean())
    # A sky band above the building's top shows the whole height is in frame.
    above = (pr["sky"][: max(1, y0), x0:x1 + 1] > 0.5).mean() if y0 > 2 else 0.0
    height = (y1 - y0 + 1) / float(h)
    color = colorfulness(img)
    sky_px = gray[pr["sky"] > 0.5]
    sky_bright = float(sky_px.mean()) if sky_px.size > 50 else bright
    s = min(frac / 0.22, 1.0) * 1.0
    s -= 4.0 * max(0.0, 0.4 - height)  # temple small in the frame (far away, or behind a pool or lawn)
    s -= 1.5 if color < 15 else 0.0  # black-and-white, sepia, postcard or drawing
    s -= 1.5 if sky_bright < 80 else 0.0  # night or dusk
    cx = (x0 + x1) / 2.0 / w
    s -= 1.0 * max(0.0, abs(cx - 0.5) - 0.2)
    s -= 3.0 * blocked
    # Landscaping across the bottom of the temple (shrubs, flower beds, hedges): extra penalty,
    # since Jake wants the plain building with no landscaping in the shape.
    bh_ = y1 - y0 + 1
    low = (rows >= y1 - 0.25 * bh_) & (rows <= min(h - 1, y1 + 0.05 * h)) & (np.arange(w)[None, :] >= x0) & (np.arange(w)[None, :] <= x1)
    landscaping = (occ & low).sum() / float(max(1, low.sum()))
    s -= 2.5 * landscaping
    s -= 3.0 * min(edge, 0.5)
    if main[:3, :].sum() > 0.02 * (x1 - x0 + 1):
        s -= 1.5  # top of the temple (tower, spire) is cut off by the frame
    s -= 1.2 if sky < 0.03 else 0.0
    s -= 2.0 * min(interior / 0.1, 1.0)
    s -= 1.0 if bright < 70 else 0.0
    s += 0.3 * min(above / 0.5, 1.0)
    if frac > 0.75:
        s -= 0.6  # building fills the frame: likely a close-up
    info = {"building": round(float(frac), 3), "blocked": round(float(blocked), 3), "edge": round(float(edge), 3),
            "sky": round(float(sky), 3), "interior": round(float(interior), 3), "bright": round(bright),
            "height": round(float(height), 3), "color": round(color, 1), "skyBright": round(sky_bright),
            "landscaping": round(float(landscaping), 3)}
    return round(float(s), 3), info


# ---------------------------------------------------------------- cutout and details

REMBG = None


def building_mask(img: Image.Image, pr: dict) -> np.ndarray:
    """Cut-out model for the outline (keeps thin spires and the statue on top), minus whatever the
    scene parser calls trees, plants, people, cars, signs, lawn or pavement. Falls back to the
    parser + GrabCut shape when the cut-out misses the building."""
    global REMBG
    w, h = img.size
    pb = cv2.resize(pr["building"].astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
    po = cv2.resize(pr["occluder"].astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
    pg = cv2.resize(pr["ground"].astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR) if "ground" in pr else np.zeros_like(pb)
    try:
        from rembg import new_session, remove
        REMBG = REMBG or new_session("birefnet-general-lite")
        alpha = np.asarray(remove(img, session=REMBG, only_mask=True), dtype=np.float32) / 255.0
        if alpha.shape != (h, w):
            alpha = cv2.resize(alpha, (w, h))
    except Exception as e:
        print(f"  cut-out model failed: {e}", flush=True)
        return grabcut_mask(img, pr)
    bld = pb > 0.5
    m = alpha > 0.5
    m &= ~(((po > 0.5) | (pg > 0.5)) & ~bld)
    m = ndi.binary_opening(m, iterations=1)
    lab, n = ndi.label(m)
    if n == 0 or bld.sum() == 0:
        return grabcut_mask(img, pr)
    keep = []
    for i, sl in enumerate(ndi.find_objects(lab), 1):
        c = lab[sl] == i
        if (c & bld[sl]).sum() >= 0.3 * c.sum() and c.sum() >= 0.01 * m.sum():
            keep.append(i)
    m = np.isin(lab, keep)
    if m.sum() < 0.5 * bld.sum():  # cut-out lost the building: use the other method
        return grabcut_mask(img, pr)
    m = ndi.binary_fill_holes(m)
    return square_base(m, po > 0.4)


def grabcut_mask(img: Image.Image, pr: dict) -> np.ndarray:
    """Scene-parsing building probability, refined to the photo's real edges with GrabCut."""
    w, h = img.size
    pb = cv2.resize(pr["building"].astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
    po = cv2.resize(pr["occluder"].astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
    base = pb > 0.5
    lab, n = ndi.label(base)
    if n == 0:
        raise ValueError("no building found")
    sizes = ndi.sum(base, lab, range(1, n + 1))
    keep = [i + 1 for i, s in enumerate(sizes) if s >= 0.2 * sizes.max()]
    base = np.isin(lab, keep)
    r = max(4, int(0.018 * max(w, h)))
    band_out = ndi.binary_dilation(base, iterations=r)
    # Spires and the statue on top are thin and the parser often trims their tips: let GrabCut look
    # further up above the building's roofline.
    up = max(r, int(0.06 * h))
    tops = np.where(base.any(0), base.argmax(0), h)
    rows = np.arange(h)[:, None]
    above = (rows >= (tops - up)[None, :]) & (rows < tops[None, :])
    above = ndi.binary_dilation(above, structure=np.ones((1, 2 * r + 1), bool))
    band_out |= above
    band_in = ndi.binary_erosion(base, iterations=r)
    gc = np.full((h, w), cv2.GC_BGD, np.uint8)
    gc[band_out] = cv2.GC_PR_BGD
    gc[base] = cv2.GC_PR_FGD
    gc[band_in & (pb > 0.8)] = cv2.GC_FGD
    gc[(po > 0.7) & ~band_in] = cv2.GC_BGD  # trees and people stay out
    rgb = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(rgb, gc, None, bgd, fgd, 5, cv2.GC_INIT_WITH_MASK)
        m = (gc == cv2.GC_FGD) | (gc == cv2.GC_PR_FGD)
    except cv2.error:
        m = base
    # GrabCut can leak into a white sky or pavement; never let it grow far past the parser's shape.
    m &= band_out
    lab, n = ndi.label(m)
    if n == 0:
        return base
    sizes = ndi.sum(m, lab, range(1, n + 1))
    keep = [i + 1 for i, s in enumerate(sizes) if s >= 0.15 * sizes.max()]
    m = np.isin(lab, keep)
    m = ndi.binary_fill_holes(m)
    return square_base(m, po > 0.4)


def square_base(m: np.ndarray, veg: np.ndarray | None = None) -> np.ndarray:
    """Give the shape a clean, level base with no landscaping: where shrubs, trees, flowers or people
    hide the bottom of the wall, extend the wall straight down to the ground line; cut off anything
    hanging below that line; fill short gaps just above it."""
    m = m.copy()
    h, w = m.shape
    ys, xs = np.where(m)
    bh = ys.max() - ys.min() + 1
    cols = np.unique(xs)
    bottoms = h - 1 - np.argmax(m[::-1, cols], axis=0)
    look = max(3, int(0.02 * bh))
    hidden = np.zeros(len(cols), bool)
    veg_bottom = bottoms.copy()
    if veg is not None:
        for i, (x, b) in enumerate(zip(cols, bottoms)):
            below = veg[b + 1:min(h, b + 1 + look), x]
            if below.any():
                hidden[i] = True
                run = veg[b + 1:, x]
                stop = np.argmin(run) if not run.all() else len(run)  # end of the plant patch
                veg_bottom[i] = b + stop
    clear = bottoms[~hidden]
    if len(clear) >= max(5, 0.2 * len(cols)):
        base = int(np.percentile(clear, 70))
    else:
        base = int(np.percentile(veg_bottom, 50))
    base = min(base, ys.max())
    m[base + 1:, :] = False
    gap = max(3, int(0.12 * bh))
    reach = int(0.35 * bh)
    for i, x in enumerate(cols):
        col = m[: base + 1, x]
        if not col.any():
            continue
        lo = np.where(col)[0].max()
        if 0 < base - lo <= (reach if hidden[i] else gap):
            m[lo:base + 1, x] = True
    lab, n = ndi.label(m)
    if n > 1:
        sizes = ndi.sum(m, lab, range(1, n + 1))
        m = np.isin(lab, [i + 1 for i, s in enumerate(sizes) if s >= 0.05 * sizes.max()])
    return m


def openings(img: Image.Image, m: np.ndarray, pw: np.ndarray | None = None) -> np.ndarray:
    """Windows and doors: where the scene parser sees window or door, plus compact patches
    clearly darker than the wall around them."""
    g = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2LAB)[:, :, 0].astype(np.float32)
    h, w = m.shape
    ys, xs = np.where(m)
    bh = ys.max() - ys.min() + 1
    k = max(15, (bh // 8) | 1)
    wm = m.astype(np.float32)
    loc = cv2.blur(np.where(m, g, 0), (k, k)) / np.maximum(cv2.blur(wm, (k, k)), 1e-3)
    walls = np.percentile(g[m], 70)
    dark = m & (g < loc - 14) & (g < walls - 15)
    if pw is not None:
        dark |= m & (pw > 0.5)
    dark = ndi.binary_opening(dark, iterations=1)
    dark = ndi.binary_closing(dark, iterations=1)
    inner = ndi.binary_erosion(m, iterations=max(2, bh // 60))
    inner[int(ys.max() - 0.1 * bh):, :] = False  # base band: gaps there are shrubs and steps, not windows
    lab, n = ndi.label(dark)
    out = np.zeros_like(m)
    area = float(m.sum())
    for i, sl in enumerate(ndi.find_objects(lab), 1):
        c = lab[sl] == i
        a = c.sum()
        if a < area * 0.0003 or a > area * 0.04:
            continue
        if not inner[sl][c].all():
            continue  # touches the outline: shadow or background, not an opening
        ch, cw = c.shape
        if ch > 0.4 * bh:
            continue  # tall dark stripes are shadows between towers
        aspect = ch / float(cw)
        if aspect > 7 or aspect < 1 / 5:
            continue
        if a / float(ch * cw) < 0.5:
            continue  # ragged: texture or tree shadow
        out[sl] |= c
    return out


def outline_lines(img: Image.Image, m: np.ndarray) -> np.ndarray:
    """A few long straight structural lines inside the shape (roof edges, tower edges), for the 'lines' style."""
    g = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2GRAY)
    g = cv2.bilateralFilter(g, 9, 40, 7)
    e = cv2.Canny(g, 50, 150)
    ys, _ = np.where(m)
    bh = ys.max() - ys.min() + 1
    inner = ndi.binary_erosion(m, iterations=max(3, bh // 40))
    e[~inner] = 0
    segs = cv2.HoughLinesP(e, 1, np.pi / 180, threshold=max(20, bh // 12), minLineLength=max(12, int(0.12 * bh)),
                           maxLineGap=max(2, bh // 150))
    out = np.zeros(m.shape, np.uint8)
    if segs is None:
        return out > 0
    segs = sorted(segs.reshape(-1, 4), key=lambda s: -np.hypot(s[2] - s[0], s[3] - s[1]))
    kept = 0
    for x1, y1, x2, y2 in segs:
        ang = abs(np.degrees(np.arctan2(y2 - y1, x2 - x1))) % 180
        if not (ang < 8 or ang > 172 or 82 < ang < 98):
            continue  # only level and upright lines: walls, roofs, towers
        cv2.line(out, (int(x1), int(y1)), (int(x2), int(y2)), 1, 1)
        kept += 1
        if kept >= 24:
            break
    return (out > 0) & inner


# ---------------------------------------------------------------- drawing

def crop_box(m: np.ndarray) -> tuple[int, int, int, int]:
    ys, xs = np.where(m)
    return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1


def contours_for(sil: np.ndarray, scale: float, simplify: float, min_hole: float):
    """Outer shape and holes as polygons in output pixels, simplified."""
    # Work at twice the output size: shrink, blur a little and re-threshold, which smooths ragged
    # cutout edges without losing spires.
    h, w = sil.shape
    tw, th = max(2, int(round(w * scale * 2))), max(2, int(round(h * scale * 2)))
    f = cv2.resize(sil.astype(np.float32), (tw, th), interpolation=cv2.INTER_AREA)
    f = cv2.GaussianBlur(f, (0, 0), 0.9)
    u8 = ((f > 0.5) * 255).astype(np.uint8)
    scale = 0.5
    cs, hier = cv2.findContours(u8, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    polys = []
    if hier is None:
        return polys
    for c, hh in zip(cs, hier[0]):
        is_hole = hh[3] >= 0
        a = cv2.contourArea(c) * scale * scale
        if is_hole and a < min_hole:
            continue
        if not is_hole and a < 4 * min_hole:
            continue
        pts = c.astype(np.float32) * scale
        pts = cv2.approxPolyDP(pts, simplify, True)
        if len(pts) >= 3:
            polys.append((is_hole, pts))
    return polys


def draw(polys, size: int, offset: tuple[float, float], lines=None, line_w: int = 1) -> Image.Image:
    ss = 4  # draw 4x and shrink, for smooth edges
    canvas = np.full((size * ss, size * ss), 255, np.uint8)
    ox, oy = offset
    outer = [((p + [ox, oy]) * ss).astype(np.int32) for hole, p in polys if not hole]
    holes = [((p + [ox, oy]) * ss).astype(np.int32) for hole, p in polys if hole]
    cv2.fillPoly(canvas, outer, 0, lineType=cv2.LINE_8)
    cv2.fillPoly(canvas, holes, 255, lineType=cv2.LINE_8)
    if lines is not None:
        ys, xs = np.where(lines)
        for x, y in zip(xs, ys):
            cv2.circle(canvas, (int((x + ox) * ss), int((y + oy) * ss)), line_w * ss // 2, 255, -1)
    img = Image.fromarray(canvas).resize((size, size), Image.LANCZOS)
    return img


def render(m: np.ndarray, holes: np.ndarray, size: int, simplify: float, min_hole: float,
           lines: np.ndarray | None = None, pad: int = 0) -> tuple[Image.Image, list]:
    pad = pad or size // 20
    x0, y0, x1, y1 = crop_box(m)
    sil = (m & ~holes)[y0:y1, x0:x1]
    scale = (size - 2 * pad) / float(max(x1 - x0, y1 - y0))
    polys = contours_for(sil, scale, simplify, min_hole)
    ow, oh = (x1 - x0) * scale, (y1 - y0) * scale
    offset = ((size - ow) / 2, size - pad - oh)  # stand on the bottom edge, centered
    ln = None
    if lines is not None:
        small = cv2.resize(lines[y0:y1, x0:x1].astype(np.uint8), (max(1, int(ow)), max(1, int(oh))),
                           interpolation=cv2.INTER_AREA) > 0
        ln = small
    return draw(polys, size, offset, ln), [(hole, p + offset) for hole, p in polys]


def svg(polys, size: int) -> str:
    d = " ".join("M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in p.reshape(-1, 2)) + " Z" for _, p in polys)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}">'
            f'<path fill="#000" fill-rule="evenodd" d="{d}"/></svg>\n')


def contact_sheet(t: dict, scored: list, out: Path) -> None:
    """Numbered thumbnails of every photo considered, best score first, for hand-picking."""
    tiles = [x for x in scored if x[3] is not None][:12]
    if not tiles:
        return
    cell, cols = 220, 4
    rows_ = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (cell + 6) + 6, rows_ * (cell + 6) + 40), "white")
    d = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 20)
        small = ImageFont.truetype("DejaVuSans.ttf", 14)
    except OSError:
        font = small = ImageFont.load_default()
    d.text((6, 8), t["name"], fill="black", font=font)
    for k, (sc, p, info, img) in enumerate(tiles):
        x, y = 6 + (k % cols) * (cell + 6), 40 + (k // cols) * (cell + 6)
        sheet.paste(ImageOps.pad(img, (cell, cell), color="white"), (x, y))
        d.rectangle((x, y, x + 60, y + 22), fill="yellow")
        d.text((x + 4, y + 2), f"{k + 1} {sc:.1f}", fill="black", font=small)
    (out / "contact").mkdir(parents=True, exist_ok=True)
    sheet.save(out / "contact" / f"{t['id']}.jpg", quality=72)
    (out / "contact" / f"{t['id']}.json").write_text(json.dumps(
        {str(k + 1): x[1]["file"] for k, x in enumerate(tiles)}, indent=1) + "\n")


def make_outputs(tid: str, photo: Image.Image, pr: dict, out: Path) -> dict:
    m = building_mask(photo, pr)
    pw = None
    if "opening" in pr:
        pw = cv2.resize(pr["opening"].astype(np.float32), photo.size, interpolation=cv2.INTER_LINEAR)
    holes = openings(photo, m, pw)
    (out / "masks").mkdir(parents=True, exist_ok=True)
    Image.fromarray((m * 255).astype(np.uint8)).save(out / "masks" / f"{tid}.png", optimize=True)
    Image.fromarray((holes * 255).astype(np.uint8)).save(out / "masks" / f"{tid}-openings.png", optimize=True)
    return render_all(tid, m, holes, out)


def render_all(tid: str, m, holes, out: Path) -> dict:
    for d in ("detailed", "game", "svg", "outline"):
        (out / d).mkdir(parents=True, exist_ok=True)
    det, _ = render(m, holes, 512, simplify=0.6, min_hole=3)
    det.save(out / "detailed" / f"{tid}.png", optimize=True)
    # Game size: smoother outline, small openings dropped so the main ones read clearly.
    game, polys = render(m, holes, 256, simplify=0.9, min_hole=10)
    game.save(out / "game" / f"{tid}.png", optimize=True)
    (out / "svg" / f"{tid}.svg").write_text(svg(polys, 256))
    ol, _ = render(m, np.zeros_like(m), 512, simplify=0.6, min_hole=3)  # the 'outline only' look
    ol.save(out / "outline" / f"{tid}.png", optimize=True)
    return {"openings": int(ndi.label(holes)[1])}


# ---------------------------------------------------------------- scouting for hand-picks

def scout(t: dict, cat: str | None, out: Path, per: int = 24) -> int:
    """Numbered contact sheet of up to 24 free photos (12 newest, then the rest by category order),
    with the year on each, for choosing photos by eye."""
    names = gather_names(t, cat)
    lead = (t.get("photo") or {}).get("file")
    if lead:
        names = [lead.replace("_", " ")] + [n for n in names if n.replace(" ", "_") != lead]
    info = license_info(names[:150], 330)
    usable = [p for p in info.values() if p["width"] >= 600 and p["height"] >= 400]
    order = {n.replace(" ", "_"): i for i, n in enumerate(names)}
    newest = sorted(usable, key=lambda p: (-(year_of(p) or 0), -p["width"]))[: per // 2]
    rest = sorted([p for p in usable if p not in newest], key=lambda p: order.get(p["file"], 999))
    chosen = newest + rest[: per - len(newest)]
    if lead and all(p["file"] != lead for p in chosen):
        chosen += [p for p in usable if p["file"] == lead]
    tiles = []
    for p in chosen:
        try:
            img = Image.open(io.BytesIO(fetch(p["thumbUrl"]))).convert("RGB")
            tiles.append((p, img))
        except Exception as e:
            print(f"  {p['file']}: {e}", flush=True)
    print(f"{t['name']}: category {cat!r}, {len(usable)} usable, {len(tiles)} on sheet", flush=True)
    if not tiles:
        return 0
    cell, cols = 170, 6
    n_rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (cell + 4) + 4, n_rows * (cell + 4) + 34), "white")
    d = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 18)
        small = ImageFont.truetype("DejaVuSans-Bold.ttf", 13)
    except OSError:
        font = small = ImageFont.load_default()
    d.text((4, 6), t["name"], fill="black", font=font)
    meta = {}
    for k, (p, img) in enumerate(tiles, 1):
        x, y = 4 + (k - 1) % cols * (cell + 4), 34 + (k - 1) // cols * (cell + 4)
        sheet.paste(ImageOps.pad(img, (cell, cell), color=(235, 235, 235)), (x, y))
        label = f"{k} {year_of(p) or '?'}" + (" W" if p["file"] == lead else "")
        d.rectangle((x, y, x + 9 + 8 * len(label), y + 17), fill="yellow")
        d.text((x + 3, y + 1), label, fill="black", font=small)
        meta[str(k)] = {"file": p["file"], "year": year_of(p), "width": p["width"], "height": p["height"]}
    (out / "contact").mkdir(parents=True, exist_ok=True)
    sheet.save(out / "contact" / f"{t['id']}.jpg", quality=68)
    (out / "contact" / f"{t['id']}.json").write_text(json.dumps(meta, indent=1) + "\n")
    return len(tiles)


# ---------------------------------------------------------------- main

def process(t: dict, cat: str | None, parser: Parser, picks: dict, blocked: set, out: Path) -> dict | None:
    if picks and t["id"] not in picks:
        # No usable photo for a silhouette, but a hand-picked detail-page photo.
        if DETAIL_PICK.get(t["id"]):
            rec = license_info([DETAIL_PICK[t["id"]].replace("_", " ")], SCORE_W)
            if rec:
                d = list(rec.values())[0]
                print(f"{t['name']}: detail photo only ({d['file']})", flush=True)
                return {"id": t["id"], "name": t["name"], "detailOnly": True, "detailPhoto": app_photo(d)}
        return None
    cands = candidates(t, cat, picks, blocked)
    print(f"{t['name']}: category {cat!r}, {len(cands)} candidate photos", flush=True)
    scored = []
    for p in cands:
        try:
            img = Image.open(io.BytesIO(fetch(p["thumbUrl"]))).convert("RGB")
            pr = parser.probs(img, SCORE_W)
            s, info = score_photo(pr, img)
            if p["file"] == (t.get("photo") or {}).get("file"):
                info["lead"] = True
                if OLD_GOOD.get(t["id"]) == "good":
                    s += 0.4  # this photo already made a good silhouette in the first run (checked by eye)
                    info["oldGood"] = True
            year = year_of(p)
            if year and year < 1990:
                s -= 0.8  # old photo: scans are rough and many temples were renovated since
            elif year:
                s += 0.5 * max(0.0, min(1.0, (year - 2008) / 16.0))  # up to +0.5 for this year's photos
            info["year"] = year
            s = round(s, 3)
            small = img.copy()
            small.thumbnail((240, 240))
            scored.append((s, p, info, small))
            print(f"  {s:6.2f} {p['file'][:70]} {info}", flush=True)
        except Exception as e:
            print(f"  {p['file']}: {e}", flush=True)
    if not scored:
        return None
    scored.sort(key=lambda x: -x[0])
    contact_sheet(t, scored, out)
    (out / "candidates").mkdir(parents=True, exist_ok=True)
    (out / "candidates" / f"{t['id']}.json").write_text(json.dumps(
        [{"score": s, "file": p["file"], **i} for s, p, i, _ in scored], indent=1) + "\n")
    s, p, info, _ = scored[0]
    # Detail-page photo: the newest photo that is nearly as clean as the best one.
    good_enough = [x for x in scored if x[0] >= max(0.0, s - 0.6)]
    detail = max(good_enough, key=lambda x: (year_of(x[1]) or 0, x[0]))[1] if good_enough else p
    if DETAIL_PICK.get(t["id"]):
        rec = license_info([DETAIL_PICK[t["id"]].replace("_", " ")], SCORE_W)
        if rec:
            detail = list(rec.values())[0]
    lead_rec = next((x[1] for x in scored if x[1]["file"] == (t.get("photo") or {}).get("file")), None)
    size = FINAL_W if p["width"] > FINAL_W else 960 if p["width"] > 960 else None
    big_url = p["thumbUrl"].replace(f"/{SCORE_W}px-", f"/{size}px-") if size and f"/{SCORE_W}px-" in p["thumbUrl"] else p["thumbUrl"]
    try:
        photo = Image.open(io.BytesIO(fetch(big_url))).convert("RGB")
    except Exception:
        photo = Image.open(io.BytesIO(fetch(p["thumbUrl"]))).convert("RGB")
    photo.thumbnail((FINAL_W, FINAL_W))
    pr = parser.probs(photo, 1024)
    extra = make_outputs(t["id"], photo, pr, out)
    (out / "photos").mkdir(parents=True, exist_ok=True)
    th = photo.copy()
    th.thumbnail((480, 480))
    th.save(out / "photos" / f"{t['id']}.jpg", quality=82)
    return {
        "id": t["id"], "name": t["name"], "difficulty": t["game"]["difficulty"],
        "sourceFile": p["file"], "sourcePage": p["pageUrl"], "author": p["author"],
        "license": p["license"], "licenseUrl": p["licenseUrl"],
        "note": "Silhouette adapted from the source photo; shared under the same license where it is share-alike.",
        "photoScore": s, "photoChecks": info, "photosTried": len(scored),
        "differentFromWikipediaPhoto": p["file"] != (t.get("photo") or {}).get("file"),
        "photoYear": year_of(p),
        "detailPhoto": app_photo(detail),
        "leadPhotoYear": year_of(lead_rec) if lead_rec else None,
        **extra,
    }


def app_photo(p: dict) -> dict:
    """Photo record in the shape data/temples.json uses, with a standard-size 960 px thumbnail."""
    thumb = p["thumbUrl"]
    if p["width"] > 960 and f"/{SCORE_W}px-" in thumb:
        thumb = thumb.replace(f"/{SCORE_W}px-", "/960px-")
    elif p["width"] <= 960:
        thumb = p["url"]
    return {
        "file": p["file"], "pageUrl": p["pageUrl"], "url": p["url"], "thumbUrl": thumb,
        "width": p["width"], "height": p["height"], "mime": p.get("mime"), "author": p["author"],
        "license": p["license"], "licenseUrl": p["licenseUrl"], "date": p.get("date"),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default="")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--shard", default="1/1")
    ap.add_argument("--sheets", action="store_true")
    ap.add_argument("--scout", action="store_true")
    ap.add_argument("--picked", action="store_true", help="only temples in picks.json / detail-picks.json")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    data = json.loads(DATA.read_text())
    temples = {t["id"]: t for t in data["temples"]}
    if a.sheets:
        sheets(temples)
        return 0
    if a.picked:
        p = json.loads(PICKS.read_text()) if PICKS.exists() else {}
        dp = json.loads(DETAIL_PICKS.read_text()) if DETAIL_PICKS.exists() else {}
        ids = sorted(set(p) | set(dp))
    elif a.all:
        ids = [i for i, t in temples.items() if t["status"] in GAME_STATUSES]
    else:
        ids = [i.strip() for i in a.ids.split(",") if i.strip()]
    k, n = (int(x) for x in a.shard.split("/"))
    ids = ids[k - 1::n]
    picks = json.loads(PICKS.read_text()) if PICKS.exists() else {}
    DETAIL_PICK.update(json.loads(DETAIL_PICKS.read_text()) if DETAIL_PICKS.exists() else {})
    blocklist = json.loads(BLOCK.read_text()) if BLOCK.exists() else {}
    cats = commons_categories([temples[i] for i in ids if i in temples])
    if a.scout:
        done = []
        for tid in ids:
            t = temples[tid]
            cat = cats.get(tid)
            if not cat:
                try:
                    cat = find_category(t["name"])
                except Exception:
                    cat = None
            try:
                nphotos = scout(t, cat, out)
            except Exception as e:
                print(f"{t['name']}: scout failed: {e}", flush=True)
                nphotos = 0
            done.append({"id": tid, "name": t["name"], "photos": nphotos, "commonsCategory": cat})
            (out / "parts").mkdir(exist_ok=True)
            (out / "parts" / f"scout-{k}.json").write_text(json.dumps(done, ensure_ascii=False, indent=1) + "\n")
        return 0
    parser = Parser()
    credits, problems = [], []
    deadline = time.time() + int(os.environ.get("SIL_MINUTES", "140")) * 60
    for tid in ids:
        t = temples.get(tid)
        if not t:
            problems.append(f"{tid}: not in data file")
            continue
        if time.time() > deadline:
            problems.append(f"{t['name']}: out of time")
            continue
        cat = cats.get(tid)
        if not cat:
            try:
                cat = find_category(t["name"])
            except Exception:
                cat = None
        try:
            c = process(t, cat, parser, picks, set(blocklist.get(tid, [])), out)
        except Exception as e:
            print(f"{t['name']}: failed: {e}", flush=True)
            c = None
        if c is None:
            problems.append(f"{t['name']}: no usable free photo")
        else:
            c["commonsCategory"] = cat
            credits.append(c)
        (out / "parts").mkdir(exist_ok=True)
        (out / "parts" / f"credits-{k}.json").write_text(json.dumps(credits, ensure_ascii=False, indent=1) + "\n")
        (out / "parts" / f"problems-{k}.txt").write_text("".join(p + "\n" for p in problems))
    print(f"Made {len(credits)}; problems {len(problems)}")
    for p in problems:
        print("  ", p)
    return 0


def sheets(temples: dict) -> None:
    """Merge shard credits; draw review sheets: photo | old silhouette | new detailed | new lines | game size."""
    credits = []
    for f in sorted((OUT / "parts").glob("credits-*.json")):
        credits += json.loads(f.read_text())
    by_id = {c["id"]: c for c in credits}
    if (OUT / "credits.json").exists():
        for c in json.loads((OUT / "credits.json").read_text()):
            by_id.setdefault(c["id"], c)
    all_items = sorted(by_id.values(), key=lambda c: c["name"])
    items = [c for c in all_items if not c.get("detailOnly")]
    (OUT / "credits.json").write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n")
    problems = []
    for f in sorted((OUT / "parts").glob("problems-*.txt")):
        problems += [l for l in f.read_text().splitlines() if l.strip()]
    picks = {c["id"]: c["detailPhoto"] for c in all_items if c.get("detailPhoto")}
    wrong_f = OUT / "wrong-photo.json"
    wrong = set(json.loads(wrong_f.read_text())["ids"]) if wrong_f.exists() else set()
    for tid in wrong:
        picks.setdefault(tid, None)
    (ROOT / "data" / "photo-picks.json").write_text(json.dumps(picks, ensure_ascii=False, indent=1) + "\n")
    data = json.loads(DATA.read_text())
    newer, same, recent_none, removed = 0, 0, [], []
    sil_ids = {c["id"] for c in items}
    for t in data["temples"]:
        if t["status"] in GAME_STATUSES:
            t["game"]["eligible"] = t["id"] in sil_ids  # only temples with a checked silhouette
        if t["id"] not in picks:
            continue
        old = (t.get("photo") or {}).get("file")
        t["photo"] = picks[t["id"]]
        if t["photo"] is None:
            removed.append(t["name"])
            continue
        y = year_of(t["photo"])
        if old != t["photo"]["file"]:
            newer += 1
        else:
            same += 1
        if not y or y < 2022:
            recent_none.append(f"{t['name']} ({y or 'date unknown'})")
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    (OUT / "build-report.txt").write_text(
        f"{len(items)} silhouettes\n"
        f"Detail photos: {newer} changed, {same} kept, {len(removed)} removed (showed a different building)\n"
        + "".join(f"  removed: {r}\n" for r in removed)
        + f"Newest usable photo older than 2022 or undated: {len(recent_none)}\n"
        + "".join(f"  {r}\n" for r in recent_none)
        + "".join(f"Skipped: {p}\n" for p in problems))
    (OUT / "review").mkdir(exist_ok=True)
    for old in (OUT / "review").glob("sheet-*.png"):
        old.unlink()
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 17)
    except OSError:
        font = ImageFont.load_default()
    cell, gap, lab = 240, 8, 26
    cols = ["photo", "old", "outline", "windows", "game"]
    per = 8
    for n in range(0, len(items), per):
        chunk = items[n:n + per]
        W = len(cols) * (cell + gap) + gap
        H = len(chunk) * (cell + lab + gap) + gap
        sheet = Image.new("RGB", (W, H), "white")
        d = ImageDraw.Draw(sheet)
        for r, c in enumerate(chunk):
            y = gap + r * (cell + lab + gap)
            tiles = []
            ph = OUT / "photos" / f"{c['id']}.jpg"
            tiles.append(ImageOps.pad(Image.open(ph).convert("RGB"), (cell, cell), color="white") if ph.exists() else None)
            old = OLD / f"{c['id']}.png"
            tiles.append(Image.open(old).convert("RGB").resize((cell, cell)) if old.exists() else None)
            for d_ in ("outline", "detailed"):
                f = OUT / d_ / f"{c['id']}.png"
                tiles.append(Image.open(f).convert("RGB").resize((cell, cell), Image.LANCZOS) if f.exists() else None)
            g = OUT / "game" / f"{c['id']}.png"
            if g.exists():
                gi = Image.new("RGB", (cell, cell), "white")
                small = Image.open(g).convert("RGB").resize((128, 128), Image.LANCZOS)  # about game size on a phone
                gi.paste(small, ((cell - 128) // 2, (cell - 128) // 2))
                tiles.append(gi)
            else:
                tiles.append(None)
            for i, tile in enumerate(tiles):
                x = gap + i * (cell + gap)
                if tile is None:
                    d.rectangle((x, y, x + cell, y + cell), outline="gray")
                    d.text((x + 10, y + cell // 2), "none", fill="gray", font=font)
                else:
                    sheet.paste(tile, (x, y))
                    d.rectangle((x, y, x + cell - 1, y + cell - 1), outline=(220, 220, 220))
            note = "" if not c.get("differentFromWikipediaPhoto") else "  (new photo)"
            d.text((gap, y + cell + 3), f"{n + r + 1}. {c['name'].replace(' Temple', '')}{note}", fill="black", font=font)
        sheet.save(OUT / "review" / f"sheet-{n // per + 1:02d}.png", optimize=True)


if __name__ == "__main__":
    sys.exit(main())
