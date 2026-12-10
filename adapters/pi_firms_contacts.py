"""Decision-maker pick + on-domain email find/verify for PI firms.
 - DM: titled candidates from the site (owner/founder/managing partner) -> otherwise Jev 'choice' among candidates
   (Super Lawyers names, site names, name inferred from the firm name).  Jev key: /home/box/.secrets/typesafe.key (never printed).
 - Email: (1) published on the firm's own domain and matching the DM, (2) MoltSets (capped), (3) pattern guesses.
   Every candidate is verified through VeriMailX (key /home/box/.secrets/verimailx.key, never printed); emails off the firm's domain are never used.
Nothing is sent to anyone. VeriMailX is a validation API call (no mail is delivered)."""
import json, os, re, subprocess, threading, time, sys
import requests
OUT = os.environ.get("PI_OUT", "/workspace/pipeline/pi-firms")
SEC = "/home/box/.secrets/"
def _key(n):
    try: return open(SEC + n).read().strip()
    except Exception: return ""
_lock = threading.Lock()

# ---------- ledgers ----------
LEDGER_F = os.path.join(OUT, "out/credit_ledger.json")
def ledger():
    return json.load(open(LEDGER_F)) if os.path.exists(LEDGER_F) else {"jev_calls": 0, "jev_in": 0, "jev_out": 0, "vmx_calls": 0, "vmx_cached": 0, "moltsets_calls": 0, "moltsets_hits": 0, "moltsets_tokens_left": None, "treg_calls": 14, "treg_usd": 0.0032}
def led_add(**kw):
    with _lock:
        l = ledger()
        for k, v in kw.items():
            if k.endswith("_set"): l[k[:-4]] = v
            else: l[k] = (l.get(k) or 0) + v
        os.makedirs(os.path.dirname(LEDGER_F), exist_ok=True); json.dump(l, open(LEDGER_F, "w"))

# ---------- Jev ----------
JEV_URL = "https://api.typesafe.ai/v1/systemone"
def jev(state, questions, retries=4):
    k = _key("typesafe.key")
    for i in range(retries):
        try: r = requests.post(JEV_URL, headers={"Authorization": "Bearer " + k}, json={"model": "jev-preview", "state": state, "questions": questions}, timeout=60)
        except Exception: time.sleep(2 * (i + 1)); continue
        if r.status_code in (429, 529): time.sleep(2 ** i); continue
        if r.status_code != 200: return {"error": r.status_code}
        j = r.json(); u = j.get("usage") or {}
        led_add(jev_calls=1, jev_in=u.get("input_tokens", 0), jev_out=u.get("output_tokens", 0))
        return j
    return {"error": "retries"}

