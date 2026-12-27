"""Copy each shard's own results from artifacts/part-<k>/ into silhouettes-v2/.

Every shard uploads the whole silhouettes-v2 folder, which also holds older files from the
checkout, so only the files for temples that shard actually processed are taken from it.

Run: python scripts/merge_v2_parts.py artifacts
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "silhouettes-v2"
DIRS = ("detailed", "game", "svg", "outline", "masks", "photos", "candidates", "contact")


def main() -> int:
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "artifacts")
    (OUT / "parts").mkdir(parents=True, exist_ok=True)
    for old in (OUT / "parts").glob("*"):
        old.unlink()
    total = 0
    for part in sorted(src.glob("part-*")):
        k = part.name.split("-")[1]
        cred = part / "parts" / f"credits-{k}.json"
        sc = part / "parts" / f"scout-{k}.json"
        if sc.exists():
            shutil.copy2(sc, OUT / "parts" / sc.name)
        if not cred.exists() and not sc.exists():
            print(f"{part.name}: no credits file")
            continue
        items = json.loads(cred.read_text()) if cred.exists() else json.loads(sc.read_text())
        ids = {c["id"] for c in items}
        for d in DIRS:
            for f in (part / d).glob("*") if (part / d).exists() else []:
                tid = f.name.split(".")[0].replace("-openings", "")
                if tid in ids:
                    (OUT / d).mkdir(exist_ok=True)
                    shutil.copy2(f, OUT / d / f.name)
        if cred.exists():
            shutil.copy2(cred, OUT / "parts" / cred.name)
        prob = part / "parts" / f"problems-{k}.txt"
        if prob.exists():
            shutil.copy2(prob, OUT / "parts" / prob.name)
        total += len(items)
        print(f"{part.name}: {len(items)} temples")
    print(f"merged {total}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
