"""Google Play: search pages -> app detail pages (developer name, contact email shown on the listing, downloads,
last update) -> grouped by developer. Polite: cached, 2.5 s between pages."""
import collections, re, html as H
import re
from common import Record, get, domain, country_from_domain, years_since, AAA
BIGTECH = re.compile(r"google|samsung|duolingo|meta platforms|facebook|amazon|apple|adobe|spotify|netflix|tiktok|bytedance|"
                     r"huawei|xiaomi|alibaba|baidu|yahoo|linkedin|snap inc|pinterest|uber|paypal|disney|peloton|garmin|fitbit", re.I)
import datetime as dt
NAME = "google_play"
TERMS = ["word game", "solitaire", "bible", "weather", "flashlight", "calculator", "dictionary", "pdf scanner", "invoice", "crm", "pharmacy", "nursing", "trucking", "construction", "school", "math", "music lessons", "radio", "puzzle game", "kids education", "fitness", "recipes", "language learning", "medical", "field service app",
         "inventory management", "logistics driver", "legal", "real estate", "survey"]
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

def _detail(app_id):
    t = get("https://play.google.com/store/apps/details", {"id": app_id, "hl": "en", "gl": "us"}, ttl_h=24 * 7, delay=2.5)
    dev = re.search(r'href="/store/apps/(?:dev|developer)\?id=([^"&]+)"[^>]*>(?:<[^>]+>)*([^<]+)<', t)
    upd = re.search(r"Updated on\s*</div>\s*<div[^>]*>([A-Z][a-z]{2} \d{1,2}, \d{4})", t) or re.search(r"([A-Z][a-z]{2} \d{1,2}, \d{4})", t[t.find("Updated on"):t.find("Updated on") + 400] if "Updated on" in t else "")
    dl = re.findall(r'"(\d{1,3}(?:,\d{3})*\+)"', t)
    emails = [e for e in dict.fromkeys(EMAIL.findall(t)) if not e.endswith(("google.com", "gstatic.com", "example.com"))]
    site = re.search(r'href="(https?://[^"]+)"[^>]*>(?:<[^>]+>)*\s*(?:Website|Visit website)', t)
    title = H.unescape((re.search(r"<title[^>]*>(.*?)</title>", t) or [None, ""])[1]).replace(" - Apps on Google Play", "")
    return {"dev_id": dev.group(1) if dev else "", "dev": H.unescape(dev.group(2)).strip() if dev else "", "updated": upd.group(1) if upd else "",
            "downloads": int(dl[0].replace(",", "").rstrip("+")) if dl else 0, "emails": emails[:3], "site": site.group(1) if site else "", "title": title}

def fetch(limit=40, max_apps=None, **kw):
    max_apps = max_apps or max(60, limit * 2)
    ids = []
    for term in TERMS:
        try: t = get("https://play.google.com/store/search", {"q": term, "c": "apps", "hl": "en", "gl": "us"}, ttl_h=72, delay=2.5)
        except Exception as e: print("  play search", term, e); continue
        ids += [i for i in dict.fromkeys(re.findall(r"/store/apps/details\?id=([\w.]+)", t)) if i not in ids][:30]
    devs = collections.defaultdict(lambda: {"apps": [], "downloads": 0, "emails": set(), "site": "", "updated": [], "id": ""})
    for app_id in ids[:max_apps]:
        try: d = _detail(app_id)
        except Exception as e: print("  play detail", app_id, e); continue
        if not d["dev"] or AAA.search(d["dev"]) or BIGTECH.search(d["dev"]): continue
        x = devs[d["dev"]]; x["apps"].append(d["title"][:40]); x["downloads"] += d["downloads"]; x["emails"].update(d["emails"])
        x["site"] = x["site"] or d["site"]; x["id"] = d["dev_id"]
        if d["updated"]:
            try: x["updated"].append(dt.datetime.strptime(d["updated"], "%b %d, %Y"))
            except Exception: pass
    out = []
    for name, x in sorted(devs.items(), key=lambda kv: (not (kv[1]["updated"] and (dt.datetime.now() - max(kv[1]["updated"])).days > 730), -kv[1]["downloads"]))[:limit]:
        newest = max(x["updated"]) if x["updated"] else None
        yrs = round((dt.datetime.now() - newest).days / 365.25, 2) if newest else None
        dom = domain(x["site"])
        own = [e for e in x["emails"] if dom and e.split("@")[-1].endswith(dom)] or sorted(x["emails"])
        out.append(Record(company=name, platform="google_play", signal_type="dormant" if (yrs or 0) >= 2 else "richness",
            segment="non-game", industry="mobile apps", data_type="mobile_app", website=x["site"], country=country_from_domain(dom),
            contact_emails="; ".join(own[:2]), listing_title=(x["apps"] or [""])[0], url=f"https://play.google.com/store/apps/dev?id={x['id']}" if x["id"].isdigit() else f"https://play.google.com/store/apps/developer?id={x['id']}",
            signal_detail=f"{len(x['apps'])} sampled apps ({', '.join(x['apps'][:3])}), {x['downloads']:,}+ downloads; last update {newest.date() if newest else '?'}; listing contact email captured",
            source="play html", metrics={"items": len(x["apps"]), "downloads": x["downloads"], "years_dormant": yrs}))
    return out
