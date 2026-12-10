"""PI-firm website audit: intake channels, chat vendor, intake CRM, ad signals, Spanish flag, decision-maker candidates,
published on-domain emails. READ-ONLY plain HTTP GETs of public pages (home, about/attorneys, contact). It never submits a form,
opens a chat, places a call or sends a message. Detection is from static HTML only (script tags, iframes, form actions,
text); widgets injected later by Google Tag Manager are not visible -> flagged `gtm_only`.
Usage: python3 adapters/pi_firms_audit.py [--threads 12] [--limit N]   (reads out/firms_dedup.json, writes raw/audit.jsonl)
"""
import json, os, re, sys, threading, time, argparse
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup

OUT = os.environ.get("PI_OUT", "/workspace/pipeline/pi-firms")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
requests.packages.urllib3.disable_warnings()

CHAT = {  # vendor -> substrings found in HTML (lowercase)
 "Intaker": ["intaker", "chat.intaker"], "Ngage": ["ngagelive", "ngage.live", "ngagechat", "ngage-chat"],
 "LawChat": ["lawchat"], "Apex Chat": ["apexchat", "apex-chat"], "Smith.ai": ["smith.ai", "smithai"],
 "Juvo": ["juvo.chat", "juvochat", "juvomarketing", "juvolegal"], "LiveChat": ["livechatinc.com", "cdn.livechat", "livechat.com"],
 "Drift": ["js.driftt.com", "drift.com/", "drift.load"], "Intercom": ["widget.intercom.io", "intercomcdn", "intercomsettings"],
 "Tidio": ["code.tidio.co", "tidiochat", "tidio.co"], "Tawk.to": ["embed.tawk.to", "tawk.to"],
 "HubSpot Chat": ["js.usemessages.com", "hubspotconversations", "hs-conversations", "conversations-embed"],
 "Podium": ["podium.com/widget", "connect.podium.com", "podium-webchat", "podiumwebchat", "webchat.podium"],
 "Birdeye": ["birdeye.com/webchat", "birdeyewebchat", "birdeye-webchat", "bf-chat"], "Zendesk": ["static.zdassets.com", "zopim", "zendesk.com/embeddable"],
 "Crisp": ["client.crisp.chat", "crisp.chat"], "Olark": ["static.olark.com", "olark.identify"], "Freshchat": ["wchat.freshchat.com", "freshchat"],
 "JivoChat": ["code.jivosite.com", "jivosite"], "Pure Chat": ["purechat.com"], "Userlike": ["userlike-cdn"], "Comm100": ["comm100.com"],
 "LiveAgent": ["liveagent"], "Ruby Receptionists": ["rubyreceptionists", "ruby.com/widget"], "Weave": ["getweave.com", "weavecdn"],
 "Conversica": ["conversica"], "ChatBot/LiveChat": ["chatbot.com"], "Qualified": ["qualified.com/plugin"], "Gladly": ["gladly.com/", "cdn.gladly"],
 "Smart Chat (Scorpion)": ["scorpion.co/chat", "scorpionchat"], "Lawmatics Chat": ["lawmatics.com/chat"], "Rain Intelligence": ["rainintelligence"],
 "LeadDocket Chat": ["leaddocket.com/chat"], "Gabbyville": ["gabbyville"], "Case Status": ["casestatus.com"], "Textline": ["textline.com/widget"],
 "Zoho SalesIQ": ["salesiq.zoho", "zsiqchat"], "Chatra": ["chatra.io", "call.chatra"], "SnapEngage": ["snapengage"], "Brevo Conversations": ["conversations-widget.brevo", "sibautomation"],
 "ManyChat/Meta": ["manychat"], "Landbot": ["landbot.io"], "Botpress": ["botpress"], "Emitrr": ["emitrr"], "Hatch": ["usehatchapp", "hatch.co"],
 "Rocket Chat": ["rocket.chat"], "Elfsight/Generic": ["elfsight.com/chat"], "Facebook Messenger": ["customerchat", "fb-customerchat"],
 "WhatsApp Chat": ["wa.me/", "api.whatsapp.com/send"], "NetFirms/Legal chat (LiveHelpNow)": ["livehelpnow"], "Velaro": ["velaro"], "Click4Assistance": ["click4assistance"],
}
CRM = {
 "Lead Docket": ["leaddocket", "lead docket"], "Filevine": ["filevine"], "Clio Grow": ["clio grow", "grow.clio.com", "clio.com/grow", "app.clio.com/forms", "clio.com/intake"],
 "Litify": ["litify"], "Lawmatics": ["lawmatics"], "CASEpeer": ["casepeer"], "MyCase": ["mycase.com"], "SmartAdvocate": ["smartadvocate"],
 "Captorra": ["captorra"], "Law Ruler": ["lawruler"], "Gavel": ["gavel.io"], "Salesforce": ["webto.salesforce.com", "force.com", "salesforce.com/servlet", "pardot"],
 "HubSpot (forms/CRM)": ["hsforms.com", "hsforms.net", "js.hsforms", "hs-form"], "Zoho CRM/Forms": ["zohopublic", "forms.zohopublic", "crm.zoho"],
 "Zapier/webhook": ["hooks.zapier.com"], "Needles": ["needles.net", "needlescloud", "needles.com"], "Rocket Matter": ["rocketmatter"], "PracticePanther": ["practicepanther"],
 "Actionstep": ["actionstep"], "Neos": ["neosforlaw", "neos.law"], "Intake Conversion/Intaker": ["intaker.com/form", "intaker.com/intake"],
 "Jotform": ["jotform"], "Typeform": ["typeform.com"], "Formstack": ["formstack"], "Cognito Forms": ["cognitoforms"], "Gravity Forms": ["gform_wrapper", "gravityforms"],
 "WPForms": ["wpforms"], "Contact Form 7": ["wpcf7"], "Ninja Forms": ["nf-form-cont", "ninja-forms"], "Elementor Form": ["elementor-form"], "Formidable": ["frm_forms"],
 "Wix Forms": ["wixforms", "wix-form"], "Squarespace Form": ["sqs-block-form"], "Google Forms": ["docs.google.com/forms"], "Calendly": [],
}
FORM_BUILDERS = {"Jotform", "Typeform", "Formstack", "Cognito Forms", "Gravity Forms", "WPForms", "Contact Form 7", "Ninja Forms", "Elementor Form",
                 "Formidable", "Wix Forms", "Squarespace Form", "Google Forms", "Zapier/webhook"}
