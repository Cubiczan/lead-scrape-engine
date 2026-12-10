"""PI-firm directory harvest (Texas, Florida, California, Georgia pilot). LIST AND AUDIT ONLY: reads public directory
pages; no forms, calls, chats, emails, and no accident/crash/police-report data.

Sources
  findlaw      plain HTTP, city/county pages -> name, website, phone, rating, reviews, address   (backbone, free)
  superlawyers Firecrawl Local (Cloudflare) metro pages -> attorney, firm, phone                  (names for decision-makers)
  justia       Firecrawl Local, opportunistic (Cloudflare intermittently 403s)
  treg_maps    Treg google.serp.maps results saved as JSON by the operator -> Google rating, review_count, 24h hours
Output: /workspace/pipeline/pi-firms/raw/<source>.jsonl  (append-only; checkpointed every 100 cards / page batch)
Usage:  python3 adapters/pi_firms.py findlaw [--states texas,florida,...] [--threads 4]
"""
import argparse, json, os, re, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup

OUT = os.environ.get("PI_OUT", "/workspace/pipeline/pi-firms")
RAW = os.path.join(OUT, "raw"); os.makedirs(RAW, exist_ok=True)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
STATES = {"texas": "TX", "florida": "FL", "california": "CA", "georgia": "GA"}
FC = os.environ.get("FIRECRAWL_LOCAL_URL", "http://127.0.0.1:3002")
_lock = threading.Lock()

def fc_html(url, timeout=120):
    r = requests.post(FC.rstrip("/") + "/v2/scrape", json={"url": url, "formats": ["rawHtml"]}, timeout=timeout).json()
    d = r.get("data") or {}
    return d.get("rawHtml", ""), (d.get("metadata") or {}).get("statusCode")

def http(url, tries=3):
    for i in range(tries):
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=30)
            if r.status_code == 429: time.sleep(5 * (i + 1)); continue
            return r.status_code, r.text
        except Exception:
            time.sleep(2 * (i + 1))
    return 0, ""

def root_domain(u):
    if not u: return ""
    if "//" not in u: u = "http://" + u
    h = (urlparse(u).hostname or "").lower()
    h = re.sub(r"^(www\d?|m)\.", "", h)
    parts = h.split(".")
    if len(parts) > 2 and not (len(parts[-1]) == 2 and parts[-2] in ("co", "com", "org")):
        h = ".".join(parts[-2:])
    return h

# ---------------- FindLaw ----------------
def findlaw_cards(html, page_url):
    s = BeautifulSoup(html, "html.parser")
    out = []
    for c in s.select("li.fl-serp-card"):
        t = c.select_one(".fl-serp-card-title")
        if not t: continue
        txt = re.sub(r"\s+", " ", c.get_text(" ", strip=True))
        site = ""
        for a in c.find_all("a", href=True):
            if "visit website" in a.get_text(strip=True).lower(): site = a["href"]
        tel = next((a["href"][4:] for a in c.find_all("a", href=True) if a["href"].startswith("tel:")), "")
        rv = c.select_one("[aria-label*='reviews']")
        rating = reviews = None
        if rv:
            m = re.search(r"([\d.]+) out of 5 stars rating - (\d+) reviews?", rv.get("aria-label", ""))
            if m: rating, reviews = float(m.group(1)), int(m.group(2))
        addr = re.search(r"(\d[^|]*?, [A-Za-z .'-]+, [A-Z]{2} \d{5})", txt)
        sl = re.search(r"(\d+) Super Lawyers", txt)
        yrs = re.search(r"(\d+) Years?\s*Experience", txt)
        out.append(dict(source="findlaw", firm_name=t.get_text(strip=True), profile_url=t.get("href", ""), website=site,
                        phone=tel, address=addr.group(1) if addr else "", rating=rating, reviews=reviews,
                        super_lawyers=int(sl.group(1)) if sl else None, years_exp=int(yrs.group(1)) if yrs else None,
                        free_consult="Free Consultation" in txt, sponsored="Sponsored" in txt,
                        extra_offices=int(m.group(1)) if (m := re.search(r"(\d+) Additional Offices?", txt)) else 0,
                        page=page_url))
    tot = re.search(r"of (\d+)\s*(?:\d+\s*)*(?:Next)?", re.sub(r"\s+", " ", s.select_one("[class*=paginat]").get_text(" ")) if s.select_one("[class*=paginat]") else "")
    total = None
    m = re.search(r"Results\s+\d+\s+to\s+\d+\s+of\s+(\d+)", re.sub(r"\s+", " ", s.get_text(" ")))
    if m: total = int(m.group(1))
    return out, total

