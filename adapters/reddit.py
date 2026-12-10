"""Reddit via the free PullPush mirror (reddit.com .json returns 403 from this box). Distress/sale/funding signals."""
import re, os, json, html, time, datetime as dt
from common import Record, ROOT, get, domain, NON_COMPANY_DOMAINS, country_from_domain
NAME = "reddit"
SUBS_GAME = ["gamedev", "IndieDev", "indiegaming", "gamedevclassifieds", "Unity3D", "unrealengine", "godot", "gameDevJobs"]
SUBS_BIZ = ["SaaS", "startups", "Entrepreneur", "smallbusiness", "msp", "sysadmin", "sweatystartup", "EntrepreneurRideAlong"]
QUERIES = {"closure": ["studio closing", "shutting down studio", "closing our studio", "we are shutting down"],
           "layoff": ["layoffs studio", "laid off"],
           "sale": ["selling IP", "selling our game", "selling my saas", "acquire my business", "selling the company"],
           "shelved": ["shelving project", "cancelled our game"],
           "funding": ["looking for funding", "looking for publisher"]}
STEAM_RE = re.compile(r"store\.steampowered\.com/app/(\d+)")
URL_RE = re.compile(r"https?://[^\s)\]>\"']+")
STUDIO_RE = re.compile(r"\b(?:our|my) (?:studio|company|team|agency)[,:]? (?:called |named )?([A-Z][\w&'.-]*(?: [A-Z][\w&'.-]*){0,3})")

def _company(text):
    m = STEAM_RE.search(text)
    if m:
        try:
            d = get("https://store.steampowered.com/api/appdetails", {"appids": m.group(1)}, ttl_h=24*14, delay=1.6, as_json=True)
            data = (d.get(m.group(1)) or {}).get("data") or {}
            devs = data.get("developers") or []
            if devs: return devs[0], data.get("website") or "", f"https://store.steampowered.com/app/{m.group(1)}"
        except Exception: pass
    for u in URL_RE.findall(text):
        d = domain(u)
        if d and not any(d == x or d.endswith("." + x) for x in NON_COMPANY_DOMAINS) and "." in d:
            return d.split(".")[0].replace("-", " ").title(), "https://" + d, ""
    m = STUDIO_RE.search(text)
    if m: return m.group(1).strip(" ."), "", ""
    return None, "", ""

SEEDS = os.path.join(ROOT, "seeds/reddit_serp.json")
SIGNAL_RE = {"closure": r"clos(e|ing|ed)|shut(ting)? down|wind(ing)? down", "layoff": r"laid off|layoff", "sale": r"sell(ing)?|acquire|for sale",
             "shelved": r"shelv|cancel", "funding": r"funding|publisher|investor"}

def _classify(text):
    for sig, rx in SIGNAL_RE.items():
        if re.search(rx, text, re.I): return sig
    return ""

def fetch(limit=60, **kw):
    """Backend 1: subreddit /new/.rss (Reddit throttles this box hard: 429s are skipped, never hammered).
       Backend 2: seeds/reddit_serp.json written by the agent from Brave/Exa site:reddit.com searches.
       (PullPush was dropped: it now refuses free agent scraping.)"""
    out, items = [], []
    fails = 0
    for sub in SUBS_GAME + SUBS_BIZ:
        if fails >= 2: print("  reddit rss: throttled, skipping remaining subs (seeds still used)"); break
        try:
            xml = get(f"https://www.reddit.com/r/{sub}/new.rss", {"limit": 100}, ttl_h=6, delay=8,
                      headers={"User-Agent": "cubiczan-leadresearch/0.1"})
        except Exception as e:
            print("  reddit rss", sub, str(e)[:60]); fails += 1; continue
        for e in xml.split("<entry>")[1:]:
            title = html.unescape((re.search(r"<title>(.*?)</title>", e, re.S) or [None, ""])[1])
            body = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape((re.search(r"<content[^>]*>(.*?)</content>", e, re.S) or [None, ""])[1])))
            link = (re.search(r'<link href="([^"]+)"', e) or [None, ""])[1]
            items.append({"sub": sub, "title": title, "text": body, "url": link, "ts": (re.search(r"<updated>(.*?)<", e) or [None, ""])[1]})
    if os.path.exists(SEEDS):
        for s in json.load(open(SEEDS)):
            items.append({"sub": s.get("sub") or (re.search(r"/r/([^/]+)", s["url"]) or [None, "?"])[1], "title": s.get("title", ""),
                          "text": s.get("text", ""), "url": s["url"], "ts": s.get("ts", ""), "company": s.get("company", "")})
    seen = set()
    for it in items:
        if it["url"] in seen: continue
        seen.add(it["url"])
        sig = _classify(it["title"] + " " + it["text"])
        if not sig: continue
        comp, web, extra = (it["company"], "", "") if it.get("company") else _company(it["title"] + "\n" + it["text"])
        if not comp: continue
        if "unnamed" in comp: continue
        seg = "non-game" if it["sub"] in SUBS_BIZ else "game"
        out.append(Record(company=comp, platform=f"reddit:r/{it['sub']}", signal_type=sig, segment=seg,
            industry="games" if seg == "game" else "software/smb", signal_detail=it["title"][:200], website=web,
            url=it["url"], country=country_from_domain(domain(web)), timestamp=it["ts"], source="reddit"))
        if len(out) >= limit: break
    return out