CALL_TRACK = {"CallRail": ["callrail.com", "cdn.callrail"], "CallTrackingMetrics": ["calltrackingmetrics", "tctm.co"], "Invoca": ["invoca.net", "invoca.com"],
              "DialogTech": ["dialogtech", "ifbyphone"], "Marchex": ["marchex"], "WhatConverts": ["whatconverts"], "Ruler Analytics": ["ruleranalytics"],
              "Infinity/Convirza": ["infinity-tracking", "convirza"], "LuckyOrange/Phonexa": ["phonexa"], "Numa": ["numa.com"], "Nimbata": ["nimbata"]}
BOOKING = {"Calendly": ["calendly.com"], "Acuity": ["acuityscheduling", "as.me/"], "HubSpot Meetings": ["meetings.hubspot"], "YouCanBookMe": ["youcanbook.me"],
           "Setmore": ["setmore.com"], "Lawmatics Scheduling": ["lawmatics.com/schedule", "app.lawmatics.com/scheduling"], "Clio Scheduler": ["clio.com/schedule", "app.clio.com/book"],
           "Square Appointments": ["squareup.com/appointments"], "Cal.com": ["cal.com/"], "Zoho Bookings": ["zohobookings"], "Smith.ai Scheduling": ["smith.ai/schedule"]}
AGENCY = {"FindLaw": ["findlaw.com/", "/fl-", "findlawimages", "lawyer marketing by findlaw", "site design by findlaw", "thomson reuters findlaw"],
          "Scorpion": ["scorpion.co", "scorpionwebsites", "scorpion-"], "Justia": ["justiawebsites", "justia.com/marketing", "lawyer marketing by justia", "websites by justia"],
          "Consultwebs": ["consultwebs"], "Foster Web Marketing": ["fosterwebmarketing"], "LawRank": ["lawrank"], "Juris Digital": ["jurisdigital"],
          "Lawlytics": ["lawlytics"], "Hennessey Digital": ["hennesseydigital"], "Rankings.io": ["rankings.io"], "Blue Seven": ["blueseven"], "Esquire Digital": ["esquiredigital"],
          "Smart Marketing": ["smartmarketing.com", "legalsmart"], "Nifty": ["niftymarketing"], "Slingshot SEO": ["slingshotseo"], "Lexicon Legal Content": ["lexiconlegalcontent"],
          "Postali": ["postali"], "Grow Law Firm": ["growlawfirm"], "Atlas Legal Marketing": ["atlasmarketing"], "LegalMatch": ["legalmatch.com"]}
