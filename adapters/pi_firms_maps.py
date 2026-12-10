"""Ingest Treg google.serp.maps result files (saved by the operator from MCP calls) into raw/treg_maps.jsonl.
The saved files hold a truncated 'Structured content' JSON line; we raw_decode every complete place object."""
import glob, json, os, re
OUT = os.environ.get("PI_OUT", "/workspace/pipeline/pi-firms")
def ingest():
    dec = json.JSONDecoder(); rows = {}
    for f in sorted(glob.glob(os.path.join(OUT, "raw/treg_maps/*.txt"))):
        t = open(f, errors="ignore").read()
        i = t.find("Structured content")
        seg = t[i:] if i >= 0 else t
        for m in re.finditer(r'\{"address":', seg):
            try: o, _ = dec.raw_decode(seg[m.start():])
            except Exception: continue
            if o.get("place_id"): rows[o["place_id"]] = o
    with open(os.path.join(OUT, "raw/treg_maps.jsonl"), "w") as fo:
        for o in rows.values():
            fo.write(json.dumps(dict(source="google_maps", firm_name=o.get("name"), website=o.get("website") or "", phone=o.get("phone") or "",
                address=o.get("address"), city=o.get("city"), state=o.get("region"), rating=o.get("rating"), reviews=o.get("review_count"),
                place_id=o.get("place_id"), categories=o.get("categories"), hours=o.get("hours"), position=o.get("position"))) + "\n")
    return len(rows)
if __name__ == "__main__": print(ingest(), "places")
