"""Merge directory harvests (FindLaw, Super Lawyers, Google Maps/Treg) into one deduped firm table keyed on root domain.
Firms with no usable website are kept (flagged no_site) and keyed on normalised name + phone/city.
Writes out/firms_dedup.json. LIST ONLY."""
import json, os, re, sys, glob
sys.path.insert(0, os.path.dirname(__file__))
from pi_firms import root_domain, OUT
NOT_FIRM_SITES = ("facebook.com", "instagram.com", "linkedin.com", "yelp.com", "avvo.com", "justia.com", "findlaw.com", "martindale.com", "superlawyers.com",
                  "lawyers.com", "google.com", "youtube.com", "x.com", "twitter.com", "linktr.ee", "yellowpages.com", "bbb.org", "mapquest.com", "nolo.com",
                  "tiktok.com", "business.site", "sites.google.com", "lawyer.com", "lawinfo.com", "bing.com", "wikipedia.org", "calbar.ca.gov", "texasbar.com",
                  "floridabar.org", "gabar.org", "lawyers.findlaw.com", "legalmatch.com", "expertise.com", "birdeye.com", "mylegalpage.com")
STATE_ABBR = {"texas": "TX", "florida": "FL", "california": "CA", "georgia": "GA", "tx": "TX", "fl": "FL", "ca": "CA", "ga": "GA"}

def norm_name(n):
    n = (n or "").lower().replace("&", " and ")
    n = re.sub(r"\b(the|law offices?|law office of|law firm|attorneys?( at law)?|llp|pllc|llc|p\.?c\.?|p\.?a\.?|injury|lawyers?|group|and associates|associates)\b", " ", n)
    return re.sub(r"[^a-z0-9]+", " ", n).strip()

def digits(p): 
    d = re.sub(r"\D", "", p or ""); return d[-10:] if len(d) >= 10 else ""

def clean_site(w):
    w = (w or "").strip()
    if not w: return "", ""
    if not w.startswith("http"): w = "http://" + w
    d = root_domain(w)
    if not d or any(d == x or d.endswith("." + x) for x in NOT_FIRM_SITES): return "", ""
    from urllib.parse import urlparse
    pr = urlparse(w)
    return d, f"{pr.scheme}://{pr.netloc}/"

def load(p):
    return [json.loads(l) for l in open(p)] if os.path.exists(p) else []

def city_of(addr):
    m = re.search(r",\s*([A-Za-z .'\-]+),\s*[A-Z]{2}\s+\d{5}", addr or "")
    return m.group(1).strip() if m else ""

