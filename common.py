"""Shared helpers: record schema, polite cached HTTP, normalisation, exclusions."""
import csv, glob, hashlib, json, os, re, time, datetime as dt
from dataclasses import dataclass, field, asdict
from urllib.parse import urlparse
import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(ROOT, "cache")
os.makedirs(CACHE, exist_ok=True)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
FIELDS = ["company", "website", "platform", "segment", "industry", "data_type", "signal_type", "signal_detail",
          "url", "country", "contact_names", "contact_emails", "timestamp", "source", "listing_title"]

@dataclass
class Record:
    company: str
    platform: str
    signal_type: str          # richness | distress | sale | closure | insolvency | layoff | funding | presence
    signal_detail: str = ""
    website: str = ""
    url: str = ""
    country: str = ""
    contact_names: str = ""   # only names published publicly
    contact_emails: str = ""  # only emails published on the company's own domain
    segment: str = "game"     # game | non-game
    industry: str = "games"
    data_type: str = ""       # game | mobile_app | 3d_assets | video | podcast | codebase | books_comics | elearning | operational
    timestamp: str = ""
    source: str = ""
    listing_title: str = ""   # title of the listing (app / game / show / package / notice) when the adapter knows it
    metrics: dict = field(default_factory=dict)  # numeric hints for scoring (reviews, titles, years_since_release...)
    def row(self):
        d = asdict(self); m = d.pop("metrics")
        d["metrics"] = json.dumps(m, separators=(",", ":"))
        d["timestamp"] = d["timestamp"] or now()
        return d

DATA_TYPE_BY_PLATFORM = {"steam": "game", "itch.io": "game", "gamenews": "game", "gog": "game", "platform_studios_ranked": "game", "platform_studios_enriched": "game", "platform_studios_ranked_all": "game", "reddit": "game",
    "youtube": "video", "podcasts": "podcast", "app_store": "mobile_app", "google_play": "mobile_app", "sketchfab": "3d_assets",
    "github": "codebase", "npm": "codebase", "hackernews": "codebase", "openlibrary": "books_comics", "uk_gazette": "operational",
    "roundup": "operational", "musicbrainz": "music_label", "bandcamp": "music_label"}
COUNTRY_ISO = {"united states":"US","usa":"US","united states of america":"US","united kingdom":"GB","uk":"GB","england":"GB","scotland":"GB","wales":"GB",
    "japan":"JP","poland":"PL","canada":"CA","germany":"DE","france":"FR","sweden":"SE","spain":"ES","australia":"AU","netherlands":"NL","italy":"IT",
    "china":"CN","cyprus":"CY","finland":"FI","brazil":"BR","ukraine":"UA","south korea":"KR","korea":"KR","new zealand":"NZ","russia":"RU","belgium":"BE",
    "denmark":"DK","czech republic":"CZ","czechia":"CZ","ireland":"IE","argentina":"AR","mexico":"MX","turkey":"TR","slovakia":"SK","switzerland":"CH",
    "israel":"IL","romania":"RO","singapore":"SG","hungary":"HU","norway":"NO","india":"IN","indonesia":"ID","serbia":"RS","south africa":"ZA",
    "portugal":"PT","estonia":"EE","taiwan":"TW","bulgaria":"BG","armenia":"AM","chile":"CL","thailand":"TH","hong kong":"HK","greece":"GR","austria":"AT",
    "slovenia":"SI","georgia":"GE","united arab emirates":"AE","malaysia":"MY","venezuela":"VE","malta":"MT","philippines":"PH","croatia":"HR","latvia":"LV",
    "pakistan":"PK","lithuania":"LT","kazakhstan":"KZ","iceland":"IS","luxembourg":"LU","belarus":"BY","vietnam":"VN","colombia":"CO","peru":"PE","egypt":"EG"}
def iso_country(c):
    c = (c or "").strip()
    if len(c) == 2: return c.upper()
    return COUNTRY_ISO.get(c.lower(), c)

def data_type_for(platform, segment):
    p = platform.split(":")[0]
    return DATA_TYPE_BY_PLATFORM.get(p, "game" if segment == "game" else "operational")

def years_since(iso):
    """Years since an ISO-ish date string; None if unparseable."""
    import datetime as _dt
    try:
        d = _dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        if d.tzinfo is None: d = d.replace(tzinfo=_dt.timezone.utc)
        return round((_dt.datetime.now(_dt.timezone.utc) - d).days / 365.25, 2)
    except Exception:
        return None

def now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")