PLATFORM = {"WordPress": ["wp-content", "wp-includes"], "Wix": ["wixstatic.com", "wix.com"], "Squarespace": ["squarespace.com", "sqsp"], "Webflow": ["webflow.com"],
            "Duda": ["multiscreensite", "dudaone"], "GoDaddy": ["godaddysites", "wsimg.com"], "Shopify": ["cdn.shopify"], "Weebly": ["weebly.com"]}

TITLE_RX = r"(?:Founding\s+Partner|Founder(?:\s*(?:&|and)\s*(?:CEO|Managing\s+Partner|Principal|President|Owner))?|Co-?Founder|Managing\s+Partner|Managing\s+Attorney|Senior\s+Partner|Name\s+Partner|Principal\s+Attorney|Principal|Owner(?:\s*(?:&|and|/)\s*(?:Attorney|Partner|Founder))?|Attorney\s*(?:&|and|/)\s*Owner|Founding\s+Attorney|President|CEO|Chief\s+Executive|Shareholder|Senior\s+Trial\s+Attorney|Lead\s+Attorney|Partner)"
NAME_RX = r"((?:[A-Z][a-zA-Z'’\-]+\.?)(?:\s+(?:[A-Z]\.?|[A-Z][a-zA-Z'’\-]+)){1,3})(?:,?\s+(?:Jr|Sr|III|II|IV|Esq)\.?)?"
GENERIC_EMAIL = {"info", "contact", "office", "admin", "hello", "intake", "help", "support", "service", "team", "legal", "mail", "email", "inquiries", "frontdesk", "reception", "newcase", "newcases", "cases", "marketing", "careers", "jobs", "billing", "webmaster", "noreply", "no-reply"}
BADNAME = re.compile(r"\b(Law|Firm|Group|Office|Offices|Attorneys?|Lawyers?|Injury|Accident|Personal|Legal|Contact|About|Our|Team|Meet|Free|Case|Practice|Areas?|Call|Today|Read|More|Home|Menu|Blog|Learn|Request|Consultation|Review|Reviews|Los|San|New|Fort|Palm|Beach|Houston|Dallas|Austin|Miami|Orlando|Tampa|Atlanta|Texas|Florida|California|Georgia|Services?|Car|Truck|Wrongful|Death|PLLC|LLC|LLP|PC|PA|PLC|Associates|Partners?|Founding|Managing|Senior|Principal|Owner|Founder|President|The|And|For|Of|Your|Best|Top|Rated|Super|Lawyers|Awards?|Verdicts?|Results?|Settlements?|Client|Clients|Testimonials?|Locations?|Directions|Resources|Spanish|Español|Español|Chat|Live|Now|View|Profile|Bio|Biography|Education|Experience|Admissions|Bar|County|City|Court|Federal|State|University|School|College|Inc|Corp|Company|Hurt|Injured|Fight|Fighting|Trial|Experienced|Dedicated|Compassionate|Aggressive|Protect|What|Matters|Why|How|Who|Where|When|Our|Your|You|We|Is|Are|In|On|At|To|Get|With|Fight|Work|Works|Choose|Best|Win|Wins|Win|Join|Trusted|Proven|Powerful|Strong|Strength|Justice|Rights|Help|Helping|Care|Cares|Family|Families|Serving|Serve|Since|Years|Over|Million|Millions|Recover|Recovery|Medical|Insurance|Claim|Claims|Settlement|Lawsuit|Lawsuits|Defense|Criminal|Divorce|Estate|Bankruptcy|Immigration|Employment|Workers|Compensation|Motorcycle|Bicycle|Pedestrian|Dog|Bite|Slip|Fall|Brain|Spinal|Cord|Burn|Birth|Nursing|Home|Abuse|Product|Liability|Premises|Construction|Maritime|Aviation|Drunk|Driving|DUI)\b", re.I)

