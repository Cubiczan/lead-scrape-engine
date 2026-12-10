#!/usr/bin/env python3
"""Cubiczan multiplatform lead engine.
   python engine.py --sources steam,reddit,youtube,itch,hackernews,uk_gazette,github_archived,gamenews,roundup_miner,platforms --limit 40
Writes out_leads/leads_merged.csv (+ out_leads/raw_<source>.csv, out_leads/excluded.csv, out_leads/run_log.json).
Contacts nobody. Read-only on other jobs' folders."""
import argparse, csv, importlib, json, os, sys, time, traceback, collections, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (Record, iso_country, FIELDS, data_type_for, ROOT, domain, norm_name, EU_EEA, country_from_domain, load_existing_leads, exclusion_reason, now)
OUT = os.path.join(ROOT, "out_leads"); os.makedirs(OUT, exist_ok=True)
ALL = ["steam", "reddit", "youtube", "itch", "hackernews", "uk_gazette", "github_archived", "gamenews", "roundup_miner", "platforms",
       "app_store", "google_play", "podcasts", "sketchfab", "npm_abandoned", "openlibrary_publishers", "music_labels", "site_watch"]
SIG_W = {"insolvency": 35, "closure": 35, "sale": 30, "layoff": 25, "distress": 25, "dormant": 25, "shelved": 20, "funding": 15, "richness": 0, "presence": 0}