_last = {}
def get(url, params=None, ttl_h=24, delay=1.5, as_json=False, headers=None, timeout=30):
    """GET with on-disk cache (ttl hours) and a per-host polite delay."""
    key = hashlib.sha1((url + json.dumps(params or {}, sort_keys=True)).encode()).hexdigest()
    p = os.path.join(CACHE, key)
    if os.path.exists(p) and time.time() - os.path.getmtime(p) < ttl_h * 3600:
        txt = open(p, encoding="utf-8").read()
        return json.loads(txt) if as_json else txt
    host = urlparse(url).netloc
    wait = delay - (time.time() - _last.get(host, 0))
    if wait > 0: time.sleep(wait)
    h = {"User-Agent": UA}; h.update(headers or {})
    for attempt in range(3):
        r = requests.get(url, params=params, headers=h, timeout=timeout)
        _last[host] = time.time()
        if r.status_code == 429:
            time.sleep(10 * (attempt + 1)); continue
        break
    if r.status_code != 200:
        raise RuntimeError(f"{r.status_code} {url}")
    open(p, "w", encoding="utf-8").write(r.text)
    return r.json() if as_json else r.text

def domain(u):
    if not u: return ""
    if "://" not in u: u = "http://" + u
    d = urlparse(u).netloc.lower().split("@")[-1].split(":")[0]
    return d[4:] if d.startswith("www.") else d

NON_COMPANY_DOMAINS = set("""reddit.com redd.it imgur.com youtube.com youtu.be twitter.com x.com facebook.com instagram.com
tiktok.com linkedin.com discord.gg discord.com store.steampowered.com steampowered.com steamcommunity.com itch.io
github.com gitlab.com medium.com substack.com google.com docs.google.com drive.google.com patreon.com kickstarter.com
wikipedia.org en.wikipedia.org bit.ly linktr.ee t.co apps.apple.com play.google.com twitch.tv gamejolt.com
news.ycombinator.com techcrunch.com theverge.com bloomberg.com reuters.com nytimes.com wsj.com""".split())

SUFFIX = re.compile(r"\b(ltd|limited|llc|inc|incorporated|corp|corporation|gmbh|s\.?a\.?|s\.?r\.?l\.?|b\.?v\.?|plc|co|company|oy|ab|pty|sp\. ?z ?o\.?o\.?|studios?|games|entertainment|interactive|software|digital|productions?|group|holdings)\b\.?", re.I)
def norm_name(n):
    n = (n or "").lower().replace("&", " and ")
    n = re.sub(r"\(.*?\)", " ", n)
    n2 = SUFFIX.sub(" ", n)
    n2 = re.sub(r"[^a-z0-9]+", "", n2)
    return n2 or re.sub(r"[^a-z0-9]+", "", n)

EU_EEA = {"AT","BE","BG","HR","CY","CZ","DK","EE","FI","FR","DE","GR","HU","IE","IT","LV","LT","LU","MT","NL","PL","PT",
          "RO","SK","SI","ES","SE","IS","LI","NO"}
TLD_CC = {"de":"DE","fr":"FR","pl":"PL","nl":"NL","se":"SE","fi":"FI","dk":"DK","es":"ES","it":"IT","cz":"CZ","sk":"SK",
          "at":"AT","be":"BE","pt":"PT","ie":"IE","hu":"HU","ro":"RO","bg":"BG","hr":"HR","si":"SI","ee":"EE","lv":"LV",
          "lt":"LT","gr":"GR","no":"NO","is":"IS","uk":"GB","ca":"CA","au":"AU","nz":"NZ","jp":"JP","kr":"KR","br":"BR",
          "ru":"RU","ua":"UA","in":"IN","cn":"CN","tr":"TR","ch":"CH","mx":"MX","ar":"AR","sg":"SG"}
def country_from_domain(d):
    tld = (d or "").rsplit(".", 1)[-1]
    return TLD_CC.get(tld, "")

# ---- Exclusions -------------------------------------------------------------
HARD_EXCLUDE = ["Thunder Lotus", "Eversim", "Rojeh Games", "Ratalaika", "Tiger Analytics", "Green Li-ion", "Blackteal Energy",
    "Purim Ventures", "WRS Health", "Lovingly", "Sproxil",
    # Arbor Data's 34 referred studios (22 added Dec 9 + earlier referrals)
    "Fictiorama", "Rumbling", "Neved Tech", "CN Studio", "straka", "Gamabilis", "Babaroga", "Bedtime", "Iron Wolf",
    "Oldways", "Mazerance", "Drzewiecki", "OlynaD", "Bully", "3D-LABS", "Ziax", "Teotl", "Frozen Logic", "IKRO",
    "Q-Games", "Yellow Dot", "Xlab", "Hidden Path", "Ouaz Games", "Pixel Maniacs", "Nitro Games", "Etherfield",
    "Over the Top Games", "Tic Toc Games", "Wave Alchemy", "Quantum Stage", "3000AD", "Centurion Developments"]
AAA = re.compile(r"valve|ubisoft|electronic arts|^ea$|activision|blizzard|bethesda|capcom|sega|square enix|bandai|konami|take-two|"
    r"^2k|rockstar|microsoft|xbox|sony|playstation|nintendo|warner|paradox|embracer|thq|focus entertainment|bungie|riot games|"
    r"epic games|gearbox|cd projekt|tencent|netease|nexon|krafton|devolver|team17|annapurna|kalypso|hooded horse|raw fury|"
    r"humble|deep silver|id software|obsidian|crytek|techland|mojang|supercell|zynga|^king$|machinegames|ea sports|"
    r"plaion|koei|tecmo|level-5|atlus|11 bit|giants software|frontier developments|rebellion|codemasters|"
    r"mihoyo|hoyoverse|bytedance|garena|playtika|scopely|ironsource|unity technologies|roblox", re.I)
