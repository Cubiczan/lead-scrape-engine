"""Pipeline driver:  python3 adapters/pi_firms_run.py build|contacts|export
 build     merge directory harvests -> out/firms_dedup.json
 contacts  fit score -> decision-maker pick -> on-domain email find + VeriMailX verify (best-fit firms first); checkpoints every 100 firms
 export    writes pi_firms_pilot.csv + per-state CSVs
LIST AND AUDIT ONLY."""
import csv, json, os, re, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(__file__))
import pi_firms_build as B, pi_firms_contacts as C, pi_firms_score as S
OUT = B.OUT

def load_audit():
    a = {}
    p = os.path.join(OUT, "raw/audit.jsonl")
    if os.path.exists(p):
        for l in open(p):
            try: r = json.loads(l); a[r["domain"]] = r
            except Exception: pass
    return a

def contacts(threads=8, email_threads=12, moltsets_top=150):
    firms = json.load(open(os.path.join(OUT, "out/firms_dedup.json"))); aud = load_audit()
    for f in firms:
        a = aud.get(f["domain"], {}) if f["domain"] else {}
        f["fit_score"], f["fit_why"], f["fit_parts"] = S.score(f, a)
    firms.sort(key=lambda f: -f["fit_score"])
    lock = threading.Lock()
    def load_jsonl(path):
        d = {}
        if os.path.exists(path):
            for l in open(path):
                try: r = json.loads(l); d[r["key"]] = r
                except Exception: pass
        return d
    # ---- phase 1: decision-maker for every firm (Jev only when no owner-level title and no named firm) ----
    dmf = os.path.join(OUT, "raw/dm.jsonl"); dms = load_jsonl(dmf)
    todo = [f for f in firms if f["key"] not in dms]
    print(f"[contacts] phase1 DM: {len(todo)} to do ({len(dms)} done)", flush=True)
    fo = open(dmf, "a"); n = [0]
    def w1(f):
        a = aud.get(f["domain"], {}) if f["domain"] else {}
        try: dm = C.pick_dm(f, a)
        except Exception as e: dm = dict(name="", title="", source="error:" + str(e)[:50], confidence="")
        with lock:
            r = dict(key=f["key"], dm=dm); dms[f["key"]] = r; fo.write(json.dumps(r) + "\n"); fo.flush(); n[0] += 1
            if n[0] % 200 == 0: print(f"[contacts] DM {n[0]}/{len(todo)} jev={C.ledger().get('jev_calls')}", flush=True)
    with ThreadPoolExecutor(threads) as ex: list(ex.map(w1, todo))
    fo.close()
    # ---- phase 2: emails, medium/high-confidence DMs first (by fit_score), then low-confidence ----
    cf = os.path.join(OUT, "raw/contacts.jsonl"); done = load_jsonl(cf)
    elig = [f for f in firms if f["domain"] and aud.get(f["domain"], {}).get("fetch_status") == 200 and dms[f["key"]]["dm"].get("name")]
    rank = lambda f: (0 if dms[f["key"]]["dm"].get("confidence") in ("high", "medium") else 1)
    elig.sort(key=lambda f: (rank(f), -f["fit_score"]))
    ms_keys = set(f["key"] for f in elig[:moltsets_top])
    todo2 = [f for f in elig if f["key"] not in done]
    print(f"[contacts] phase2 emails: {len(todo2)} to do ({len(done)} done) of {len(elig)} eligible", flush=True)
    fo = open(cf, "a"); n = [0]
    def w2(f):
        a = aud.get(f["domain"], {}); dm = dms[f["key"]]["dm"]
        try: em = C.find_email(f, a, dm, allow_moltsets=(f["key"] in ms_keys))
        except Exception as e: em = dict(email="", email_status="", email_source="", email_note="error " + str(e)[:60])
        with lock:
            fo.write(json.dumps(dict(key=f["key"], **em)) + "\n"); fo.flush(); n[0] += 1
            if n[0] % 100 == 0: C.vmx_save(); print(f"[contacts] emails {n[0]}/{len(todo2)} ledger={C.ledger()}", flush=True)
    with ThreadPoolExecutor(email_threads) as ex: list(ex.map(w2, todo2))
    fo.close(); C.vmx_save(); print("[contacts] DONE", C.ledger(), flush=True)

COLS = ["firm_name", "domain", "website", "state", "city", "phone", "address", "google_rating", "review_count", "review_source", "google_review_count", "directory_rating", "directory_review_count",
        "site_schema_rating", "site_schema_review_count", "sources", "decision_maker_name", "decision_maker_title", "dm_source", "dm_confidence", "listed_attorney", "email", "email_status", "email_source", "email_note",
        "intake_channels", "live_chat", "chat_vendor", "intake_crm", "form_builder", "form_fields_max", "call_tracking", "booking_tool", "after_hours_247_claim", "google_24h_hours", "sms_text_us",
        "google_ads_tag", "meta_pixel", "bing_uet", "google_screened_lsa", "ads_agency_platform", "spanish_site", "site_platform", "pi_focus", "offices", "super_lawyers_listees", "years_experience",
        "no_site", "site_fetch_status", "published_emails_on_domain", "fit_score", "fit_rationale", "findlaw_url", "google_maps_place_id"]