NAME_FROM_FIRM = [
    re.compile(r"^(?:(?i:the\s+)?)(?i:law\s+offices?\s+of)\s+([A-Z][\w'’.\-]+(?:\s+[A-Z][\w'’.\-]*){1,3}?)(?:,|\s+(?:P\.?C\.?|PLLC|LLC|P\.?A\.?|APC|PLC|APLC|LLP|Attorney|Esq|&|and)\b|$)"),
    re.compile(r"^([A-Z][\w'’.\-]+(?:\s+[A-Z][\w'’.\-]*){1,2}?),?\s+(?:Esq\.?|Attorney at Law|P\.?C\.?|PLLC|LLC|P\.?A\.?|APC)\b"),
    re.compile(r"^(?!The\b)([A-Z][\w'’.\-]+\s+(?:[A-Z]\.\s+)?[A-Z][\w'’.\-]+)\s+Law\b"),
]
BIZ = re.compile(r"\b(Law|Firm|Group|Office|Offices|Injury|Injuries|Accident|Legal|Attorneys?|Lawyers?|Associates|Partners|Trial|Justice|Rights|Advocates?|Counsel|Services|Center|Texas|Florida|California|Georgia|Houston|Dallas|Austin|Miami|Atlanta|Savannah|Orlando|Tampa|Jacksonville|Sacramento|Diego|Francisco|Angeles|Antonio|Morgan|Hurt|Wreck|Crash|Claims|Solutions|Firm's|Company|Inc|Corp|Bar|Co)\b", re.I)
def name_from_firm(firm):
    firm = (firm or "").strip()
    # whole firm name is a person (solo practitioner), e.g. "Ryan Ellsworth", "Sylvan S. Lang Jr."
    base = re.sub(r",?\s+(Esq\.?|Jr\.?|Sr\.?|III|II|IV|P\.?C\.?|PLLC|P\.?A\.?|APC|LLC|Attorney at Law)$", "", firm, flags=re.I).strip(" ,")
    base = re.sub(r",?\s+(Esq\.?|Jr\.?|Sr\.?|III|II|IV|P\.?C\.?|PLLC|P\.?A\.?|APC|LLC)$", "", base, flags=re.I).strip(" ,")
    ws = base.split()
    if 2 <= len(ws) <= 4 and not BIZ.search(base) and "&" not in base and all(re.fullmatch(r"[A-Z][a-zA-Z'’.\-]*", w) for w in ws) and len(ws[0].strip(".")) >= 2 and len(ws[-1]) >= 3:
        return base
    for rx in NAME_FROM_FIRM:
        m = rx.match(firm)
        if m:
            n = re.sub(r"\s+", " ", m.group(1)).strip(" ,")
            ws = n.split()
            if 2 <= len(ws) <= 4 and not re.search(r"\b(Law|Firm|Group|Injury|Accident|Texas|Florida|California|Georgia|Legal|Trial|Associates|Attorneys?)\b", n, re.I): return n
    return ""

def _domain_has_name(domain, name):
    d = re.sub(r"[^a-z]", "", (domain or "").split(".")[0].lower()); ws = [re.sub(r"[^a-z]", "", w.lower()) for w in (name or "").split()]
    if not d or not ws: return False
    last = ws[-1]
    return (len(last) >= 4 and last in d) or (len(ws[0]) >= 4 and ws[0] in d)
def _named_in_firm(firm, name):
    """True when the person's name is part of a firm name that is not the bare name ('Law Office of X', 'X Law Firm', 'X, P.C.')."""
    f = (firm or "").strip(); n = name.split(" Jr")[0].strip()
    return bool(f) and f.lower() != n.lower() and n.split()[0].lower() in f.lower() and n.split()[-1].lower().rstrip(".") in f.lower()