def build():
    firms = {}; by_phone = {}; by_name = {}
    def get(key, init):
        if key not in firms: firms[key] = init
        return firms[key]
    def add(r, src):
        d, site = clean_site(r.get("website"))
        ph = digits(r.get("phone")); nn = norm_name(r.get("firm_name"))
        st = STATE_ABBR.get((r.get("state") or "").lower(), "")
        key = d or (by_phone.get(ph) if ph else None) or by_name.get((nn, st))
        if not key:
            key = "nosite:" + (ph or f"{nn}|{st}")
        f = get(key, dict(key=key, domain=d, website=site, firm_name=r.get("firm_name"), state=st, city="", phone="", address="", sources=[], offices=0,
                          directory_rating=None, directory_reviews=None, google_rating=None, google_reviews=None, google_place_id="", google_24h=False,
                          super_lawyers=0, years_exp=None, sponsored=False, free_consult=False, attorneys=[], profile_urls={}, states_seen=[]))
        if d and not f["domain"]: f["domain"], f["website"] = d, site
        if src not in f["sources"]: f["sources"].append(src)
        if ph: by_phone.setdefault(ph, key)
        by_name.setdefault((nn, st), key)
        if st and st not in f["states_seen"]: f["states_seen"].append(st)
        if not f["state"] and st: f["state"] = st
        if r.get("phone") and not f["phone"]: f["phone"] = r["phone"]
        addr = r.get("address") or ""
        if addr and not f["address"]: f["address"] = addr
        c = r.get("city") or city_of(addr)
        if c and not f["city"]: f["city"] = c
        if r.get("profile_url"): f["profile_urls"][src] = r["profile_url"]
        return f
    for r in [x for fp in sorted(glob.glob(os.path.join(OUT, "raw/findlaw*.jsonl"))) for x in load(fp)]:
        f = add(r, "findlaw")
        if r.get("reviews") is not None and (f["directory_reviews"] or 0) < r["reviews"]: f["directory_reviews"], f["directory_rating"] = r["reviews"], r.get("rating")
        f["super_lawyers"] = max(f["super_lawyers"], r.get("super_lawyers") or 0)
        f["years_exp"] = f["years_exp"] or r.get("years_exp")
        f["offices"] = max(f["offices"], 1 + (r.get("extra_offices") or 0))
        f["sponsored"] |= bool(r.get("sponsored")); f["free_consult"] |= bool(r.get("free_consult"))
    # Google Maps (Treg) rows
    for r in load(os.path.join(OUT, "raw/treg_maps.jsonl")):
        f = add(r, "google_maps")
        f["google_rating"], f["google_reviews"], f["google_place_id"] = r.get("rating"), r.get("reviews"), r.get("place_id")
        h = r.get("hours") or {}
        f["google_24h"] = bool(h) and all("24 hours" in str(v) for v in h.values())
        if r.get("city"): f["city"] = r["city"]
    # Super Lawyers: attach attorneys to firms by phone or normalised name
    sl = []; _seen_sl = set()
    for fp in sorted(glob.glob(os.path.join(OUT, "raw/superlawyers*.jsonl"))):
        for r in load(fp):
            if r["profile_url"] not in _seen_sl: _seen_sl.add(r["profile_url"]); sl.append(r)
    sl_info = {r["profile_url"]: r for r in load(os.path.join(OUT, "raw/sl_sites.jsonl"))}
    sl_sites = {u: r["website"] for u, r in sl_info.items() if r.get("website")}
    for r_ in load(os.path.join(OUT, "raw/sl_fl_sites.jsonl")):
        if r_.get("website") and r_["profile_url"] not in sl_sites: sl_sites[r_["profile_url"]] = r_["website"]
    for r in sl:   # fill in firm name / phone read from the attorney's profile when the listing card had none
        i = sl_info.get(r["profile_url"])
        if i:
            if not r.get("firm_name") and i.get("firm_name"): r["firm_name"] = i["firm_name"]
            if not r.get("phone") and i.get("phone"): r["phone"] = i["phone"]
    # profile -> website by firm key, so every attorney of the same firm inherits it
    site_by_firm = {}
    for r in sl:
        w = sl_sites.get(r["profile_url"])
        if w: site_by_firm[(norm_name(r.get("firm_name")), digits(r.get("phone")))] = w
    for r in sl: r["_w"] = sl_sites.get(r["profile_url"])
    for r in sl:
        ph = digits(r.get("phone")); nn = norm_name(r.get("firm_name"))
        st = STATE_ABBR.get(r.get("state", ""), "")
        key = by_phone.get(ph) if ph else None
        key = key or by_name.get((nn, st))
        w = r.get("_w") or site_by_firm.get((nn, ph))
        if w and not (key and key in firms and firms[key]["domain"]):
            d2, _ = clean_site(w)
            if d2 and d2 in firms: key = d2
        if key and key in firms:
            f = firms[key]
            if "superlawyers" not in f["sources"]: f["sources"].append("superlawyers")
            f["attorneys"].append({"name": r["attorney"], "rising_star": r.get("rising_star"), "url": r["profile_url"]})
        else:
            f = add(dict(firm_name=r.get("firm_name") or r["attorney"] + " (firm unknown)", website=w or "", phone=r.get("phone"), state=r.get("state"), city=r.get("city", "").replace("-", " ").title(), profile_url=r["profile_url"]), "superlawyers")
            f["attorneys"].append({"name": r["attorney"], "rising_star": r.get("rising_star"), "url": r["profile_url"]})
    out = list(firms.values())
    for f in out:
        f["no_site"] = not f["domain"]
        # priority for audit ordering: reviews and sponsored/featured
        rv = max(f["google_reviews"] or 0, f["directory_reviews"] or 0)
        f["priority"] = rv + 50 * f["super_lawyers"] + (200 if f["sponsored"] else 0) + 10 * f["offices"]
        # dedupe attorneys by name
        seen = set(); aa = []
        for a in f["attorneys"]:
            if a["name"].lower() not in seen: seen.add(a["name"].lower()); aa.append(a)
        f["attorneys"] = aa
    os.makedirs(os.path.join(OUT, "out"), exist_ok=True)
    json.dump(out, open(os.path.join(OUT, "out/firms_dedup.json"), "w"))
    return out
if __name__ == "__main__":
    o = build(); import collections
    print(len(o), "firms;", sum(f["no_site"] for f in o), "no site;", collections.Counter(f["state"] for f in o))
