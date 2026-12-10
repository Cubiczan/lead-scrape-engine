"""Hacker News (Algolia API, free): shutdowns, sunsets, layoffs, 'acquire my startup' posts."""
import re, time, datetime as dt
from common import Record, get, domain, NON_COMPANY_DOMAINS, country_from_domain
NAME = "hackernews"
QUERIES = [("shutting down", "closure"), ("sunsetting", "closure"), ("we are closing", "closure"), ("winding down", "closure"),
           ("layoffs", "layoff"), ("acquired by", "sale"), ("game studio closes", "closure")]
NEWS = re.compile(r"(news|times|post|journal|blog\.|medium|substack|bloomberg|reuters|cnbc|forbes|wired|verge|arstechnica|"
                  r"techcrunch|businessinsider|axios|theinformation|ft\.com|bbc|guardian|zdnet|404media|gamesindustry|gamedeveloper|"
                  r"pcgamer|ign\.com|kotaku|polygon|eurogamer|venturebeat|engadget|register|cnn|npr|wsj|economist|gizmodo|9to5|macrumors)", re.I)
BIG = re.compile(r"\b(google|amazon|aws|mturk|apple|meta|facebook|microsoft|ea|electronic arts|bioware|ibm|oracle|intel|cisco|mozilla|deno|mullvad|semafor|pitchfork|phillyvoice)\b", re.I)
SUBJ = re.compile(r"^(?:Show HN: |Ask HN: )?([A-Z][\w.&'-]*(?: [A-Z][\w.&'-]*){0,3}) (?:is |are )?(?:shutting down|sunsetting|winding down|closes|is closing|lays off|to shut down|acquired)", re.I)

def fetch(limit=40, days=120, **kw):
    since = int(time.time() - days * 86400)
    out, seen = [], set()
    for q, sig in QUERIES:
        try:
            d = get("https://hn.algolia.com/api/v1/search_by_date", {"query": q, "tags": "story", "hitsPerPage": 100,
                    "numericFilters": f"created_at_i>{since},points>5"}, ttl_h=12, delay=1.0, as_json=True)
        except Exception as e:
            print("  hn", q, e); continue
        for h in d.get("hits", []):
            if h["objectID"] in seen: continue
            seen.add(h["objectID"])
            title, url = h.get("title") or "", h.get("url") or ""
            if not re.search(re.escape(q), title, re.I): continue
            if not re.search(re.escape(q), title, re.I): continue
            dom = domain(url)
            m = SUBJ.search(title)
            comp = re.sub(r"\s+(is|are|has)$", "", m.group(1), flags=re.I) if m else ""
            if BIG.search(comp + " " + dom): continue
            if not m and (not dom or NEWS.search(dom) or dom.endswith(("github.io", "medium.com"))): continue
            if not m and (not dom or NEWS.search(dom) or dom.endswith(("github.io", "medium.com"))): continue
            if dom and not NEWS.search(dom) and not any(dom == x or dom.endswith("." + x) for x in NON_COMPANY_DOMAINS):
                comp = comp or dom.split(".")[-2].title()
                web = "https://" + ".".join(dom.split(".")[-2:]) if dom.count(".") >= 1 else ""
            else:
                web = ""
            if not comp or len(comp) < 3: continue
            game = bool(re.search(r"\bgame|studio\b", title, re.I))
            out.append(Record(company=comp, platform="hackernews", signal_type=sig, segment="game" if game else "non-game",
                industry="games" if game else "software", signal_detail=f"{title} ({h.get('points')} pts)", website=web,
                url=url or f"https://news.ycombinator.com/item?id={h['objectID']}", country=country_from_domain(domain(web)),
                timestamp=dt.datetime.fromtimestamp(h["created_at_i"]).astimezone().isoformat(timespec="seconds"),
                source="hn-algolia", metrics={"points": h.get("points", 0)}))
            if len(out) >= limit: return out
    return out
