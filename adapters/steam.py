"""Steam: SteamSpy 'all' pages (read-only reuse of /workspace/pipeline/steam-sentiment/raw) + store appdetails."""
import glob, json, os, re, collections, datetime as dt
from common import Record, get, domain, country_from_domain, AAA

SS_RAW = "/workspace/pipeline/steam-sentiment/raw"   # owned by another job: READ ONLY
NAME = "steam"

def _load_spy(extra_pages):
    apps = {}
    for f in glob.glob(os.path.join(SS_RAW, "all_*.json")):
        try: apps.update(json.load(open(f)))
        except Exception: pass
    # optional extra pages fetched into OUR cache (SteamSpy allows ~1 req/min for 'all')
    have = {int(re.search(r"all_(\d+)", f).group(1)) for f in glob.glob(os.path.join(SS_RAW, "all_*.json"))}
    p = 0
    for page in range(0, 80):
        if p >= extra_pages: break
        if page in have: continue
        try:
            d = get("https://steamspy.com/api.php", {"request": "all", "page": page}, ttl_h=24*7, delay=61, as_json=True, timeout=90)
            apps.update(d); p += 1
        except Exception as e:
            print("  steamspy page", page, e); break
    return apps

def fetch(limit=40, extra_pages=0, **kw):
    apps = _load_spy(extra_pages)
    by = collections.defaultdict(list)
    for v in apps.values():
        dev = (v.get("developer") or "").strip()
        if not dev or "," in dev or AAA.search(dev): continue
        by[dev].append(v)
    cands = []
    for dev, L in by.items():
        tot = sum(x["positive"] + x["negative"] for x in L)
        mx = max(x["positive"] + x["negative"] for x in L)
        if len(L) < 2 or tot < 800 or mx > 400000: continue
        pos = sum(x["positive"] for x in L)
        cands.append((dev, L, tot, pos / max(tot, 1)))
    cands.sort(key=lambda c: -c[2])
    print(f"  steam: {len(apps)} apps, {len(by)} devs, {len(cands)} candidates; detailing top {limit}")
    out = []
    for dev, L, tot, ratio in cands[:limit]:
        latest = max(L, key=lambda x: x["appid"])
        website, rel, pubs, years = "", "", "", None
        try:
            d = get("https://store.steampowered.com/api/appdetails", {"appids": latest["appid"], "cc": "us", "l": "en"},
                    ttl_h=24*14, delay=1.6, as_json=True)
            data = (d.get(str(latest["appid"])) or {}).get("data") or {}
            website = data.get("website") or ""
            rel = (data.get("release_date") or {}).get("date", "")
            pubs = ", ".join(data.get("publishers") or [])
            for fmt in ("%d %b, %Y", "%b %d, %Y", "%b %Y", "%Y"):
                try: years = round((dt.datetime.now() - dt.datetime.strptime(rel, fmt)).days / 365.25, 1); break
                except Exception: pass
        except Exception as e:
            print("  appdetails", latest["appid"], e)
        bigpub = bool(pubs and AAA.search(pubs))   # published by a big publisher: may be a subsidiary -> penalised, flagged
        dom = domain(website)
        sig = "richness"; detail = f"{len(L)} Steam titles, {tot:,} reviews, {ratio:.0%} positive; latest '{latest['name']}' released {rel or '?'}"
        if pubs: detail += f"; publisher {pubs}"
        if years and years >= 2: sig = "distress"; detail += f"; no new release in {years}y"
        if ratio < 0.70: sig = "distress"; detail += "; mixed/negative sentiment"
        out.append(Record(company=dev, listing_title=latest.get("name",""), platform="steam", signal_type=sig, signal_detail=detail, website=website,
            url=f"https://store.steampowered.com/app/{latest['appid']}", country=country_from_domain(dom),
            source="steamspy+appdetails", metrics={"titles": len(L), "reviews": tot, "pos_ratio": round(ratio, 3),
            "years_since_release": years, **({"big_publisher": 1} if bigpub else {})}))
    return out
