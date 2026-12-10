"""Podcasts via the free Apple Podcasts (iTunes) Search API: shows grouped by publisher/network; richness = episodes,
dormancy = latest episode older than 1 year. (Podcast Index needs an API key -> not used.)"""
import collections
from common import Record, get, years_since
import re
NAME = "podcasts"
BIGMEDIA = re.compile(r"iheart|cnbc|bloomberg|audacy|\bnpr\b|the ringer|barstool|cbs|nbc|abc news|\bespn|fox|cnn|new york times|wondery|"
                      r"spotify|sirius|pushkin|bbc|wall street journal|washington post|vox|slate|pbs|siriusxm|amazon|apple|"
                      r"cumulus|westwood|kast media|audioboom|acast|libsyn|podcastone|dear media|the athletic|sports illustrated|"
                      r"forbes|harvard|ted\b|stuff media|crooked|daily wire|tribune|gannett|usa today|reuters|economist", re.I)
TERMS = ["startup", "entrepreneur", "real estate", "law", "medicine", "nursing", "engineering", "software", "data", "design", "film", "music", "books", "religion", "fitness", "food", "travel", "news", "politics", "game development", "video games", "indie games", "business", "technology", "marketing", "healthcare", "education",
         "history", "true crime", "comedy", "sports", "science", "finance", "parenting"]

def fetch(limit=40, **kw):
    nets = collections.defaultdict(lambda: {"shows": [], "eps": 0, "latest": "", "genres": set()})
    for term in TERMS:
        try:
            d = get("https://itunes.apple.com/search", {"term": term, "media": "podcast", "limit": 200, "country": "us"},
                    ttl_h=72, delay=3.2, as_json=True)
        except Exception as e:
            print("  podcasts", term, e); continue
        for p in d.get("results", []):
            a = (p.get("artistName") or "").strip()
            if not a or p.get("collectionName") in nets[a]["shows"]: continue
            x = nets[a]; x["shows"].append(p.get("collectionName", "")); x["eps"] += p.get("trackCount", 0)
            x["latest"] = max(x["latest"], p.get("releaseDate", "")); x["genres"].add(p.get("primaryGenreName", ""))
    out = []
    def key(kv):  # dormant (1y+) networks first, then by back-catalogue size
        y = years_since(kv[1]["latest"]) or 0
        return (0 if y >= 1 else 1, -kv[1]["eps"])
    for name, x in sorted(nets.items(), key=key):
        yrs = years_since(x["latest"])
        if x["eps"] < 50 or BIGMEDIA.search(name): continue
        out.append(Record(company=name, platform="podcasts", signal_type="dormant" if (yrs or 0) >= 1 else "richness",
            segment="game" if "game" in " ".join(x["genres"]).lower() else "non-game", industry="podcast/audio", data_type="podcast",
            url="https://podcasts.apple.com/search?term=" + name.replace(" ", "%20"),
            signal_detail=f"{len(x['shows'])} shows ({', '.join(x['shows'][:3])[:90]}), {x['eps']:,} episodes; latest episode {x['latest'][:10]}",
            source="itunes podcast api", listing_title=(x["shows"] or [""])[0], metrics={"items": len(x["shows"]), "episodes": x["eps"], "years_dormant": yrs}))
        if len(out) >= limit: break
    return out
