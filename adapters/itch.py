"""itch.io browse pages (top sellers / top rated / most recent); groups games by author."""
import collections, os
import deepscrape_client
DS_FIELDS = [{"name": "title", "description": "game title"}, {"name": "author", "description": "developer/author name"}, {"name": "author_url", "description": "href of the author link"}]
from bs4 import BeautifulSoup
from common import Record, get
NAME = "itch"
PAGES = ["https://itch.io/games/top-sellers", "https://itch.io/games/top-rated", "https://itch.io/games/featured",
         "https://itch.io/games/price-paid/top-sellers",
         "https://itch.io/games/newest", "https://itch.io/games/genre-action", "https://itch.io/games/genre-adventure",
         "https://itch.io/games/genre-rpg", "https://itch.io/games/genre-strategy", "https://itch.io/games/genre-simulation",
         "https://itch.io/games/genre-puzzle", "https://itch.io/games/genre-visual-novel", "https://itch.io/games/genre-horror",
         "https://itch.io/games/genre-platformer", "https://itch.io/games/genre-shooter", "https://itch.io/games/genre-interactive-fiction",
         "https://itch.io/games/tag-educational", "https://itch.io/games/genre-card-game"]

def fetch(limit=40, pages=None, **kw):
    pages = pages or max(2, min(40, limit // 40))
    by = collections.defaultdict(lambda: {"games": [], "genres": set(), "url": ""})
    for base in PAGES:
        for p in range(1, pages + 1):
            if os.environ.get("USE_DEEPSCRAPE") == "1" and deepscrape_client.available():
                try:
                    recs, meta = deepscrape_client.extract(f"{base}?page={p}", "itch_browse", DS_FIELDS)
                    for x in recs:
                        if not x.get("author") or not x.get("title"): continue
                        d = by[x["author"].strip()]; d["url"] = x.get("author_url", "")
                        if x["title"] not in d["games"]: d["games"].append(x["title"])
                    continue
                except Exception as e:
                    print("  deepscrape fallback to bs4:", e)
            try: html = get(base, {"page": p}, ttl_h=24, delay=2.0)
            except Exception as e: print("  itch", base, e); continue
            for c in BeautifulSoup(html, "lxml").select("div.game_cell"):
                a = c.select_one(".game_author a"); t = c.select_one(".game_title a"); g = c.select_one(".game_genre")
                if not a or not t: continue
                d = by[a.text.strip()]; d["url"] = a.get("href", "")
                if t.text.strip() not in d["games"]: d["games"].append(t.text.strip())
                if g: d["genres"].add(g.text.strip())
    ranked = sorted(by.items(), key=lambda kv: -len(kv[1]["games"]))
    out = []
    for name, d in ranked[:limit]:
        out.append(Record(company=name, listing_title=(d["games"] or [""])[0], platform="itch.io", signal_type="presence", website=d["url"], url=d["url"],
            signal_detail=f"{len(d['games'])} games on itch.io charts: {', '.join(d['games'][:4])}; genres {', '.join(sorted(d['genres']))[:80]}",
            source="itch browse", metrics={"titles": len(d["games"])}))
    return out
