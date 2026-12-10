import os, json
"""Music labels (free, keyless): MusicBrainz labels API -> country, active/ended, release count (catalogue size),
releases in the last 2 years (dormancy), official homepage + Bandcamp URL (url-rels); Bandcamp /music page adds the
on-Bandcamp catalogue count when the label has one. Discogs API now requires auth (401) -> not used (see stubs.py).
Ranking: catalogue size vs dormancy (no release in 2+ yrs, or an end date in MusicBrainz)."""
import re, time, datetime as dt
from common import Record, get, domain, country_from_domain, AAA
NAME = "music_labels"
MB = "https://musicbrainz.org/ws/2/"
MBUA = {"User-Agent": "CubiczanLeadEngine/0.1 ( lead research; no contact )", "Accept": "application/json"}
BIGLABEL = re.compile(r"\bemi\b|sony|universal|warner|columbia|atlantic|capitol|rca\b|epic records|interscope|island records|"
                      r"def jam|virgin|parlophone|polydor|decca|deutsche grammophon|motown|geffen|elektra|republic records|"
                      r"\bbmg\b|concord|beggars|domino|sub pop|xl recordings|4ad|rough trade|merge records|matador|"
                      r"his master|harvest|vertigo|fontana|mercury|philips|arista|\bmca\b|a&m|chrysalis|reprise|\bsire\b|nonesuch|erato|teldec|odeon|\bcbs\b|"
                      r"\[no label\]|not on label|self.released|bootleg|unknown|\bdiscogs\b", re.I)
QUERIES = ['country:GB AND type:"Original Production"', 'country:US AND type:"Original Production"',
           'country:CA AND type:"Original Production"', 'country:AU AND type:"Original Production"',
           'ended:true AND country:GB', 'ended:true AND country:US', 'country:GB AND type:"Reissue Production"',
           'country:US AND type:"Reissue Production"', 'country:DE AND type:"Original Production"', 'country:JP AND type:"Original Production"',
           'country:IE AND type:"Original Production"', 'country:NZ AND type:"Original Production"', 'country:FR AND type:"Original Production"',
           'country:NL AND type:"Original Production"', 'country:SE AND type:"Original Production"', 'ended:true AND country:CA',
           'ended:true AND country:AU', 'ended:true AND country:DE', 'type:"Bootleg Production" AND ended:false AND country:US']

def mb(path, params, ttl_h=24 * 7):
    params = dict(params, fmt="json")
    for i in range(4):
        try: return get(MB + path, params, ttl_h=ttl_h, delay=1.2, as_json=True, headers=MBUA)
        except Exception as e:
            if i == 3: raise
            time.sleep(3 * (i + 1))

