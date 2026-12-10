"""DeepScrape self-healing extraction client with an ON-DISK selector cache (selectors/<page_type>.json).
The LLM (free NVIDIA NIM gemma-3-12b by default) is called only when no cached selector exists or the cached one
returns nothing (page redesign / delisting -> also a change signal). Start the server with ./run_deepscrape.sh."""
import json, os, requests
HERE = os.path.dirname(os.path.abspath(__file__))
SEL = os.path.join(HERE, "selectors"); os.makedirs(SEL, exist_ok=True)
BASE = os.environ.get("DEEPSCRAPE_URL", "http://127.0.0.1:3000")
TOKF = "/home/box/.secrets/deepscrape-local.token"

def available():
    try: return requests.get(BASE + "/health", timeout=3).ok and os.path.exists(TOKF)
    except Exception: return False

def extract(url, page_type, fields, timeout=300):
    """Returns (records, meta). meta['healed'] True means selectors were (re)derived by the LLM."""
    p = os.path.join(SEL, page_type + ".json")
    body = {"url": url, "fields": fields}
    if os.path.exists(p): body["cssSchema"] = json.load(open(p))
    tok = open(TOKF).read().strip()
    r = requests.post(BASE + "/api/extract-auto", headers={"X-API-Key": tok}, json=body, timeout=timeout).json()
    meta = r.get("meta", {}) or {}
    if r.get("success") and meta.get("schema"):
        json.dump(meta["schema"], open(p, "w"), indent=1)
    return r.get("data", []), {k: meta.get(k) for k in ("source", "healed", "healthy", "recordCount")} | {"error": r.get("error")}

if __name__ == "__main__":
    import sys, time
    t = time.time()
    recs, meta = extract(sys.argv[1], sys.argv[2], [{"name": "title", "description": "game title"},
        {"name": "author", "description": "developer / author name"}, {"name": "author_url", "description": "href of the author link"}])
    print(round(time.time() - t, 1), "s", meta, len(recs), recs[:3])
