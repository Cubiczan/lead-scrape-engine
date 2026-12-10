"""Console/other-store ingest: reads CSV/JSON produced by the platforms job in /workspace/pipeline/steam-sentiment/platforms/
(READ ONLY; owned by another job). Picks up any *.csv with a developer/company column, plus gog_raw.json."""
import csv, glob, json, os, collections
from common import Record, AAA
NAME = "platforms"
DIR = "/workspace/pipeline/steam-sentiment/platforms"

def fetch(limit=200, **kw):
    out = []
    for f in sorted(glob.glob(os.path.join(DIR, "*.csv"))):
        with open(f, newline="", encoding="utf-8", errors="ignore") as fh:
            for row in csv.DictReader(fh):
                low = {k.lower(): v for k, v in row.items() if k}
                comp = low.get("developer") or low.get("company") or low.get("studio") or ""
                if not comp or AAA.search(comp): continue
                out.append(Record(company=comp, platform=low.get("platform") or os.path.basename(f).split(".")[0],
                    signal_type=low.get("signal_type") or "presence", signal_detail=low.get("signal_detail") or low.get("title") or "",
                    website=low.get("website", ""), url=low.get("url", ""), country=low.get("country", ""), source=os.path.basename(f)))
    g = os.path.join(DIR, "gog_raw.json")
    if os.path.exists(g):
        by = collections.defaultdict(list)
        for p in json.load(open(g)):
            for d in (p.get("developers") or [])[:1]:
                if not AAA.search(d): by[d].append(p)
        for d, L in sorted(by.items(), key=lambda kv: -len(kv[1])):
            out.append(Record(company=d, platform="gog", signal_type="presence", url="https://www.gog.com" + (L[0].get("storeLink") or ""),
                signal_detail=f"{len(L)} GOG titles: {', '.join(x['title'] for x in L[:3])}", source="gog_raw.json",
                metrics={"titles": len(L)}))
    if not out: print("  platforms: no CSV yet in", DIR)
    return out[:limit]