def score(g):
    m = g["metrics"]
    reviews = max(m.get("reviews", 0), m.get("ratings", 0)); titles = max(m.get("titles", 0), m.get("items", 0)); subs = m.get("subscribers", 0) + m.get("downloads", 0) ** 0.5 + m.get("followers", 0)
    stars = m.get("stars", 0) + m.get("episodes", 0) * 10
    rich = min(40, 8 * math.log10(1 + reviews) + 3 * min(titles, 6) + 3 * math.log10(1 + subs) + 3 * math.log10(1 + stars)
               + (12 if g["platforms"] & {"uk_gazette", "roundup"} and g["segment"] == "non-game" and g["industry"] in ("it/msp", "software", "data/analytics", "market research", "healthcare", "logistics", "legal", "engineering", "software agency") else 0))
    sw = dict(SIG_W)
    if g["platforms"] == {"hackernews"}: sw["closure"] = 18   # HN closures are mostly products of bigger firms
    dist = min(40, max([sw.get(s, 0) for s in g["signal_types"]] + [0]) + 5 * (len(g["signal_types"] - {"presence", "richness"}) - 1 if len(g["signal_types"] - {"presence", "richness"}) > 1 else 0))
    yrs = m.get("years_since_release") or m.get("years_dormant")
    if yrs and yrs >= 2: dist = min(40, dist + 5)
    excl = {"no": 20, "unknown": 10, "yes": 0}[g["on_data_marketplace"]]
    pen = -12 if g.get("big_publisher") else 0
    bonus = pen + 3 * (len(g["platforms"]) - 1) + (3 if g["contact_emails"] else 0) + (2 if g["website"] else 0)
    return round(rich, 1), round(dist, 1), excl, round(rich + dist + excl + bonus, 1)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", default=",".join(ALL)); ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--steam-extra-pages", type=int, default=0, help="extra SteamSpy pages to fetch (1/min)")
    ap.add_argument("--browser-task", default="", help="URL|||GOAL for the optional browser_agent")
    ap.add_argument("--no-merge", action="store_true", help="only write out_leads/raw_<source>.csv (for parallel runs)")
    ap.add_argument("--merge-raw", action="store_true", help="skip fetching; merge every out_leads/raw_<source>.csv")
    a = ap.parse_args()
    t0 = time.time(); log = {"started": now(), "sources": {}}
    recs = []
    srcs = ALL if a.sources.strip() == "all" else [x.strip() for x in a.sources.split(",") if x.strip()]
    if a.merge_raw:
        for s in ALL:
            p = os.path.join(OUT, f"raw_{s}.csv")
            if not os.path.exists(p): continue
            n0 = len(recs)
            for row in csv.DictReader(open(p, newline="")):
                m = json.loads(row.pop("metrics") or "{}"); row = {k: v for k, v in row.items() if k in FIELDS}
                r = Record(**row, metrics=m); r._adapter = s; recs.append(r)
            log["sources"][s] = {"rows": len(recs) - n0, "from": "raw csv"}
        srcs = []
    for s in srcs:
        st = time.time()
        try:
            mod = importlib.import_module("adapters." + s)
            rs = mod.fetch(limit=a.limit, extra_pages=a.steam_extra_pages, browser_task=a.browser_task)
            log["sources"][s] = {"rows": len(rs), "secs": round(time.time() - st, 1)}
            print(f"[{s}] {len(rs)} rows in {time.time()-st:.0f}s")
            with open(os.path.join(OUT, f"raw_{s}.csv"), "w", newline="") as fh:
                w = csv.DictWriter(fh, FIELDS + ["metrics"]); w.writeheader(); [w.writerow(r.row()) for r in rs]
            for r in rs: r._adapter = s
            recs += rs
        except Exception as e:
            log["sources"][s] = {"error": repr(e)}; print(f"[{s}] ERROR {e}"); traceback.print_exc()
    if a.no_merge:
        json.dump(log, open(os.path.join(OUT, f"run_log_{'_'.join(srcs)[:60]}.json"), "w"), indent=1); print(json.dumps(log)); return
    # ---- dedupe/merge ----
    ex_names, ex_doms = load_existing_leads()
    groups, excluded = {}, []
    key_by_dom, key_by_name = {}, {}
    for r in recs:
        d = domain(r.website); n = norm_name(r.company)
        if d and any(d.endswith(x) for x in ("itch.io", "youtube.com", "github.com")): d = ""
        why = exclusion_reason(r.company, d, ex_names, ex_doms)
        if why: excluded.append({**r.row(), "excluded_reason": why}); continue
        k = key_by_dom.get(d) if d else None
        k = k or key_by_name.get(n) or (d or n)
        if not k: continue
        g = groups.setdefault(k, {"company": r.company, "website": "", "platforms": set(), "signal_types": set(), "details": [],
              "urls": [], "country": "", "contact_names": set(), "contact_emails": set(), "segment": r.segment, "industry": r.industry,
              "metrics": collections.Counter(), "first_seen": r.timestamp, "on_data_marketplace": "unknown", "data_types": set(), "sources": set(), "listing_url": "", "listing_title": ""})
        if d: key_by_dom[d] = k
        if n: key_by_name[n] = k
        g["website"] = g["website"] or r.website; g["platforms"].add(r.platform.split(":")[0]); g["signal_types"].add(r.signal_type)
        g["details"].append(f"[{r.platform}] {r.signal_detail}"); g["urls"].append(r.url)
        if r.url and not g["listing_url"]: g["listing_url"] = r.url
        if r.listing_title and not g["listing_title"]: g["listing_title"] = r.listing_title
        g["data_types"].add(r.data_type or data_type_for(r.platform, r.segment))
        g["sources"].add(f"{getattr(r, '_adapter', '') or r.platform.split(':')[0]}:{r.source}" if r.source else (getattr(r, '_adapter', '') or r.platform))
        g["country"] = iso_country(g["country"] or r.country or country_from_domain(d))
        g["contact_names"].update(x for x in r.contact_names.split("; ") if x); g["contact_emails"].update(x for x in r.contact_emails.split("; ") if x)
        if r.segment == "non-game": g["segment"], g["industry"] = "non-game", r.industry
        if "big_publisher" in r.metrics: g["big_publisher"] = True
        for mk, mv in r.metrics.items():
            if isinstance(mv, (int, float)) and mv is not None: g["metrics"][mk] = max(g["metrics"][mk], mv)
    rows = []
    for k, g in groups.items():
        rich, dist, excl, tot = score(g)
        emails = "; ".join(sorted(g["contact_emails"]))
        rows.append({"data_type": ",".join(sorted(g["data_types"])), "source": ",".join(sorted(g["sources"])),
            "company": g["company"], "domain": domain(g["website"]), "website": g["website"], "country": g["country"],
            "eu_eea": "yes" if g["country"] in EU_EEA else ("unknown" if not g["country"] else "no"),
            "listing_url": g["listing_url"] or next((u for u in g["urls"] if u), ""), "listing_title": g["listing_title"] or g["company"],
            "contact_names": "; ".join(sorted(g["contact_names"])), "contact_emails": emails,
            "email_status": "unverified" if emails else "none",
            "signals": ",".join(sorted(g["signal_types"])) + " :: " + " | ".join(g["details"])[:600],
            "segment": g["segment"], "industry": g["industry"], "platforms": ",".join(sorted(g["platforms"])),
            "signal_types": ",".join(sorted(g["signal_types"])),
            "urls": " ".join(dict.fromkeys(u for u in g["urls"] if u))[:400], "on_data_marketplace": g["on_data_marketplace"],
            "staff_count": "unknown", "big_publisher_ties": "yes" if g.get("big_publisher") else "", "score_richness": rich, "score_distress": dist, "score_exclusivity": excl, "score_total": tot,
            "first_seen": g["first_seen"] or now(), "run_at": now()})
    rows.sort(key=lambda r: (r["data_type"], -r["score_total"]))
    cols = list(rows[0].keys()) if rows else ["company"]
    with open(os.path.join(OUT, "leads_merged.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(rows)
    if excluded:
        with open(os.path.join(OUT, "excluded.csv"), "w", newline="") as fh:
            w = csv.DictWriter(fh, list(excluded[0].keys())); w.writeheader(); w.writerows(excluded)
    log.update({"raw_rows": len(recs), "excluded": len(excluded), "merged": len(rows), "secs": round(time.time() - t0, 1), "finished": now()})
    json.dump(log, open(os.path.join(OUT, "run_log.json"), "w"), indent=1)
    print(json.dumps(log, indent=1))

if __name__ == "__main__":
    main()
