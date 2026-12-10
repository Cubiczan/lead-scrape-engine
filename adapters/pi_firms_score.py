"""fit_score (0-100) for the PI lead follow-up product. Formula documented in /workspace/pipeline/pi-firms/methodology.md.
A = demand/volume (30), B = paid-ad signals (25), C = follow-up gaps our product fills (35), D = size (10)."""
import math

def effective_reviews(f):
    g = f.get("google_reviews")
    if g: return g, "google"
    d = f.get("directory_reviews")
    if d: return d * 3, "directory(x3)"   # FindLaw/directory counts run ~3x lower than Google's for the same firm
    return 0, "none"

def score(f, a):
    """f: merged firm dict; a: audit dict (may be empty). Returns (score, rationale list, parts)."""
    why = []; parts = {}
    rv, rsrc = effective_reviews(f)
    A = round(30 * min(1.0, math.log10(1 + rv) / math.log10(1 + 600))) if rv else 0
    parts["A_reviews"] = A
    if rv: why.append(f"{rv}{'' if rsrc=='google' else '~'} reviews ({rsrc})")
    # paid-ad signals
    B = 0; ads = []
    if a.get("google_ads_tag"): B += 10; ads.append("Google Ads tag")
    if a.get("meta_pixel"): B += 5; ads.append("Meta pixel")
    if a.get("lsa_google_screened"): B += 5; ads.append("Google Screened")
    if a.get("call_tracking"): B += 3; ads.append("call tracking")
    if a.get("bing_uet"): B += 1; ads.append("Bing UET")
    if a.get("tiktok_pixel") or a.get("linkedin_insight"): B += 1; ads.append("other pixel")
    if a.get("agency"): B += 3; ads.append("legal-marketing agency site")
    if f.get("sponsored"): B += 3; ads.append("paid directory placement")
    B = min(25, B); parts["B_ads"] = B
    if ads: why.append("ads: " + ", ".join(ads))
    # gaps
    C = 0; gaps = []
    audited = a.get("fetch_status") == 200
    if audited:
        if not a.get("chat_vendor") and not a.get("live_chat_text"): C += 15; gaps.append("no live chat")
        elif not a.get("chat_vendor"): C += 6; gaps.append("chat not vendor-detected")
        if not a.get("after_hours_247") and not f.get("google_24h"): C += 8; gaps.append("no 24/7 claim")
        elif not a.get("after_hours_247"): C += 3
        if not a.get("sms_text_us"): C += 4; gaps.append("no text-us")
        ff = a.get("form_fields_max") or 0
        if not a.get("has_form"): C += 4; gaps.append("no web form")
        elif ff >= 7: C += 4; gaps.append(f"long form ({ff} fields)")
        elif ff >= 5: C += 2
        if not a.get("booking"): C += 2; gaps.append("no booking")
        if not a.get("intake_crm"): C += 2; gaps.append("no intake CRM detected")
    C = min(35, C); parts["C_gaps"] = C
    if gaps: why.append("gaps: " + ", ".join(gaps))
    # size / capacity to buy
    D = 0
    off = f.get("offices") or 0; sl = f.get("super_lawyers") or 0; ye = f.get("years_exp") or 0
    D += min(5, off); D += min(3, sl); D += 2 if ye >= 10 else 0
    D = min(10, D); parts["D_size"] = D
    tot = A + B + C + D
    if f.get("no_site") or not audited:
        tot = min(tot, 15 if f.get("no_site") else tot)
        if f.get("no_site"): why.append("no website: capped at 15")
        elif not audited: why.append(f"site not auditable (HTTP {a.get('fetch_status')})")
    if audited and not (a.get("pi_in_title") or (a.get("pi_mentions") or 0) >= 2):
        tot = round(tot * 0.7); why.append("PI focus unclear on site (x0.7)")
    return int(max(0, min(100, tot))), why, parts
