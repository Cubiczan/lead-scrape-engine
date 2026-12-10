"""GitHub: organisation-owned repos archived recently (abandoned products/codebases). Unauthenticated API, polite."""
import datetime as dt
from common import Record, get, domain, country_from_domain
NAME = "github_archived"
QUERIES = [("topic:game archived:true", "game"), ("topic:unity archived:true", "game"), ("topic:godot archived:true", "game"),
           ("topic:saas archived:true", "non-game"), ("topic:healthcare archived:true", "non-game"),
           ("topic:logistics archived:true", "non-game"), ("topic:sdk archived:true", "non-game"), ("topic:fintech archived:true", "non-game"),
           ("topic:edtech archived:true", "non-game"), ("topic:ios archived:true", "non-game"), ("topic:android archived:true", "non-game"),
           ("topic:api-client archived:true", "non-game"), ("topic:unreal-engine archived:true", "game")]

def fetch(limit=30, **kw):
    since = (dt.date.today() - dt.timedelta(days=365)).isoformat()
    orgs = {}
    for q, seg in QUERIES:
        try:
            d = get("https://api.github.com/search/repositories", {"q": f"{q} pushed:>{since} stars:>5", "sort": "updated", "per_page": 50},
                    ttl_h=24, delay=7, as_json=True, headers={"Accept": "application/vnd.github+json"})
        except Exception as e:
            print("  github", q, e); continue
        for r in d.get("items", []):
            o = r["owner"]
            if o.get("type") != "Organization": continue
            x = orgs.setdefault(o["login"], {"seg": seg, "repos": [], "stars": 0})
            x["repos"].append(r["name"]); x["stars"] += r.get("stargazers_count", 0)
    out = []
    for login, x in sorted(orgs.items(), key=lambda kv: -kv[1]["stars"])[:limit]:
        name, web, loc = login, "", ""
        try:
            od = get(f"https://api.github.com/orgs/{login}", ttl_h=24*7, delay=1.5, as_json=True)
            name = od.get("name") or login; web = od.get("blog") or ""; loc = od.get("location") or ""
        except Exception as e:
            print("  gh org", login, e)
        out.append(Record(company=name, listing_title=(x["repos"] or [""])[0], platform="github", signal_type="dormant", data_type="codebase", segment=x["seg"],
            industry="games" if x["seg"] == "game" else "software", website=web, url=f"https://github.com/{login}",
            country=country_from_domain(domain(web)), source="github search",
            signal_detail=f"archived repos: {', '.join(x['repos'][:4])} ({x['stars']} stars); location {loc or '?'}",
            metrics={"stars": x["stars"], "archived_repos": len(x["repos"])}))
    return out