def fetch(url, timeout=14):
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept": "text/html,*/*;q=0.8"}, timeout=timeout, allow_redirects=True, verify=False, stream=True)
        ctype = r.headers.get("content-type", "")
        if "html" not in ctype and "text" not in ctype and ctype: r.close(); return r.status_code, "", r.url
        raw = r.raw.read(1_500_000, decode_content=True)
        r.close()
        return r.status_code, raw.decode(r.encoding or "utf-8", errors="ignore"), r.url
    except requests.exceptions.SSLError:
        return -2, "", url
    except requests.exceptions.Timeout:
        return -1, "", url
    except Exception:
        return 0, "", url

_FC = os.environ.get("FIRECRAWL_LOCAL_URL", "http://127.0.0.1:3002")
_fc_sem = threading.Semaphore(4)
def fetch_fc(url, timeout=90):
    """Fallback for WAF-blocked sites: Firecrawl Local (headless Chrome). Read-only GET render."""
    with _fc_sem:
        try:
            r = requests.post(_FC.rstrip("/") + "/v2/scrape", json={"url": url, "formats": ["rawHtml"], "timeout": 60000}, timeout=timeout).json()
            d = r.get("data") or {}
            return (d.get("metadata") or {}).get("statusCode") or 0, d.get("rawHtml", ""), (d.get("metadata") or {}).get("url") or url
        except Exception:
            return 0, "", url

def has(h, subs): return any(s in h for s in subs)
def first_hit(h, table):
    return [k for k, subs in table.items() if subs and has(h, subs)]

def link_targets(base, soup):
    """Pick internal About/Attorneys/Contact pages."""
    host = urlparse(base).hostname or ""
    best = {"about": None, "team": None, "contact": None}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "#", "javascript:", "sms:")): continue
        u = urljoin(base, href); p = urlparse(u)
        if (p.hostname or "").replace("www.", "") != host.replace("www.", ""): continue
        txt = (a.get_text(" ", strip=True) + " " + p.path).lower()
        path = p.path.lower()
        if len(path) > 70: continue
        if not best["team"] and re.search(r"(attorneys?|lawyers?|our-team|meet-the-team|our-attorneys|our-lawyers|team|people|professionals)/?$", path) : best["team"] = u
        elif not best["about"] and re.search(r"(about|our-firm|who-we-are|firm-overview|our-story|about-us|the-firm)(/|$|\.)", path): best["about"] = u
        elif not best["contact"] and re.search(r"contact", path): best["contact"] = u
    return best

def dm_candidates(soup, text):
    """Return list of (name, title, how) candidates from DOM/JSON-LD/text."""
    out = []
    for sc in soup.find_all("script", type=lambda t: t and "ld+json" in t):
        try: data = json.loads(sc.string or "")
        except Exception: continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            d = stack.pop()
            if isinstance(d, list): stack.extend(d); continue
            if not isinstance(d, dict): continue
            if "@graph" in d: stack.extend(d["@graph"])
            t = d.get("@type"); t = " ".join(t) if isinstance(t, list) else str(t or "")
            if "Person" in t and d.get("name"):
                out.append((d["name"].strip(), str(d.get("jobTitle") or ""), "jsonld"))
            for k in ("founder", "founders", "employee", "member", "owner"):
                v = d.get(k)
                for x in (v if isinstance(v, list) else [v] if v else []):
                    if isinstance(x, dict) and x.get("name"): out.append((str(x["name"]).strip(), str(x.get("jobTitle") or k), "jsonld"))
                    elif isinstance(x, str): out.append((x.strip(), k, "jsonld"))
            stack.extend(v for v in d.values() if isinstance(v, (dict, list)))
    flat = re.sub(r"\s+", " ", text)
    pats = [re.compile(NAME_RX + r"\s*[,\-–—|:(]\s*" + r"(" + TITLE_RX + r")", re.S),
            re.compile(r"(" + TITLE_RX + r")\s*[,\-–—|:]?\s*(?:is\s+)?" + NAME_RX)]
    for m in pats[0].finditer(flat): out.append((m.group(1).strip(), m.group(2).strip(), "text"))
    for m in pats[1].finditer(flat): out.append((m.group(2).strip(), m.group(1).strip(), "text"))
    # heading followed by a title line in DOM: <h3>Name</h3><p>Title</p>
    for h in soup.find_all(["h1", "h2", "h3", "h4", "strong", "b", "span", "p", "div"], limit=1500):
        nt = h.get_text(" ", strip=True)
        if not (4 < len(nt) < 45): continue
        nm = re.fullmatch(NAME_RX, nt)
        if not nm: continue
        sib = h.find_next_sibling()
        st = sib.get_text(" ", strip=True) if sib else ""
        if st and len(st) < 70 and re.search(TITLE_RX, st, re.I): out.append((nm.group(1), st, "dom"))
    # bare names in headings (low confidence; later picked by Jev)
    for h in soup.find_all(["h2", "h3", "h4"], limit=120):
        nt = re.sub(r"\s+", " ", h.get_text(" ", strip=True))
        nt = re.sub(r",?\s*(Esq|Attorney at Law|Attorney|Partner|J\.?D\.?)\.?$", "", nt).strip()
        if 5 < len(nt) < 38 and re.fullmatch(NAME_RX, nt): out.append((nt, "", "heading"))
    return out

def clean_name(n):
    n = re.sub(r"\s+", " ", n).strip(" ,.-")
    n = re.sub(r",?\s+(Esq|Jr|Sr|III|II|IV)\.?$", "", n)
    n = re.sub(r"^(Attorney|Mr|Mrs|Ms|Dr|Hon|Judge)\.?\s+", "", n)
    parts = n.split()
    if not (2 <= len(parts) <= 4): return ""
    if BADNAME.search(n) or parts[0].lower() in ("the", "a", "an"): return ""
    if not all(p[0].isupper() for p in parts): return ""
    if len(parts[0].strip(".")) < 2 or len(parts[-1].strip(".")) < 3: return ""
    if any(len(p.strip(".")) < 2 and i not in (1, 2) for i, p in enumerate(parts)): return ""
    return n

TITLE_RANK = [("founding partner", 10), ("founder", 10), ("co-founder", 9), ("managing partner", 10), ("name partner", 9), ("owner", 10), ("principal", 8),
              ("managing attorney", 8), ("senior partner", 8), ("founding attorney", 9), ("president", 8), ("ceo", 8), ("chief executive", 8),
              ("lead attorney", 5), ("senior trial", 4), ("shareholder", 4), ("partner", 5)]
def title_score(t):
    t = (t or "").lower()
    return max([s for k, s in TITLE_RANK if k in t] or [0])

def detect_emails(html, domain):
    out = set()
    for m in re.finditer(r"mailto:([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})", html): out.add(m.group(1).lower())
    for m in re.finditer(r"\b([A-Za-z0-9._%+\-]{2,40}@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,})\b", html): out.add(m.group(1).lower())
    keep = set()
    for e in out:
        d = e.split("@")[1]
        if d == domain or d.endswith("." + domain): keep.add(e)
    return sorted(keep)

def audit_firm(f, polite=0.2):
    """f: dict with domain, website. Returns audit dict."""
    res = {"domain": f["domain"], "fetch_status": None}
    url = f["website"]
    if not url.startswith("http"): url = "http://" + url
    code, html, final = fetch(url)
    if code != 200 or len(html) < 800:           # http:// 5xx / bare-domain failures: retry https and www variants
        for alt in (f"https://www.{f['domain']}/", f"https://{f['domain']}/", f"http://www.{f['domain']}/"):
            if alt.rstrip("/") == url.rstrip("/"): continue
            c2, h2, f2 = fetch(alt)
            if c2 == 200 and len(h2) >= 800: code, html, final = c2, h2, f2; break
    use_fc = False
    if code != 200 or len(html) < 800:
        c2, h2, f2 = fetch_fc(url)
        if c2 == 200 and len(h2) > 800 and "just a moment" not in h2[:3000].lower():
            code, html, final, use_fc = c2, h2, f2, True
    res["fetch_status"] = code; res["via_firecrawl"] = use_fc
    if code != 200 or not html:
        return res
    pages = {"home": html}
    soup = BeautifulSoup(html, "html.parser")
    tg = link_targets(final, soup)
    if not tg.get("team") and not tg.get("about") and not use_fc:
        base = f"{urlparse(final).scheme}://{urlparse(final).netloc}"
        for guess, k in (("/attorneys/", "team"), ("/about-us/", "about")):
            time.sleep(polite)
            c3, h3, _ = fetch_fc(base + guess) if use_fc else fetch(base + guess)
            if c3 == 200 and h3 and len(h3) > 1500: tg[k] = base + guess
    for k in ("team", "about", "contact"):
        if tg.get(k) and tg[k].rstrip("/") != final.rstrip("/"):
            time.sleep(polite)
            c2, h2, _ = fetch_fc(tg[k]) if use_fc else fetch(tg[k])
            if c2 == 200 and h2: pages[k] = h2
            if use_fc and len(pages) >= 2: break   # bot-protected sites: home + one inner page only (keeps browser load low)
    allhtml = "\n".join(pages.values()); low = allhtml.lower()
    soups = {k: (soup if k == "home" else BeautifulSoup(v, "html.parser")) for k, v in pages.items()}
    # vendor evidence = attribute URLs (src/href/action/data-*) + inline <script> code, NOT visible prose (avoids words like "gladly")
    ev = []
    for sp in soups.values():
        for tg_ in sp.find_all(["script", "iframe", "link", "form", "a", "img", "div", "meta"], limit=6000):
            for at, v in tg_.attrs.items():
                if at in ("src", "href", "action", "data-src", "content", "id", "class", "data-widget", "data-url") or at.startswith("data-"):
                    ev.append(" ".join(v) if isinstance(v, list) else str(v))
            if tg_.name == "script" and not tg_.get("src") and tg_.string: ev.append(tg_.string[:20000])
    evl = "\n".join(ev).lower()
    # scripts/iframes/forms evidence (homepage + others)
    chats = first_hit(evl, CHAT); crms = first_hit(evl, CRM); calltr = first_hit(evl, CALL_TRACK)
    book = first_hit(evl, BOOKING); agency = first_hit(low, AGENCY); plat = first_hit(evl, PLATFORM)
    res["chat_vendor"] = [c for c in chats if c not in ("WhatsApp Chat", "Facebook Messenger")]
    res["messenger_widgets"] = [c for c in chats if c in ("WhatsApp Chat", "Facebook Messenger")]
    res["intake_crm"] = [c for c in crms if c not in FORM_BUILDERS]
    res["form_builder"] = [c for c in crms if c in FORM_BUILDERS]
    res["call_tracking"] = calltr; res["booking"] = book; res["agency"] = agency; res["platform"] = plat[:1]
    txt_all = {k: re.sub(r"\s+", " ", s.get_text(" ")) for k, s in soups.items()}
    tl = " ".join(txt_all.values()).lower()
    res["live_chat_text"] = bool(re.search(r"live chat|chat with us|chat now|start (a )?chat|chat live|text or chat", tl))
    res["sms_text_us"] = bool(re.search(r"\bsms:", low)) or bool(re.search(r"text us|text me|text our|text now|send us a text|text (a|an) (attorney|lawyer)|text us at|text message", tl))
    res["after_hours"] = bool(re.search(r"24\s*/\s*7|24-7|24 hours|24-hour|24 hour|around the clock|nights and weekends|after[- ]hours|evenings and weekends|available 24|always open|day or night|se habla", tl))
    res["after_hours_247"] = bool(re.search(r"24\s*/\s*7|24-7|24 hours a day|24-hour|around the clock|day or night|available 24", tl))
    res["gtm"] = "googletagmanager.com/gtm.js" in low or "gtm-" in low and "googletagmanager" in low
    aw = re.findall(r"aw-\d{6,}", low)
    res["google_ads_tag"] = bool(aw) or "googleadservices.com" in low or "google_conversion" in low or "doubleclick.net/pagead" in low
    res["ga_gtag"] = "gtag(" in low or "googletagmanager.com/gtag" in low or "google-analytics.com" in low
    res["meta_pixel"] = "connect.facebook.net/en_us/fbevents" in low or "fbq(" in low or "facebook.com/tr?" in low
    res["bing_uet"] = "bat.bing.com" in low or "uetq" in low
    res["linkedin_insight"] = "snap.licdn.com" in low or "_linkedin_partner_id" in low
    res["tiktok_pixel"] = "analytics.tiktok.com" in low or "ttq.load" in low
    res["lsa_google_screened"] = bool(re.search(r"google screened|google guaranteed|google-screened|lsa-badge", tl + " " + low))
    res["spanish_site"] = bool(re.search(r'hreflang="es|hreflang=\'es|lang="es|href="[^"]*/(es|espanol|spanish)/|se habla espa|hablamos espa|habla espa|abogado de accidentes|abogados', low)) 
    # forms: max visible inputs in a form, contains-form flag
    maxf = 0; nforms = 0
    for k, s in soups.items():
        for fm in s.find_all("form"):
            ins = [i for i in fm.find_all(["input", "textarea", "select"]) if (i.get("type") or "text").lower() not in ("hidden", "submit", "button", "image", "reset", "checkbox_hidden") and "search" not in (i.get("name", "") + i.get("class", [""])[0] if i.get("class") else i.get("name", "")).lower() and not (i.get("type") == "search")]
            if len(ins) >= 2:
                nforms += 1; maxf = max(maxf, len(ins))
    res["form_count"] = nforms; res["form_fields_max"] = maxf
    res["has_form"] = nforms > 0 or bool(res["intake_crm"] or res["form_builder"])
    # emails (published, on domain)
    res["emails_published"] = detect_emails(allhtml, f["domain"])
    # decision-maker candidates (team > about > home)
    cands = []
    for k in ("team", "about", "home", "contact"):
        if k in soups:
            for n, t, how in dm_candidates(soups[k], txt_all[k]):
                n = clean_name(n)
                if n: cands.append((n, t, how, k))
    seen = {}
    for n, t, how, k in cands:
        key = n.lower()
        sc = title_score(t) + (2 if how in ("jsonld", "dom") else 0) + (1 if k in ("team", "about") else 0) + (-1 if how == "heading" else 0)
        if key not in seen or sc > seen[key][0]: seen[key] = (sc, n, t, how, k)
    res["dm_candidates"] = []
    for v in sorted(seen.values(), reverse=True)[:8]:
        tx = txt_all.get(v[4], ""); i = tx.find(v[1])
        ctx = tx[max(0, i - 90): i + len(v[1]) + 130] if i >= 0 else ""
        res["dm_candidates"].append(dict(name=v[1], title=v[2], how=v[3], page=v[4], score=v[0], ctx=ctx))
    # generic list of attorney names on the team page (for LLM tie-break)
    res["pi_in_title"] = bool(re.search(r"injur|accident|wreck|crash|wrongful death|malpractice|trucking", (soup.title.string if soup.title and soup.title.string else "") + " " + " ".join(h.get_text(" ", strip=True) for h in soup.find_all(["h1", "h2"])[:6]), re.I))
    res["pi_mentions"] = len(re.findall(r"personal injury|car accident|truck accident|wrongful death|motorcycle accident|slip and fall", tl))
    best = (None, 0)
    for sp in soups.values():
        for sc_ in sp.find_all("script", type=lambda t: t and "ld+json" in t):
            for m in re.finditer(r'"aggregateRating"\s*:\s*\{[^{}]*\}', sc_.string or ""):
                blk = m.group(0)
                rv = re.search(r'"(?:reviewCount|ratingCount)"\s*:\s*"?(\d[\d,]*)', blk); rt = re.search(r'"ratingValue"\s*:\s*"?([\d.]+)', blk)
                if rv and rt and int(rv.group(1).replace(",", "")) > best[1]: best = (float(rt.group(1)), int(rv.group(1).replace(",", "")))
    res["schema_rating"], res["schema_reviews"] = best if best[1] else (None, None)
    res["title_tag"] = (soup.title.string.strip()[:140] if soup.title and soup.title.string else "")
    res["pages_fetched"] = list(pages)
    res["audited_url"] = final
    return res