FINANCE = re.compile(r"\b(capital|ventures?|partners fund|investments?|investor|bank|lending|lender|loans?|credit union|"
    r"private equity|asset management|vc fund|holdings fund)\b", re.I)

def load_existing_leads():
    """Names + domains already in /workspace/pipeline lead files (read-only scan)."""
    names, doms = set(), set()
    base = "/workspace/pipeline"
    pats = ["leads/*.csv", "leads/*/*.csv", "crm/followup_tracker.csv", "outreach/*/*.csv", "outreach/*/*/*.csv"]
    files = set()
    for p in pats: files.update(glob.glob(os.path.join(base, p)))
    for f in files:
        if "scrape-engine" in f or os.path.getsize(f) > 30_000_000: continue
        try:
            with open(f, newline="", encoding="utf-8", errors="ignore") as fh:
                for row in csv.DictReader(fh):
                    for k, v in row.items():
                        if not k or not v: continue
                        kl = k.lower()
                        if kl in ("company", "company_name", "organization", "org", "studio", "developer", "account", "business_name"):
                            n = norm_name(v)
                            if len(n) >= 3: names.add(n)
                        elif kl in ("domain", "website", "company_domain", "url", "site") and "." in v:
                            doms.add(domain(v))
                        elif "email" in kl and "@" in v:
                            doms.add(v.split("@")[-1].strip().lower())
        except Exception:
            continue
    for f in glob.glob(os.path.join(base, "arbor-cands-work/*.txt")):
        for line in open(f, encoding="utf-8", errors="ignore"):
            parts = [x.strip() for x in line.split("|")]
            for x in parts:
                if "@" in x: doms.add(x.split("@")[-1].lower())
            if len(parts) >= 3:
                cand = parts[1] if not parts[0].isdigit() else parts[2]
                n = norm_name(cand)
                if len(n) >= 3: names.add(n)
    generic = {"gmail.com","outlook.com","hotmail.com","yahoo.com","icloud.com","proton.me","protonmail.com"}
    return names, doms - generic

def exclusion_reason(rec_company, rec_domain, ex_names, ex_doms):
    n = norm_name(rec_company)
    for h in HARD_EXCLUDE:
        hn = norm_name(h)
        if hn and (n == hn or (len(hn) >= 5 and hn in n)):
            return "hard-exclude:" + h
    if AAA.search(rec_company or ""): return "aaa/publisher"
    if FINANCE.search(rec_company or ""): return "finance/investor"
    if rec_domain and rec_domain in ex_doms: return "already-in-pipeline(domain)"
    if n and n in ex_names: return "already-in-pipeline(name)"
    return ""

# ---- Fetch layer: Firecrawl Local (if running) else plain requests -----------------
FIRECRAWL_LOCAL = os.environ.get("FIRECRAWL_LOCAL_URL", "")   # e.g. http://127.0.0.1:3002 (FIRECRAWL_CLOUD=off firecrawl-local serve --allow-private)
def fetch_page(url, ttl_h=24 * 7, timeout=30):
    """Return (status, html_or_markdown). Uses Firecrawl Local /v2/scrape when FIRECRAWL_LOCAL_URL is set (JS rendering via
    local Chrome, nothing sent to Firecrawl Cloud when FIRECRAWL_CLOUD=off); otherwise cached requests."""
    if os.environ.get("USE_CRAWL4AI") == "1":
        try:
            import crawl4ai_client
            d = crawl4ai_client.render(url, ttl_h=ttl_h, timeout=timeout); return d["status"], d["html"]
        except Exception as e:
            print("  crawl4ai fallback:", str(e)[:80])
    if FIRECRAWL_LOCAL:
        key = hashlib.sha1(("fc:" + url).encode()).hexdigest(); p = os.path.join(CACHE, key)
        if os.path.exists(p) and time.time() - os.path.getmtime(p) < ttl_h * 3600:
            d = json.load(open(p)); return d["status"], d["html"]
        try:
            r = requests.post(FIRECRAWL_LOCAL.rstrip("/") + "/v2/scrape", json={"url": url, "formats": ["rawHtml"]}, timeout=timeout + 30).json()
            data = r.get("data") or {}
            st = (data.get("metadata") or {}).get("statusCode", 200 if r.get("success") else 0)
            html = data.get("rawHtml") or data.get("html") or ""
            json.dump({"status": st, "html": html}, open(p, "w")); return st, html
        except Exception as e:
            return 0, str(e)
    try:
        return 200, get(url, ttl_h=ttl_h, delay=1.2, timeout=timeout)
    except Exception as e:
        m = re.match(r"(\d{3}) ", str(e)); return (int(m.group(1)) if m else 0), str(e)