def findlaw_state_pages(state):
    base = f"https://lawyers.findlaw.com/personal-injury-plaintiff/{state}/"
    pages = {}
    for u in (base, base + "all-cities/"):
        code, h = http(u)
        for a in BeautifulSoup(h, "html.parser").find_all("a", href=True):
            m = re.match(rf"https://lawyers\.findlaw\.com/personal-injury-plaintiff/{state}/([a-z0-9-]+)/$", a["href"])
            if m and m.group(1) != "all-cities": pages[a["href"]] = m.group(1)
    return pages

METROS = ["houston", "dallas", "san-antonio", "austin", "fort-worth", "el-paso", "miami", "orlando", "tampa", "jacksonville",
          "fort-lauderdale", "los-angeles", "san-diego", "san-francisco", "sacramento", "san-jose", "oakland", "atlanta", "savannah"]

def findlaw_harvest(states, threads=4, delay=0.4):
    tag = os.environ.get("FL_TAG", "")
    done_f = os.path.join(RAW, f"findlaw{tag}_done.json")
    done = set(json.load(open(done_f))) if os.path.exists(done_f) else set()
    out_f = os.path.join(RAW, f"findlaw{tag}.jsonl")
    seen = set()
    for fp in sorted(__import__("glob").glob(os.path.join(RAW, "findlaw*.jsonl"))):
        for l in open(fp):
            try: seen.add(json.loads(l)["profile_url"])
            except Exception: pass
    fo = open(out_f, "a"); n = [0]
    def save():
        json.dump(sorted(done), open(done_f, "w")); fo.flush()
    def do(url):
        if url in done: return
        pg, total = 1, None
        while True:
            u = url if pg == 1 else f"{url}?page={pg}"
            code, h = http(u)
            time.sleep(delay)
            if code != 200: break
            cards, tot = findlaw_cards(h, url)
            if not cards: break
            for c in cards: c["state"] = url.split("/")[-3 if url.endswith("/") else -2]
            with _lock:
                new = [c for c in cards if c["profile_url"] not in seen]
                for c in cards: fo.write(json.dumps(c) + "\n")   # raw rows kept (city/page provenance); build() dedupes
                for c in cards: seen.add(c["profile_url"])
                n[0] += len(cards)
            total = tot or total
            # stop paginating once a page adds no firm we have not already seen (directory pages repeat nearby firms)
            if not new and pg > 1: break
            if not total or pg * 20 >= total or pg >= 60: break
            pg += 1
        with _lock:
            done.add(url)
            if len(done) % 25 == 0: save(); print(f"[findlaw] pages done={len(done)} cards={n[0]}", flush=True)
    for st in states:
        pages = findlaw_state_pages(st)
        urls = sorted(pages, key=lambda u: (pages[u] not in METROS, "county" in u, u))
        print(f"[findlaw] {st}: {len(urls)} city/county pages", flush=True)
        with ThreadPoolExecutor(threads) as ex: list(ex.map(do, urls))
        with _lock: save()
    fo.close(); print("[findlaw] DONE", flush=True)

# ---------------- Super Lawyers (names; via Firecrawl Local) ----------------
SL_METROS = {"texas": ["houston", "dallas", "san-antonio", "austin", "fort-worth", "el-paso"],
             "florida": ["miami", "orlando", "tampa", "jacksonville", "fort-lauderdale", "west-palm-beach", "tallahassee", "st-petersburg"],
             "california": ["los-angeles", "san-diego", "san-francisco", "sacramento", "san-jose", "oakland", "irvine", "fresno", "long-beach"],
             "georgia": ["atlanta", "savannah", "augusta", "macon", "columbus"]}
def sl_cards(html):
    s = BeautifulSoup(html, "html.parser"); out = []; seen = set()
    for c in s.select("div.card"):
        a = c.select_one('a[href*="/lawyer/"]')
        if not a: continue
        prof = a["href"].split("?")[0]
        if prof in seen or "profiles.superlawyers.com" not in prof: continue
        seen.add(prof)
        nm = c.find(["h2", "h3", "h4"])
        txt = re.sub(r"\s+", " ", c.get_text(" ", strip=True))
        if not nm: continue
        name = nm.get_text(strip=True)
        m = re.search(re.escape(name) + r"\s+(.*?)\s*(\(?\d{3}\)?[ -.]\d{3}[ -.]\d{4})", txt)
        out.append(dict(source="superlawyers", attorney=name, firm_name=(m.group(1) if m else "").strip(),
                        phone=m.group(2) if m else "", profile_url=prof, rising_star="Rising Stars" in txt))
    return out

