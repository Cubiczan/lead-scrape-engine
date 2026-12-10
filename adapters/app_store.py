"""Apple App Store via the free iTunes Search + Lookup APIs. Owner = seller/artist; richness = apps + ratings;
dormancy = newest version older than 2 years."""
import collections
from common import Record, get, domain, country_from_domain, years_since, AAA
NAME = "app_store"
TERMS = ["word game", "solitaire", "bible", "weather", "dictionary", "pdf scanner", "invoice", "crm", "pharmacy", "nursing", "trucking", "construction", "math", "music lessons", "radio", "puzzle game", "kids learning", "fitness tracker", "recipe", "language learning", "meditation", "photo editor",
         "trivia", "board game", "medical reference", "field service", "inventory", "logistics", "real estate", "legal forms"]

def fetch(limit=40, **kw):
    artists = collections.defaultdict(lambda: {"name": "", "seller_url": "", "hits": 0})
    for term in TERMS:
        try:
            d = get("https://itunes.apple.com/search", {"term": term, "entity": "software", "limit": 200, "country": "us"},
                    ttl_h=72, delay=3.2, as_json=True)
        except Exception as e:
            print("  itunes search", term, e); continue
        for a in d.get("results", []):
            x = artists[a["artistId"]]; x["name"] = a.get("sellerName") or a.get("artistName"); x["hits"] += 1
            x["seller_url"] = x["seller_url"] or a.get("sellerUrl") or ""
    out = []
    for aid, x in sorted(artists.items(), key=lambda kv: -kv[1]["hits"]):
        if len(out) >= limit * 2: break
        if AAA.search(x["name"] or ""): continue
        try:
            d = get("https://itunes.apple.com/lookup", {"id": aid, "entity": "software", "limit": 200, "country": "us"},
                    ttl_h=24 * 7, delay=3.2, as_json=True)
        except Exception as e:
            print("  itunes lookup", aid, e); continue
        apps = [r for r in d.get("results", []) if r.get("wrapperType") == "software"]
        if not apps: continue
        ratings = sum(r.get("userRatingCount", 0) for r in apps)
        newest = max(apps, key=lambda r: r.get("currentVersionReleaseDate", ""))
        yrs = years_since(newest.get("currentVersionReleaseDate"))
        avg = sum(r.get("averageUserRating", 0) * r.get("userRatingCount", 0) for r in apps) / max(ratings, 1)
        web = x["seller_url"] or next((r.get("sellerUrl") for r in apps if r.get("sellerUrl")), "")
        dormant = (yrs or 0) >= 2 or (ratings > 50 and avg < 3.0)
        out.append(Record(company=x["name"], platform="app_store", signal_type="dormant" if dormant else "richness",
            segment="non-game" if not any("Games" in (r.get("genres") or []) for r in apps) else "game",
            industry="mobile apps", data_type="mobile_app", website=web, country=country_from_domain(domain(web)),
            url=f"https://apps.apple.com/developer/id{aid}",
            signal_detail=f"{len(apps)} iOS apps, {ratings:,} ratings (avg {avg:.1f}); newest update {newest.get('currentVersionReleaseDate','?')[:10]} ({newest.get('trackName','')[:40]})",
            source="itunes api", listing_title=newest.get('trackName', ''), metrics={"items": len(apps), "ratings": ratings, "years_dormant": yrs}))
    out.sort(key=lambda r: (r.signal_type != 'dormant', -r.metrics.get('ratings', 0)))
    return out[:limit]