def pick_dm(f, a):
    """Returns dict(name,title,source,confidence). Calls Jev only when no owner-level title is present."""
    cands = list(a.get("dm_candidates") or [])
    best = [c for c in cands if _ts(c["title"]) >= 8]
    if best:
        b = sorted(best, key=lambda c: -c["score"])[0]
        return dict(name=b["name"], title=_norm_title(b["title"]), source="site:" + b["how"], confidence="high")
    fn0 = name_from_firm(f.get("firm_name"))
    solo = bool(fn0) and _domain_has_name(f.get("domain"), fn0)
    if fn0 and (solo or _named_in_firm(f.get("firm_name"), fn0)):
        # firm is named after this person (or the domain carries their name) and no explicit owner title was found on site
        return dict(name=fn0, title="Founding attorney (inferred from firm name)", source="firm_name", confidence="medium")
    pool = []; seen = set()
    def add(name, title, ctx, src):
        k = name.lower()
        if k in seen: return
        seen.add(k); pool.append(dict(name=name, title=title, ctx=ctx, src=src))
    if fn0: add(fn0, "listed under this firm name (directory)", f"Directory lists the firm as: {f.get('firm_name')}", "directory_listing")
    for c in cands[:5]: add(c["name"], c["title"], c.get("ctx", ""), "site")
    for at in (f.get("attorneys") or [])[:4]: add(at["name"], "Super Lawyers listee", f"Listed on Super Lawyers with {f.get('firm_name')}", "superlawyers")
    if not pool: return dict(name="", title="", source="", confidence="")
    if len(pool) == 1:
        p = pool[0]
        t = _norm_title(p["title"]) or "Attorney (listed)"
        return dict(name=p["name"], title=t, source=p["src"], confidence="low")
    pool = pool[:6]
    crit = {f"c{i+1}": f"{p['name']} - {p['title'] or 'attorney'}. Context: {p['ctx'][:220]}" for i, p in enumerate(pool)}
    crit["none"] = "None of these people is clearly the owner, founder or managing partner"
    state = f"Law firm '{f.get('firm_name')}' ({f.get('city')}, {f.get('state')}), site {f.get('domain')}. Candidate people found on its website and directories."
    r = jev(state, {"dm": {"type": "choice", "instructions": "Which person is most likely the owner, founding partner or managing partner (the decision-maker) of this personal injury law firm? Prefer explicit titles such as founder, managing partner, owner; a name in the firm name usually indicates the founder.", "criteria": crit}})
    try: ch = r["answers"]["dm"]["choice"]
    except Exception: ch = None
    if ch and ch.startswith("c"):
        p = pool[int(ch[1:]) - 1]
        t = _norm_title(p["title"]) or "Attorney (likely owner; LLM-picked)"
        if p["src"] == "directory_listing": t = "Attorney listed under the firm (owner unconfirmed)"
        return dict(name=p["name"], title=t, source="jev:" + p["src"], confidence="medium" if p["src"] != "directory_listing" else "low")
    p = pool[0]
    return dict(name=p["name"], title=_norm_title(p["title"]) or "Attorney (listed; owner unconfirmed)", source=p["src"], confidence="low")

TITLE_RANK = [("founding partner", 10), ("founder", 10), ("managing partner", 10), ("name partner", 9), ("owner", 10), ("principal", 8), ("managing attorney", 8), ("senior partner", 8),
              ("founding attorney", 9), ("president", 8), ("ceo", 8), ("chief executive", 8)]
def _ts(t):
    t = (t or "").lower(); return max([s for k, s in TITLE_RANK if k in t] or [0])
def _norm_title(t):
    t = re.sub(r"\s+", " ", t or "").strip(" ,-–—|:")
    return t[:60]

# ---------- VeriMailX ----------
VMX_CACHE_F = os.path.join(OUT, "out/vmx_cache.json")
_vmx = json.load(open(VMX_CACHE_F)) if os.path.exists(VMX_CACHE_F) else {}
VMX_CAP = int(os.environ.get("VMX_CAP", "3500"))
def vmx_call(e):
    k = _key("verimailx.key")
    for _ in range(3):
        try:
            r = requests.post("https://api.verimailx.com/validate", headers={"X-API-Key": k}, json={"email": e}, timeout=90)
            if r.status_code == 200: j = r.json(); j["_http"] = "200"; return j
            if r.status_code == 429: time.sleep(5); continue
            return {"_http": str(r.status_code)}
        except Exception: time.sleep(2)
    return {"_http": "000"}
def vmx_status(j):
    res, reason = j.get("result"), j.get("reason")
    if j.get("_http") != "200" or not res: return "unknown"
    if res == "valid" and reason == "catch_all_verified": return "catch-all"
    if res == "risky" and reason == "catch_all_domain": return "catch-all"
    if res == "valid": return "valid"
    if res == "invalid": return "invalid"
    return "unknown"
def verify(e):
    e = e.lower()
    with _lock:
        c = _vmx.get(e)
    if c and c.get("_http") == "200":
        led_add(vmx_cached=1); return vmx_status(c)
    if ledger().get("vmx_calls", 0) >= VMX_CAP: return "unchecked"
    j = vmx_call(e); led_add(vmx_calls=1)
    with _lock:
        _vmx[e] = j
        if len(_vmx) % 25 == 0: json.dump(_vmx, open(VMX_CACHE_F, "w"))
    return vmx_status(j)