def fetch(limit=40, **kw):
    cands = {}
    for q in QUERIES:
        try: d = mb("label", {"query": q, "limit": 100})
        except Exception as e: print("  musicbrainz search", q, e); continue
        for l in d.get("labels", []):
            n = l.get("name", "")
            if BIGLABEL.search(n) or AAA.search(n) or l.get("type") in ("Imprint", "Distributor", "Holding", "Manufacturer"): continue
            cands[l["id"]] = l
    print(f"  music_labels: {len(cands)} MusicBrainz candidates")
    two_yrs = (dt.date.today() - dt.timedelta(days=730)).isoformat()
    sized = []
    ck = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache", "music_sized.json")
    counts = json.load(open(ck)) if os.path.exists(ck) else {}
    todo = list(cands.items())[: max(int(limit * 1.5), 60)]
    todo.sort(key=lambda kv: kv[0] in counts)   # unsized first? keep original order but skip cached below
    for i, (lid, l) in enumerate(todo):
        if lid in counts: n = counts[lid]
        else:
            try: n = mb("release", {"query": f"laid:{lid}", "limit": 1}).get("count", 0)
            except Exception as e: print("  mb count", l.get("name"), e, flush=True); continue
            counts[lid] = n
            if len(counts) % 25 == 0: json.dump(counts, open(ck, "w"))
        if (i + 1) % 50 == 0: print(f"  music_labels: sized {i+1}", flush=True)
        if n >= 25: sized.append((n, lid, l))
    json.dump(counts, open(ck, "w"))
    sized.sort(key=lambda x: -x[0])
    print(f"  music_labels: {len(sized)} sized labels with 25+ releases (checkpoint {len(counts)})", flush=True)
    out = []
    dck = os.path.join(os.path.dirname(ck), "music_details.json")
    details = json.load(open(dck)) if os.path.exists(dck) else {}
    deadline = time.time() + float(os.environ.get("MUSIC_DETAIL_BUDGET_S", "300"))
    for n, lid, l in sized[: limit]:
      if lid in details:
        recent, dates, info = details[lid]["recent"], details[lid]["dates"], details[lid]["info"]
      elif time.time() > deadline:
        recent, dates, info = None, [], {}
      else:
        try:
              recent = mb("release", {"query": f'laid:{lid} AND date:[{two_yrs} TO 2100-12-31]', "limit": 1}).get("count", 0)
              last = mb("release", {"query": f'laid:{lid} AND date:[1900 TO 2100-12-31]', "limit": 100})
              dates = sorted(r.get("date", "") for r in last.get("releases", []) if r.get("date"))
              if not recent:
                  last = mb("release", {"query": f"laid:{lid}", "limit": 100})
                  dates = sorted(r.get("date", "") for r in last.get("releases", []) if r.get("date"))
              info = mb(f"label/{lid}", {"inc": "url-rels"})
        except Exception as e:
            print("  mb detail", l.get("name"), e, flush=True); recent, last, info = None, {}, {}
        else:
            details[lid] = {"recent": recent, "dates": dates, "info": info}
            if len(details) % 20 == 0: json.dump(details, open(dck, "w"))
      urls = {r.get("type"): r.get("url", {}).get("resource", "") for r in info.get("relations", [])}
      bc = next((u for u in urls.values() if "bandcamp.com" in u), "")
      web = urls.get("official homepage") or bc
      ended = bool((l.get("life-span") or {}).get("ended")) or bool((info.get("life-span") or {}).get("end"))
      bc_n = None
      if bc:
          try:
              h = get(bc.rstrip("/") + "/music", ttl_h=24 * 7, delay=2.0)
              bc_n = len(set(re.findall(r'href="(/(?:album|track)/[^"?]+)"', h)))
          except Exception: pass
      latest = dates[-1] if dates else ""
      dormant = recent == 0 or (recent is None and bool(dates) and dates[-1][:4] < str(dt.date.today().year - 2))
      if recent is None: recent = "?"
      sig = "closure" if ended else ("dormant" if dormant else "richness")
      cc = l.get("country") or country_from_domain(domain(web))
      out.append(Record(company=l.get("name", ""), platform="musicbrainz", signal_type=sig, segment="non-game",
          industry="music label", data_type="music_label", website=web, country=cc,
          url=f"https://musicbrainz.org/label/{lid}",
          signal_detail=(f"{n:,} releases on MusicBrainz{f', {bc_n} on Bandcamp' if bc_n else ''}; {recent} releases in last 2 yrs; "
                         f"latest release seen {latest or '?'}; {'ENDED ' + str((info.get('life-span') or {}).get('end') or '') if ended else 'active'}; "
                         f"type {l.get('type','?')}{'; bandcamp ' + bc if bc else ''}"),
          source="musicbrainz api" + ("+bandcamp" if bc_n else ""), listing_title=l.get("name", "") + " (label)",
          metrics={"items": n, "years_dormant": 2 if dormant else 0}))
    json.dump(details, open(dck, "w"))
    out.sort(key=lambda r: (r.signal_type == "richness", -r.metrics["items"]))
    return out