def run(threads=12, limit=None):
    src = os.path.join(OUT, "out/firms_dedup.json")
    firms = [f for f in json.load(open(src)) if f.get("website") and f.get("site_ok", True)]
    firms.sort(key=lambda f: -(f.get("priority") or 0))
    if limit: firms = firms[:limit]
    outp = os.path.join(OUT, "raw/audit.jsonl")
    done = set()
    if os.path.exists(outp):
        for l in open(outp):
            try: done.add(json.loads(l)["domain"])
            except Exception: pass
    todo = [f for f in firms if f["domain"] not in done]
    print(f"[audit] {len(todo)} to do, {len(done)} done", flush=True)
    lock = threading.Lock(); fo = open(outp, "a"); n = [0]
    def w(f):
        try: r = audit_firm(f)
        except Exception as e: r = {"domain": f["domain"], "fetch_status": "err:" + str(e)[:80]}
        with lock:
            fo.write(json.dumps(r) + "\n"); fo.flush(); n[0] += 1
            if n[0] % 100 == 0: print(f"[audit] {n[0]}/{len(todo)}", flush=True)
    with ThreadPoolExecutor(threads) as ex: list(ex.map(w, todo))
    fo.close(); print("[audit] DONE", flush=True)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--threads", type=int, default=12); ap.add_argument("--limit", type=int)
    a = ap.parse_args(); run(a.threads, a.limit)
