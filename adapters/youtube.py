"""YouTube: no Data API key on the box, so yt-dlp channel search (sp=EgIQAg== = channels filter)."""
import json, os, re, subprocess, urllib.parse
from common import Record, CACHE, ROOT, get, years_since

def _last_upload(cid):
    """Channel uploads RSS (free, keyless): newest video date + count in feed (max 15)."""
    try:
        x = get("https://www.youtube.com/feeds/videos.xml", {"channel_id": cid}, ttl_h=24, delay=1.0)
        dates = re.findall(r"<published>(.*?)</published>", x)[1:]   # first <published> is the channel itself
        return (max(dates) if dates else ""), len(dates)
    except Exception:
        return "", 0
NAME = "youtube"
YTDLP = os.path.join(ROOT, "venv/bin/yt-dlp")
QUERIES = [("indie game studio devlog", "game"), ("game studio developer diary", "game"), ("indie studio our new game trailer", "game"),
           ("game development studio postmortem", "game"), ("software development agency", "non-game"),
           ("managed IT services company", "non-game"), ("online course academy", "non-game"), ("cooking channel", "non-game"),
           ("documentary production company", "non-game"), ("product review channel", "non-game"), ("travel vlog", "non-game")]
STUDIO = re.compile(r"\b(studio|studios|games|game dev|developer|interactive|entertainment|agency|company|we are|our team)\b", re.I)
SOLO = re.compile(r"\b(i'm a|i am a|my name is|hobby|tutorial|beginner)\b", re.I)

def fetch(limit=40, **kw):
    out, seen = [], set()
    per = min(max(5, limit // len(QUERIES) + 3), 100)   # yt search stops around ~100 channels per query
    for q, seg in QUERIES:
        url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(q) + "&sp=EgIQAg%253D%253D"
        cp = os.path.join(CACHE, "yt_" + re.sub(r"\W+", "_", q) + f"_{per}.json")
        if os.path.exists(cp): data = json.load(open(cp))
        else:
            try:
                r = subprocess.run([YTDLP, "--flat-playlist", "-J", "--playlist-end", str(per), url], capture_output=True, text=True, timeout=120)
                data = json.loads(r.stdout); json.dump(data, open(cp, "w"))
            except Exception as e:
                print("  yt-dlp", q, e); continue
        for e in data.get("entries", []):
            cid = e.get("id")
            if not cid or cid in seen: continue
            seen.add(cid)
            desc = e.get("description") or ""
            if not STUDIO.search(e.get("title", "") + " " + desc) or SOLO.search(desc): continue
            subs = e.get("channel_follower_count") or 0
            last, n = _last_upload(cid)
            yrs = years_since(last) if last else None
            out.append(Record(company=e.get("title", ""), listing_title=e.get("title", ""), platform="youtube", signal_type="dormant" if (yrs or 0) >= 1 else "presence", segment=seg, data_type="video",
                industry="games" if seg == "game" else ("it/msp" if "IT" in q else "software agency"),
                signal_detail=f"{subs:,} subscribers; last upload {last[:10] or '?'}; {desc[:140]}", url=e.get("url", ""), source="yt-dlp+rss",
                metrics={"subscribers": subs, "years_dormant": yrs}))
            if len(out) >= limit: return out
    return out