def superlawyers_harvest(states, max_pages=8):
    out_f = os.path.join(RAW, "superlawyers.jsonl"); done_f = os.path.join(RAW, "superlawyers_done.json")
    done = set(json.load(open(done_f))) if os.path.exists(done_f) else set()
    fo = open(out_f, "a")
    for st in states:
        for city in SL_METROS[st]:
            for pg in range(1, max_pages + 1):
                u = f"https://attorneys.superlawyers.com/personal-injury-plaintiff/{st}/{city}/" + (f"?page={pg}" if pg > 1 else "")
                if u in done: continue
                try: h, sc = fc_html(u)
                except Exception as e: print("sl err", u, e); break
                cards = sl_cards(h) if sc == 200 else []
                if not cards: break
                for c in cards: c["state"] = st; c["city"] = city
                fo.write("\n".join(json.dumps(c) for c in cards) + "\n"); fo.flush(); done.add(u)
                json.dump(sorted(done), open(done_f, "w")); print(f"[sl] {st}/{city} p{pg}: {len(cards)}", flush=True)
                time.sleep(1.5)
    fo.close()

def superlawyers_all(state, max_pages=45):
    """Every city SL lists for PI in a state (not just metros), full depth. Own out/done files per state so shards can run in parallel."""
    cf = os.path.join(RAW, f"sl_cities_{state}.json")
    if os.path.exists(cf): cities = json.load(open(cf))
    else:
        for attempt in range(6):
            h, sc = fc_html(f"https://attorneys.superlawyers.com/personal-injury-plaintiff/{state}/")
            if sc == 200: break
            time.sleep(5 * (attempt + 1))
        cities = sorted({m.group(1) for a in BeautifulSoup(h, "html.parser").find_all("a", href=True)
                     if (m := re.search(rf"/personal-injury-plaintiff/{state}/([a-z0-9-]+)/?$", a["href"]))})
        if len(cities) > 20: json.dump(cities, open(cf, "w"))
    big = SL_METROS.get(state, [])
    cities = big + [c for c in cities if c not in big]
    print(f"[sl_all] {state}: {len(cities)} cities", flush=True)
    out_f = os.path.join(RAW, f"superlawyers_all_{state}.jsonl"); done_f = os.path.join(RAW, f"superlawyers_all_{state}_done.json")
    done = set(json.load(open(done_f))) if os.path.exists(done_f) else set()
    sl_seen = set()
    for fp in __import__("glob").glob(os.path.join(RAW, "superlawyers*.jsonl")):
        for l in open(fp):
            try: sl_seen.add(json.loads(l)["profile_url"])
            except Exception: pass
    fo = open(out_f, "a")
    for city in cities:
        for pg in range(1, max_pages + 1):
            u = f"https://attorneys.superlawyers.com/personal-injury-plaintiff/{state}/{city}/" + (f"?page={pg}" if pg > 1 else "")
            if u in done: continue
            cards = None
            for attempt in range(4):
                try: h, sc = fc_html(u)
                except Exception as e: sc = None
                if sc == 200: cards = sl_cards(h); break
                time.sleep(4 * (attempt + 1))        # Cloudflare 403 under load: back off, do not record as empty
            if cards is None: print("sl blocked", u, flush=True); break
            done.add(u)
            if not cards: break
            newc = [c for c in cards if c["profile_url"] not in sl_seen]
            sl_seen.update(c["profile_url"] for c in cards)
            if not newc: break                      # page repeats already-seen attorneys (small-city pages fall back to nearby results)
            for c in cards: c["state"] = state; c["city"] = city
            fo.write("\n".join(json.dumps(c) for c in cards) + "\n"); fo.flush()
            time.sleep(1.0)
        json.dump(sorted(done), open(done_f, "w"))
        print(f"[sl_all] {state}/{city} pages={sum(1 for d in done if f'/{city}/' in d)}", flush=True)
    fo.close()

