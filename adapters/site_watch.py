"""Change tracking on known leads' own sites (DeepScrape changeTracking idea, done locally): re-fetch homepages of the
previous run's leads and flag distress when a site dies, 404s, is parked/for sale, or announces closure; also records
a content hash so big changes between runs are visible. Uses Firecrawl Local when FIRECRAWL_LOCAL_URL is set."""
import csv, hashlib, json, os, re
from bs4 import BeautifulSoup
from common import Record, ROOT, fetch_page, domain
NAME = "site_watch"
STATE = os.path.join(ROOT, "cache", "site_watch_state.json")
PREV = os.path.join(ROOT, "out_leads", "leads_merged.csv")
CLOSED = re.compile(r"(ceased trading|has closed|we are closing|shutting down|closed (its|our) doors|studio (is )?clos|"
                    r"thank you for (all )?(the|your) (years|support)|in administration|entered administration|liquidat|"
                    r"this domain (is|may be) for sale|buy this domain|domain parking|parked free)", re.I)

def fetch(limit=40, **kw):
    if not os.path.exists(PREV): print("  site_watch: no previous leads_merged.csv yet"); return []
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    rows = [r for r in csv.DictReader(open(PREV)) if r.get("website")][:limit]
    out = []
    for r in rows:
        dom = domain(r["website"])
        if not dom or dom.endswith(("itch.io", "github.com", "youtube.com")): continue
        st, html = fetch_page("https://" + dom, ttl_h=20)
        text = BeautifulSoup(html, "lxml").get_text(" ", strip=True)[:20000] if st == 200 else ""
        h = hashlib.sha1(re.sub(r"\d+", "", text).encode()).hexdigest()
        prev = state.get(dom, {})
        why = ""
        if st in (0, 404, 410) or (st >= 500): why = f"site unreachable/HTTP {st}"
        elif CLOSED.search(text): why = "site text: " + CLOSED.search(text).group(0)
        elif prev.get("hash") and prev["hash"] != h and abs(len(text) - prev.get("len", 0)) > 0.6 * max(prev.get("len", 1), 1):
            why = f"homepage changed sharply ({prev.get('len')} -> {len(text)} chars)"
        state[dom] = {"hash": h, "len": len(text), "status": st}
        if why:
            out.append(Record(company=r["company"], website=r["website"], platform="site_watch", signal_type="distress",
                segment=r.get("segment", "game"), industry=r.get("industry", "games"), country=r.get("country", ""),
                signal_detail=why, url="https://" + dom, source="site_watch"))
    json.dump(state, open(STATE, "w"))
    return out
