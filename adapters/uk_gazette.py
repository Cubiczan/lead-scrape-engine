"""UK Gazette insolvency bulletin board (official Atom feed, free). Administrations/liquidations by industry keyword.
Headcount is NOT in Gazette notices: staff_40plus stays unknown until enriched (Companies House accounts / Treg getleadsio)."""
import re, html, datetime as dt
from common import Record, get
NAME = "uk_gazette"
FEED = "https://www.thegazette.co.uk/insolvency/notice/data.feed"
KEYWORDS = {"software": "software", "computer programming": "software", "information technology": "it/msp",
            "IT consultancy": "it/msp", "data processing": "data/analytics", "market research": "market research",
            "video game": "games", "games": "games", "logistics": "logistics", "freight": "logistics",
            "hospital": "healthcare", "medical": "healthcare", "solicitors": "legal", "engineering": "engineering",
            "architect": "engineering", "telecommunications": "telecom", "recruitment": "staffing"}
NOTICE_OK = re.compile(r"Appointment of Administrators|Appointment of Liquidators|Resolutions for Winding-up|Winding-Up Orders|Administrator", re.I)

def fetch(limit=60, days=None, **kw):
    days = days or (180 if limit > 100 else 45)
    start = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    out, seen = [], set()
    per = max(10, limit // len(KEYWORDS) + 5)
    for kw_, ind in KEYWORDS.items():
        try:
            xml = get(FEED, {"text": f'"{kw_}"', "sort-by": "latest-date", "start-publish-date": start,
                             "results-page-size": min(100, per * 2)}, ttl_h=12, delay=2.0)
        except Exception as e:
            print("  gazette", kw_, e); continue
        for e in xml.split("<entry>")[1:]:
            cat = (re.search(r'<category term="(.*?)"', e) or [None, ""])[1]
            if not NOTICE_OK.search(cat): continue
            content = html.unescape(re.sub(r"<[^>]+>", " ", (re.search(r"<content.*?>(.*?)</content>", e, re.S) or [None, ""])[1]))
            title = html.unescape((re.search(r"<title>(.*?)</title>", e) or [None, ""])[1])
            name = (re.search(r"Name of Company:\s*(.+?)\s+(?:Company Number|Previous|Trading|Registered|Nature)", content) or [None, title])[1]
            num = (re.search(r"Company Number:\s*([A-Z0-9]{6,8})", content) or [None, ""])[1]
            nob = (re.search(r"Nature of Business:\s*(.+?)(?:\s+Registered|\s+Type of|\s+Date of|…|$)", content) or [None, ""])[1]
            if not name or name in seen: continue
            # keep only if the keyword is in nature of business (avoids IP/office-holder matches)
            if nob and kw_.lower().split()[0] not in nob.lower() and ind not in ("games",): continue
            seen.add(name)
            link = (re.search(r'<link href="(https://www.thegazette.co.uk/notice/\d+)"', e) or [None, ""])[1]
            pub = (re.search(r"<published>(.*?)</published>", e) or [None, ""])[1]
            out.append(Record(company=name.strip(), listing_title=name.strip() + " (insolvency notice)", platform="uk_gazette", signal_type="insolvency", segment="game" if ind == "games" else "non-game",
                industry=ind, country="GB", url=link, timestamp=pub,
                signal_detail=f"{cat}; nature of business: {nob or '?'}; company no. {num or '?'}; staff unknown (check 40+)",
                website="", source="gazette atom", metrics={"company_number": num}))
        if len(out) >= limit: break
    return out[:limit]