# ---------------- Super Lawyers profile -> firm website resolver ----------------
def sl_resolve(threads=3):
    """For Super Lawyers firms not matched to a FindLaw/Maps firm, read the public profile page's 'Visit website' link."""
    sys.path.insert(0, os.path.dirname(__file__))
    import pi_firms_build as b
    firms = b.build()
    matched_profiles = set()
    for f in firms:
        if f["domain"] and "superlawyers" in f["sources"]:
            for a in f["attorneys"]: matched_profiles.add(a["url"])
    rows = []; _s = set()
    for fp in sorted(__import__("glob").glob(os.path.join(RAW, "superlawyers*.jsonl"))):
        for l in open(fp):
            r = json.loads(l)
            if r["profile_url"] not in _s: _s.add(r["profile_url"]); rows.append(r)
    firm_keys = {}
    for r in rows:
        if r["profile_url"] in matched_profiles: continue
        k = (b.norm_name(r.get("firm_name")), b.digits(r.get("phone")))
        if k == ("", ""): k = r["profile_url"]     # no firm shown on the listing card: read each attorney's own profile
        firm_keys.setdefault(k, r)
    out_f = os.path.join(RAW, "sl_sites.jsonl")
    done = set()
    if os.path.exists(out_f):
        for l in open(out_f): done.add(json.loads(l)["profile_url"])
    todo = [r for r in firm_keys.values() if r["profile_url"] not in done]
    print(f"[sl_resolve] {len(todo)} profiles to read ({len(done)} done)", flush=True)
    fo = open(out_f, "a"); n = [0]
    def w(r):
        site = firm = phone = ""
        try:
            h, sc = fc_html(r["profile_url"], timeout=60)
            if sc == 200:
                sp = BeautifulSoup(h, "html.parser")
                for a in sp.find_all("a", href=True):
                    if a.get_text(strip=True).lower().startswith("visit website") and not site: site = a["href"]
                    if "/lawfirm/" in a["href"] and a.get_text(strip=True) and not firm: firm = a.get_text(" ", strip=True)[:120]
                m = re.search(r"(\(?\d{3}\)?[ -.]\d{3}[ -.]\d{4})", sp.get_text(" "))
                phone = m.group(1) if m else ""
        except Exception: pass
        with _lock:
            fo.write(json.dumps(dict(profile_url=r["profile_url"], website=site, firm_name=firm, phone=phone)) + "\n"); n[0] += 1
            if n[0] % 100 == 0: fo.flush(); print(f"[sl_resolve] {n[0]}/{len(todo)}", flush=True)
    with ThreadPoolExecutor(threads) as ex: list(ex.map(w, todo))
    fo.close(); print("[sl_resolve] DONE", flush=True)


def sl_findlaw_resolve(threads=3):
    """Super Lawyers firms whose profile shows no website: follow the profile's 'visit my FindLaw profile' link (public page) for the site."""
    sys.path.insert(0, os.path.dirname(__file__))
    import pi_firms_build as b
    firms = b.build()
    out_f = os.path.join(RAW, "sl_fl_sites.jsonl"); done = set()
    if os.path.exists(out_f):
        for l in open(out_f): done.add(json.loads(l)["profile_url"])
    todo = []
    for f in firms:
        if f["domain"] or "superlawyers" not in f["sources"]: continue
        u = f["profile_urls"].get("superlawyers")
        if u and u not in done: todo.append(u)
    print(f"[sl_fl] {len(todo)} firms to look up", flush=True)
    fo = open(out_f, "a"); n = [0]
    def w(u):
        fl = site = ""
        try:
            h, sc = fc_html(u, timeout=60)
            if sc == 200:
                for a in BeautifulSoup(h, "html.parser").find_all("a", href=True):
                    if "lawyers.findlaw.com" in a["href"] and "profile" in a.get_text(" ", strip=True).lower(): fl = a["href"]; break
            if fl:
                code, fh = http(fl)
                if code == 200:
                    for a in BeautifulSoup(fh, "lxml").find_all("a", href=True):
                        if a.get_text(strip=True).lower() == "website": site = a["href"]; break
        except Exception: pass
        with _lock:
            fo.write(json.dumps(dict(profile_url=u, findlaw_url=fl, website=site)) + "\n"); fo.flush(); n[0] += 1
            if n[0] % 100 == 0: print(f"[sl_fl] {n[0]}/{len(todo)}", flush=True)
    with ThreadPoolExecutor(threads) as ex: list(ex.map(w, todo))
    fo.close(); print("[sl_fl] DONE", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("source"); ap.add_argument("--states", default=",".join(STATES))
    ap.add_argument("--threads", type=int, default=4); a = ap.parse_args()
    sts = a.states.split(",")
    if a.source == "findlaw": findlaw_harvest(sts, a.threads)
    elif a.source == "superlawyers": superlawyers_harvest(sts)
    elif a.source == "sl_resolve": sl_resolve(a.threads)
    elif a.source == "sl_findlaw": sl_findlaw_resolve(a.threads)
    elif a.source == "sl_all":
        for st in sts: superlawyers_all(st)
