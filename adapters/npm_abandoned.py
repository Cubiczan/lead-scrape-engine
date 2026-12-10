"""npm registry search (free): company-scoped packages (@org/...) not published for 2+ years -> abandoned company codebases."""
import collections
from common import Record, get, domain, country_from_domain, years_since, NON_COMPANY_DOMAINS
NAME = "npm_abandoned"
TERMS = ["sdk", "api client", "analytics", "game engine", "unity", "healthcare", "logistics", "fintech", "crm", "ecommerce",
         "iot", "maps", "chat widget", "payments", "video player",
         "react", "vue", "angular", "node", "cli", "eslint", "testing", "auth", "oauth", "database", "graphql", "rest",
         "blockchain", "ai", "machine learning", "nlp", "image", "pdf", "email", "sms", "calendar", "education", "legal",
         "insurance", "real estate", "retail", "shipping", "monitoring", "logging", "design system", "ui components", "icons",
         "audio", "3d", "webgl", "game", "steam", "discord bot", "slack", "wordpress", "shopify", "stripe", "aws", "azure"]

def fetch(limit=40, **kw):
    orgs = collections.defaultdict(lambda: {"pkgs": [], "dl": 0, "latest": "", "home": ""})
    for q in TERMS:
        for frm in (0, 250, 500):
            try:
                d = get("https://registry.npmjs.org/-/v1/search", {"text": q, "size": 250, "from": frm}, ttl_h=72, delay=1.5, as_json=True)
            except Exception as e:
                print("  npm", q, e); continue
            for o in d.get("objects", []):
                p = o["package"]; name = p["name"]
                if not name.startswith("@"): continue
                scope = name.split("/")[0][1:]
                x = orgs[scope]
                if name in x["pkgs"]: continue
                x["pkgs"].append(name); x["dl"] += (o.get("downloads") or {}).get("monthly", 0)
                x["latest"] = max(x["latest"], p.get("date", "") or o.get("updated", ""))
                h = (p.get("links") or {}).get("homepage", "")
                if h and not any(domain(h).endswith(n) for n in NON_COMPANY_DOMAINS | {"npmjs.com", "github.io"}): x["home"] = x["home"] or h
    out = []
    for scope, x in sorted(orgs.items(), key=lambda kv: -len(kv[1]["pkgs"])):
        yrs = years_since(x["latest"])
        if (yrs or 0) < 2 or not x["home"]: continue
        out.append(Record(company=scope, listing_title=(x["pkgs"] or [""])[0], platform="npm", signal_type="dormant", segment="non-game", industry="software",
            data_type="codebase", website="https://" + domain(x["home"]), country=country_from_domain(domain(x["home"])),
            url=f"https://www.npmjs.com/org/{scope}",
            signal_detail=f"{len(x['pkgs'])} scoped npm packages ({', '.join(x['pkgs'][:3])}); last publish {x['latest'][:10]}; {x['dl']:,} monthly downloads",
            source="npm registry", metrics={"items": len(x["pkgs"]), "downloads": x["dl"], "years_dormant": yrs}))
        if len(out) >= limit: break
    return out
