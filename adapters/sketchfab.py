"""Sketchfab (free public API v3): 3D asset owners. Richness = models + followers; dormancy = no new model in 2+ years."""
from common import Record, get, domain, country_from_domain, years_since
NAME = "sketchfab"
TERMS = ["studio", "games", "3d scan", "archviz", "photogrammetry", "museum", "vr", "assets", "lowpoly", "animation", "architecture", "heritage", "scan", "character", "vehicle", "furniture", "product", "medical", "university", "agency", "interactive", "realtime", "ar", "nft", "weapons", "props", "environment"]

def fetch(limit=40, **kw):
    users = {}
    for q in TERMS:
        d = {}
        for pg in range(4):
            try: d = get("https://api.sketchfab.com/v3/search", {"type": "users", "q": q, "count": 24, "cursor": pg * 24} if pg else {"type": "users", "q": q, "count": 24}, ttl_h=72, delay=1.5, as_json=True)
            except Exception as e: print("  sketchfab", q, e); break
            for u in d.get("results", []):
                if u.get("modelCount", 0) < 5 and u.get("followerCount", 0) < 50: continue
                users[u["uid"]] = u
    ranked = sorted(users.values(), key=lambda u: -(u.get("modelCount", 0) + u.get("followerCount", 0) / 10))
    out = []
    for u in ranked[:limit]:
        last = ""
        try:
            m = get("https://api.sketchfab.com/v3/search", {"type": "models", "username": u.get("username"), "sort_by": "-publishedAt", "count": 1}, ttl_h=24 * 7, delay=1.5, as_json=True)
            if m.get("results"): last = m["results"][0].get("publishedAt", "")
        except Exception as e:
            print("  sketchfab models", u.get("username"), e)
        yrs = years_since(last)
        web = u.get("website") or ""
        out.append(Record(company=u.get("displayName") or u.get("username"), listing_title=(u.get("displayName") or u.get("username")) + " (Sketchfab profile)", platform="sketchfab",
            signal_type="dormant" if (yrs or 0) >= 2 else "richness", segment="non-game", industry="3d assets", data_type="3d_assets",
            website=web, country=country_from_domain(domain(web)) or (u.get("country") or "").upper()[:2],
            url=u.get("profileUrl", f"https://sketchfab.com/{u.get('username')}"),
            signal_detail=f"{u.get('modelCount',0)} models, {u.get('followerCount',0):,} followers, account {u.get('account','?')}; last model {last[:10] or '?'}",
            source="sketchfab api", metrics={"items": u.get("modelCount", 0), "followers": u.get("followerCount", 0), "years_dormant": yrs}))
    return out
