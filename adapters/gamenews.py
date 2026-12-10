"""Games-industry news bulletin RSS (GamesIndustry.biz, Game Developer): studio closures, layoffs, sales."""
import re, html, email.utils
from common import Record, get
NAME = "gamenews"
FEEDS = ["https://www.gamesindustry.biz/feed", "https://www.gamedeveloper.com/rss.xml"]
PATS = [(re.compile(r"closure of ([A-Z][\w'&.-]*(?: [A-Z][\w'&.-]*){0,3})"), "closure"),
        (re.compile(r"([A-Z][\w'&.-]*(?: [A-Z][\w'&.-]*){0,3}) (?:is |has )?(?:clos(?:es|ing)|shut(?:s|ting)? down|shutters)"), "closure"),
        (re.compile(r"([A-Z][\w'&.-]*(?: [A-Z][\w'&.-]*){0,3}) (?:lays off|cuts|confirms layoffs|has laid off|layoffs)"), "layoff"),
        (re.compile(r"layoffs at ([A-Z][\w'&.-]*(?: [A-Z][\w'&.-]*){0,3})"), "layoff"),
        (re.compile(r"([A-Z][\w'&.-]*(?: [A-Z][\w'&.-]*){0,3}) (?:acquired|is being sold|up for sale|seeks buyer)"), "sale")]
STOP = {"The", "A", "Report", "Former", "Developer", "Studio", "Publisher", "More Than"}

def fetch(limit=40, **kw):
    out = []
    for f in FEEDS:
        try: xml = get(f, ttl_h=6, delay=1.5)
        except Exception as e: print("  feed", f, e); continue
        for item in re.findall(r"<item>(.*?)</item>", xml, re.S):
            t = html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", (re.search(r"<title>(.*?)</title>", item, re.S) or [None, ""])[1])).strip()
            link = re.sub(r"<!\[CDATA\[|\]\]>", "", (re.search(r"<link>(.*?)</link>", item, re.S) or [None, ""])[1]).strip()
            pub = (re.search(r"<pubDate>(.*?)</pubDate>", item) or [None, ""])[1]
            for pat, sig in PATS:
                m = pat.search(t)
                if not m: continue
                comp = re.sub(r"^(?:Former \w+ \w+ announces |Report: )", "", m.group(1)).strip()
                comp = re.sub(r"^(?:The|Former|Report:?) ", "", comp)
                if comp in STOP or len(comp) < 3: continue
                try: ts = email.utils.parsedate_to_datetime(pub).astimezone().isoformat(timespec="seconds")
                except Exception: ts = ""
                out.append(Record(company=comp, platform="gamenews", signal_type=sig, signal_detail=t[:200], url=link,
                                  timestamp=ts, source=f.split("/")[2]))
                break
    return out[:limit]
