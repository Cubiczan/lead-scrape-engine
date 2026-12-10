"""Open Library (free search API): small comics / graphic-novel / education / book publishers by catalogue size and the
year of their latest title (dormancy = nothing new in 2+ years)."""
import collections, datetime as dt
from common import Record, get, AAA
NAME = "openlibrary_publishers"
SUBJECTS = ["comics", "graphic novels", "manga", "textbooks", "study guides", "children's picture books", "role playing games"]
BIG = r"penguin|random house|harper|simon|macmillan|hachette|scholastic|wiley|pearson|mcgraw|elsevier|springer|oxford|cambridge|marvel|dc comics|viz|dark horse|image comics|idw|kodansha|shueisha|disney|prentice hall|vertigo|tandem library|turtleback|perfection learning|sagebrush|demco|bound to stay bound|paw prints|topeka bindery|cengage|houghton|little, brown|bloomsbury|tor books|del rey|bantam|doubleday|knopf|vintage|puffin|ballantine|addison|o.reilly|dk publishing|national geographic|time-life|reader.s digest"

def fetch(limit=40, **kw):
    import re
    pubs = collections.defaultdict(lambda: {"n": 0, "latest": 0, "subj": set()})
    for s in SUBJECTS:
        for page in (1, 2):
            try:
                d = get("https://openlibrary.org/search.json", {"subject": s, "fields": "publisher,first_publish_year,publish_year", "limit": 500, "page": page},
                        ttl_h=24 * 7, delay=2.0, as_json=True, timeout=60)
            except Exception as e:
                print("  openlibrary", s, e); continue
            for doc in d.get("docs", []):
                yrs = doc.get("publish_year") or [doc.get("first_publish_year") or 0]
                for p in (doc.get("publisher") or [])[:2]:
                    p = p.strip()
                    if len(p) < 3 or re.search(BIG, p, re.I) or AAA.search(p): continue
                    x = pubs[p]; x["n"] += 1; x["latest"] = max(x["latest"], max(yrs)); x["subj"].add(s)
    this = dt.date.today().year
    out = []
    for p, x in sorted(pubs.items(), key=lambda kv: -kv[1]["n"]):
        if x["n"] < 8: continue
        gap = this - x["latest"] if x["latest"] else None
        out.append(Record(company=p, platform="openlibrary", signal_type="dormant" if (gap or 0) >= 2 else "richness",
            segment="non-game", industry="publishing", data_type="books_comics",
            url="https://openlibrary.org/search?publisher=" + p.replace(" ", "+"),
            signal_detail=f"{x['n']} titles in sampled subjects ({', '.join(sorted(x['subj']))}); latest title year {x['latest'] or '?'}",
            source="openlibrary", metrics={"items": x["n"], "years_dormant": gap}))
        if len(out) >= limit: break
    return out
