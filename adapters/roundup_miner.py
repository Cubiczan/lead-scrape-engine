"""Roundup miner (StanSadokov technique): SERP for 'top/best X in Y' roundups -> extract every company linked in each
roundup -> optional '{company} alternatives' pass -> open each company's own site and save ONLY contacts it publishes
(owner/C-suite names, emails on its own domain).
SERP backends (no paid proxies):
  1) Firecrawl Local keyless search if FIRECRAWL_API_URL is set (cargo install firecrawl-local; FIRECRAWL_CLOUD=off firecrawl-local serve)
  2) seeds/roundup_serp.json written by the agent from the brave-search / Exa connectors: [{"query":..,"segment":..,"industry":..,"urls":[..]}]
"""
import json, os, re, requests
from bs4 import BeautifulSoup
from common import Record, get, fetch_page, domain, NON_COMPANY_DOMAINS, country_from_domain, ROOT
NAME = "roundup_miner"
SEEDS = os.path.join(ROOT, "seeds/roundup_serp.json")
DEFAULT_QUERIES = [("top indie game studios in {x}", "game", "games", ["the UK", "Canada", "Australia", "Texas", "Brazil"]),
                   ("best game development companies {x}", "game", "games", ["London", "Montreal", "Austin"]),
                   ("top managed IT service providers {x}", "non-game", "it/msp", ["UK", "Texas", "Ohio"]),
                   ("best software development agencies {x}", "non-game", "software agency", ["Manchester", "Toronto"]),
                   ("top market research firms {x}", "non-game", "market research", ["UK", "USA"])]
TITLE = r"(?:CEO|Chief Executive Officer|Founder|Co-Founder|Co-founder|Owner|Managing Director|President|CTO|COO|CFO|Studio Head|Director)"
NAME_TITLE = re.compile(rf"([A-Z][a-z]+(?: [A-Z][a-z'-]+){{1,2}})\s*[,–\-|]\s*{TITLE}|{TITLE}\s*[,:–\-|]?\s*([A-Z][a-z]+(?: [A-Z][a-z'-]+){{1,2}})")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
DIRECTORY = re.compile(r"clutch|goodfirms|designrush|themanifest|sortlist|g2\.com|capterra|upwork|fiverr|glassdoor|indeed|crunchbase|"
                       r"yelp|trustpilot|tracxn|builtin|wellfound|angel\.co|zoominfo|apollo|ycombinator|f6s|gamedevmap|mobygames", re.I)

def _serp():
    api = os.environ.get("FIRECRAWL_API_URL")
    jobs = []
    if api:
        for tmpl, seg, ind, xs in DEFAULT_QUERIES:
            for x in xs:
                q = tmpl.format(x=x)
                try:
                    r = requests.post(api.rstrip("/") + "/v1/search", json={"query": q, "limit": 8}, timeout=60).json()
                    jobs.append({"query": q, "segment": seg, "industry": ind, "urls": [d["url"] for d in r.get("data", [])]})
                except Exception as e:
                    print("  firecrawl search", q, e)
    elif os.path.exists(SEEDS):
        jobs = json.load(open(SEEDS))
    else:
        print("  roundup_miner: no FIRECRAWL_API_URL and no seeds/roundup_serp.json; skipped")
    return jobs

def _companies_from_roundup(url):
    try: html = get(url, ttl_h=24*7, delay=2.0, timeout=25)
    except Exception as e: print("  roundup page", url[:80], e); return []
    s = BeautifulSoup(html, "lxml"); src = domain(url); found = {}
    for a in s.select("article a[href], main a[href], .entry-content a[href], h2 a[href], h3 a[href]") or s.select("a[href]"):
        d = domain(a.get("href", ""))
        if not d or d == src or src.endswith(d) or d.endswith(src) or DIRECTORY.search(d): continue
        if any(d == x or d.endswith("." + x) for x in NON_COMPANY_DOMAINS): continue
        txt = a.get_text(" ", strip=True)
        if not txt or len(txt) > 60 or txt.lower() in ("website", "visit website", "here", "link", "read more", "source"):
            txt = d.split(".")[0].replace("-", " ").title()
        found.setdefault(d, txt)
    return list(found.items())

def site_contacts(dom):
    """Fetch homepage + about/team/contact pages; return (names, own-domain emails) the company publishes itself."""
    names, emails = [], set()
    for path in ["", "/about", "/about-us", "/team", "/contact", "/company"]:
        st, html = fetch_page(f"https://{dom}{path}", ttl_h=24*14, timeout=15)
        if st != 200: continue
        text = BeautifulSoup(html, "lxml").get_text(" ", strip=True)
        for e in EMAIL.findall(html):
            e = e.lower()
            if e.split("@")[-1].endswith(dom) and not re.search(r"\.(png|jpg|gif|webp|svg)$", e): emails.add(e)
        for m in NAME_TITLE.finditer(text):
            n = (m.group(1) or m.group(2) or "").strip()
            if n and n not in names and len(names) < 3: names.append(n)
    return names, sorted(emails)[:3]

def fetch(limit=40, contacts=15, **kw):
    out, seen = [], set()
    for job in _serp():
        for u in job.get("urls", [])[:6]:
            for d, label in _companies_from_roundup(u):
                if d in seen: continue
                seen.add(d)
                out.append(Record(company=label, listing_title=label, website="https://" + d, platform="roundup", signal_type="presence",
                    segment=job.get("segment", "game"), industry=job.get("industry", "games"), url=u,
                    country=country_from_domain(d), signal_detail=f"listed in roundup for '{job['query']}'",
                    source="serp:" + ("firecrawl" if os.environ.get("FIRECRAWL_API_URL") else "seeds")))
    out = out[:limit]
    for r in out[:contacts]:
        n, e = site_contacts(domain(r.website))
        r.contact_names = "; ".join(n); r.contact_emails = "; ".join(e)
    return out