BAD_DM = re.compile(r"\b(LLP|LLC|PLLC|P\.?C|Inc|Shareholder|Partners?)\b|\bLaw (Firm|Group|Office)\b", re.I)
def yn(v): return "yes" if v else "no"
def row(f, a, c):
    ok = a.get("fetch_status") == 200
    chan = []
    if ok:
        if a.get("has_form"): chan.append("form")
        if a.get("chat_vendor") or a.get("live_chat_text"): chan.append("live chat")
        if a.get("sms_text_us"): chan.append("sms/text-us")
        if a.get("after_hours_247") or f.get("google_24h"): chan.append("after-hours/24-7")
        if a.get("call_tracking"): chan.append("call tracking")
        if a.get("booking"): chan.append("booking")
    g, gr = f.get("google_reviews"), f.get("google_rating")
    if g: rc, rs = g, "google_maps"
    elif a.get("schema_reviews"): rc, rs = a["schema_reviews"], "site_schema"
    elif f.get("directory_reviews"): rc, rs = f["directory_reviews"], "findlaw"
    else: rc, rs = "", ""
    dm = c.get("dm") or {}
    j = lambda x: ";".join(x or [])
    return {
        "firm_name": f["firm_name"], "domain": f["domain"], "website": f["website"], "state": f["state"], "city": f["city"], "phone": f["phone"], "address": f["address"],
        "google_rating": gr if gr is not None else "", "review_count": rc, "review_source": rs, "google_review_count": g or "",
        "directory_rating": f.get("directory_rating") or "", "directory_review_count": f.get("directory_reviews") or "",
        "site_schema_rating": a.get("schema_rating") or "", "site_schema_review_count": a.get("schema_reviews") or "",
        "sources": ";".join(f["sources"]), "listed_attorney": "; ".join(a_["name"] for a_ in (f.get("attorneys") or [])[:4]) if not dm.get("name") or BAD_DM.search(dm.get("name")) else "",
        "decision_maker_name": "" if BAD_DM.search(dm.get("name", "") or "x") else dm.get("name", ""), "decision_maker_title": dm.get("title", ""), "dm_source": dm.get("source", ""), "dm_confidence": dm.get("confidence", ""),
        "email": c.get("email", ""), "email_status": c.get("email_status", ""), "email_source": c.get("email_source", ""), "email_note": c.get("email_note", ""),
        "intake_channels": ";".join(chan) if ok else "", "live_chat": (yn(a.get("chat_vendor") or a.get("live_chat_text")) if ok else ""),
        "chat_vendor": j(a.get("chat_vendor")), "intake_crm": j(a.get("intake_crm")), "form_builder": j(a.get("form_builder")), "form_fields_max": a.get("form_fields_max", "") if ok else "",
        "call_tracking": j(a.get("call_tracking")), "booking_tool": j(a.get("booking")), "after_hours_247_claim": yn(a.get("after_hours_247")) if ok else "", "google_24h_hours": yn(f.get("google_24h")) if f.get("google_place_id") else "",
        "sms_text_us": yn(a.get("sms_text_us")) if ok else "", "google_ads_tag": yn(a.get("google_ads_tag")) if ok else "", "meta_pixel": yn(a.get("meta_pixel")) if ok else "", "bing_uet": yn(a.get("bing_uet")) if ok else "",
        "google_screened_lsa": yn(a.get("lsa_google_screened")) if ok else "", "ads_agency_platform": j(a.get("agency")), "spanish_site": yn(a.get("spanish_site")) if ok else "", "site_platform": j(a.get("platform")),
        "pi_focus": ("primary" if (a.get("pi_in_title") or (a.get("pi_mentions") or 0) >= 2) else "unclear") if ok else "", "offices": f.get("offices") or "", "super_lawyers_listees": len(f.get("attorneys") or []) or "",
        "years_experience": f.get("years_exp") or "", "no_site": yn(f["no_site"]), "site_fetch_status": a.get("fetch_status", "") if f["domain"] else "no_site",
        "published_emails_on_domain": ";".join(a.get("emails_published") or [])[:200], "fit_score": f["fit_score"], "fit_rationale": " | ".join(f["fit_why"]),
        "findlaw_url": (f.get("profile_urls") or {}).get("findlaw", ""), "google_maps_place_id": f.get("google_place_id", "")}

def export():
    firms = json.load(open(os.path.join(OUT, "out/firms_dedup.json"))); aud = load_audit(); con = {}
    for fn_ in ("raw/dm.jsonl", "raw/contacts.jsonl"):
        cf = os.path.join(OUT, fn_)
        if os.path.exists(cf):
            for l in open(cf):
                try: r = json.loads(l); con.setdefault(r["key"], {}).update(r)
                except Exception: pass
    rows = []
    for f in firms:
        a = aud.get(f["domain"], {}) if f["domain"] else {}
        f["fit_score"], f["fit_why"], f["fit_parts"] = S.score(f, a)
        rows.append(row(f, a, con.get(f["key"], {})))
    rows.sort(key=lambda r: (-r["fit_score"], r["firm_name"]))
    def wr(path, rs):
        with open(path, "w", newline="") as fo:
            w = csv.DictWriter(fo, fieldnames=COLS); w.writeheader(); w.writerows(rs)
    wr(os.path.join(OUT, "pi_firms_pilot.csv"), rows)
    for st in ("TX", "FL", "CA", "GA"): wr(os.path.join(OUT, f"pi_firms_{st}.csv"), [r for r in rows if r["state"] == st])
    print("exported", len(rows), "firms")
    return rows

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "export"
    if cmd == "build": B.build()
    elif cmd == "contacts": contacts()
    elif cmd == "export": export()
