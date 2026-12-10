# Cubiczan lead scrape engine

Multiplatform lead engine for Cubiczan's data-brokerage pipeline. It finds **game studios and non-game companies that hold
licensable data** (codebases, design data, telemetry, operational data), scores them on **data richness + distress +
exclusivity**, dedupes against the existing pipeline, and writes one CSV for Sales swarm.

**It contacts nobody.** No emails, no posts, no deploys. Contacts are only those a company publishes on its own site.

## Run

```bash
cd /workspace/pipeline/scrape-engine
python3 -m venv --system-site-packages venv && venv/bin/pip install -r requirements.txt   # once
venv/bin/python engine.py --sources steam,reddit,youtube,itch --limit 40
# everything:
venv/bin/python engine.py --sources steam,reddit,youtube,itch,hackernews,uk_gazette,github_archived,gamenews,roundup_miner,platforms,site_watch --limit 40
```

Output: `out_leads/leads_merged.csv` (ranked), plus `out_leads/raw_<source>.csv`, `out_leads/excluded.csv`
(with the exclusion reason) and `out_leads/run_log.json`.

Columns: company, website, country, eu_eea (yes/no/unknown; EU/EEA rows are kept but held back from outreach by default),
segment (game / non-game), industry, platforms, signal_types, signal_detail, urls, contact_names, contact_emails,
on_data_marketplace (unknown until checked), staff_count (unknown until enriched), score_richness (0-40),
score_distress (0-40), score_exclusivity (0-20; unknown=10), score_total, first_seen, run_at.

## Adapters (`adapters/`)

| Adapter | Status | Source / method |
|---|---|---|
| steam | working | SteamSpy `all` pages (reuses `/workspace/pipeline/steam-sentiment/raw`, read-only) + store `appdetails` (website, release date, publisher). Distress = no release in 2+ years or <70% positive. |
| reddit | working (seeded) | Subreddit `new.rss` (Reddit throttles this box: circuit-breaks after 2 failures) + `seeds/reddit_serp.json` from Brave/Exa `site:reddit.com` searches. PullPush dropped (refuses agent scraping). |
| youtube | working | yt-dlp channel search (no YouTube Data API key on the box). |
| itch | working | itch.io browse pages; optional DeepScrape path with `USE_DEEPSCRAPE=1`. |
| hackernews | working | HN Algolia API: shutting down / sunsetting / layoffs / acquired. |
| uk_gazette | working | The Gazette insolvency Atom feed (administrations, liquidations) by industry keyword; UK. Headcount not in notices. |
| github_archived | working | GitHub search: org-owned repos archived in the last year (unauthenticated, polite). |
| gamenews | working | GamesIndustry.biz + Game Developer RSS: closures, layoffs, sales. |
| roundup_miner | working (seeded SERP) | StanSadokov technique: "top/best X in Y" roundup pages -> every linked company -> company site -> published contacts. SERP from `seeds/roundup_serp.json` (Brave/Exa connectors). |
| platforms | stub-ingest | Reads console/other-store CSVs from `/workspace/pipeline/steam-sentiment/platforms/` (other job) + `gog_raw.json`. |
| site_watch | working | Change tracking on previous leads' homepages: dead site, 404/410, parked/for-sale domain, closure text, sharp content change. |
| browser_agent | optional | jev-ultrafast (Browser Use x TypeSafe Jev) on an isolated headless Chrome for JS-heavy pages. |
| stubs.py | notes | X, Product Hunt, Discord, Clutch, GoodFirms, TIGSource, IndieDB/ModDB, GameDev.net, BizBuySell, Acquire, Flippa, Microns/Empire Flippers, Craigslist, layoffs.fyi, WARN, ASIC, Google Play/App Store, G2/Capterra, Google Maps, trade associations. |

## Exclusions and dedupe

`common.py` normalises domains and names (drops Ltd/Inc/Studios/Games etc.) and excludes:
anything already in `/workspace/pipeline` lead files (leads/, crm/followup_tracker.csv, outreach/*/*.csv, arbor-cands-work),
Arbor's 34 referred studios + Thunder Lotus, Eversim, Rojeh Games, Ratalaika; former employers (Tiger Analytics, Green Li-ion,
Blackteal Energy, Purim Ventures, WRS Health, Lovingly, Sproxil); AAA studios and big publishers; lenders, VCs and investors.

## Optional fetch / extraction layers

**Firecrawl Local** (fetch, crawl, map; free, local, no key):
```bash
cargo install firecrawl-local            # needs a Rust toolchain (rustup toolchain install stable)
./run_firecrawl_local.sh &               # FIRECRAWL_CLOUD=off, serves http://127.0.0.1:3002
FIRECRAWL_LOCAL_URL=http://127.0.0.1:3002 venv/bin/python engine.py --sources roundup_miner,site_watch
```
`--allow-private` is set only because this box's DNS returns 198.18.x fake-IPs for public hosts.

**DeepScrape** (self-healing CSS extraction for repeated page types):
```bash
git clone https://github.com/stretchcloud/deepscrape vendor_deepscrape && (cd vendor_deepscrape && npm ci)
./run_deepscrape.sh &                     # http://127.0.0.1:3000, local API token in /home/box/.secrets/deepscrape-local.token
USE_DEEPSCRAPE=1 venv/bin/python engine.py --sources itch
```
`deepscrape_client.py` keeps selectors on disk in `selectors/<page_type>.json` and passes them back as `cssSchema`, so the
LLM is called only when no selector exists or it stops matching. LLM = any OpenAI-compatible endpoint
(`DEEPSCRAPE_LLM_URL`, `DEEPSCRAPE_MODEL`, `DEEPSCRAPE_LLM_KEYFILE`). Redis is optional (we cache selectors ourselves).

**Browser agent** (jev-ultrafast):
```bash
git clone https://github.com/browser-use/jev-ultrafast vendor_jev-ultrafast && (cd vendor_jev-ultrafast && uv sync)
./run_jev_agent.sh "https://itch.io/games/top-sellers" "Open the page of the first game listed."
```
Starts its own headless Chrome on port 9333 with its own profile. Reads the TypeSafe key from `/home/box/.secrets/typesafe.key`.
Jev bills $0.042 per million input tokens (output free); a short task measured ~9k tokens = ~$0.0004.

## Secrets

No keys in this repo. Scripts read keys from `/home/box/.secrets/*` (mode 600) or env vars, and never print them.

## Schedule daily (box)

```bash
crontab -e
# 06:15 local every day; logs in out_leads/
15 6 * * * cd /workspace/pipeline/scrape-engine && venv/bin/python engine.py --sources steam,youtube,itch,hackernews,uk_gazette,github_archived,gamenews,platforms,site_watch --limit 60 >> out_leads/cron.log 2>&1
```
Seeded sources (reddit, roundup_miner) need fresh connector searches; run them from an agent routine that refreshes `seeds/` first.