def vmx_save():
    with _lock: json.dump(_vmx, open(VMX_CACHE_F, "w"))

# ---------- MoltSets ----------
MS_CAP = int(os.environ.get("MS_CAP", "150"))
def moltsets(name, domain):
    if ledger().get("moltsets_calls", 0) >= MS_CAP: return ""
    k = _key("moltsets.key")
    try:
        r = requests.post("https://api.moltsets.com/api/v1/tools/search_business_email_by_name", headers={"Authorization": "Bearer " + k}, json={"name": name, "company": domain}, timeout=60)
        j = r.json()
    except Exception: return ""
    led_add(moltsets_calls=1)
    left = (j.get("metadata") or {}).get("tokens_remaining")
    if left is not None: led_add(moltsets_tokens_left_set=left)
    e = ((j.get("results") or {}).get("email") or "").lower()
    if e: led_add(moltsets_hits=1)
    return e

# ---------- patterns ----------
def split_name(n):
    n = re.sub(r"[^A-Za-z' \-]", " ", n or ""); ws = [w for w in n.split() if w]
    ws = [w for w in ws if w.lower() not in ("jr", "sr", "iii", "ii", "iv", "esq")]
    if len(ws) < 2: return "", ""
    return re.sub(r"[^a-z]", "", ws[0].lower()), re.sub(r"[^a-z]", "", ws[-1].lower())
def patterns(first, last):
    return [f"{first}.{last}", f"{first}", f"{first[0]}{last}", f"{first}{last}", f"{first[0]}.{last}", f"{first}{last[0]}", f"{last}", f"{first}_{last}"]
def infer_pattern(published, attorneys):
    """From published personal emails on-domain, infer local-part style using known attorney names."""
    for e in published:
        lp = e.split("@")[0]
        for nm in attorneys:
            fi, la = split_name(nm)
            if not fi: continue
            for i, p in enumerate(patterns(fi, la)):
                if lp == p: return i
    return None

def find_email(f, a, dm, allow_moltsets=False):
    dom = f["domain"]; first, last = split_name(dm["name"])
    out = dict(email="", email_status="", email_source="", email_note="")
    pub = a.get("emails_published") or []
    # 1. published, matching the person
    if first:
        for e in pub:
            lp = e.split("@")[0]
            if lp in patterns(first, last) or (last and last in lp and len(last) > 3 and lp not in ("info",)):
                st = verify(e)
                if st != "unchecked": return dict(email=e, email_status=st, email_source="published_on_site", email_note="")
    if not first: 
        out["email_note"] = "no named decision-maker"; return out
    cand = []
    pi = infer_pattern([e for e in pub if e.split("@")[0] not in ("info", "contact", "office")], [dm["name"]] + [c["name"] for c in (a.get("dm_candidates") or [])])
    order = patterns(first, last)
    if pi is not None: order = [order[pi]] + [p for i, p in enumerate(order) if i != pi]
    # 2. MoltSets (top-fit only)
    if allow_moltsets:
        e = moltsets(dm["name"], dom)
        if e and e.split("@")[1] == dom or (e and e.endswith("." + dom)):
            st = verify(e)
            if st in ("valid", "catch-all"): return dict(email=e, email_status=st, email_source="moltsets", email_note="")
    # 3. pattern guesses, verified (max 4 checks; stop at first valid / catch-all)
    tried = 0
    for p in order:
        e = f"{p}@{dom}"; st = verify(e); tried += 1
        if st == "unchecked": out["email_note"] = "VeriMailX cap reached"; break
        if st in ("valid", "catch-all"):
            return dict(email=e, email_status=st, email_source="pattern_guess" + ("(site pattern)" if pi is not None and p == order[0] else ""), email_note="")
        if tried >= 4: break
    # nothing valid: record best guess as invalid/unknown? leave blank, keep note
    out["email_note"] = f"{tried} pattern guesses checked, none deliverable"
    return out
