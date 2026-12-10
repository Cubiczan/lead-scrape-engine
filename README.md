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
| youtube | working | yt-dlp channel search (no YouTube Data API key on the box) + channel uploads RSS for last-upload date; `dormant` if no upload in 1+ year. |
| itch | working | itch.io browse pages; optional DeepScrape path with `USE_DEEPSCRAPE=1`. |
| hackernews | working | HN Algolia API: shutting down / sunsetting / layoffs / acquired. |
| uk_gazette | working | The Gazette insolvency Atom feed (administrations, liquidations) by industry keyword; UK. Headcount not in notices. |
| github_archived | working | GitHub search: org-owned repos archived (game, sdk, fintech, edtech, iOS/Android, API-client, logistics topics; unauthenticated, polite). |
| gamenews | working | GamesIndustry.biz + Game Developer RSS: closures, layoffs, sales. |
| roundup_miner | working (seeded SERP) | StanSadokov technique: "top/best X in Y" roundup pages -> every linked company -> company site -> published contacts. SERP from `seeds/roundup_serp.json` (Brave/Exa connectors). |
| platforms | stub-ingest | Reads console/other-store CSVs from `/workspace/pipeline/steam-sentiment/platforms/` (other job) + `gog_raw.json`. |
| app_store | working | iTunes Search + Lookup API (free, keyless): seller → all iOS apps, ratings, newest version date; dormant = no update 2+ yrs or avg < 3. |
| google_play | working | Play search + app detail HTML (polite): developer, published support email, website, downloads, last update. Big tech filtered. |
| podcasts | working | Apple Podcasts search API: shows grouped by network; episodes; dormant = no episode 1+ yr. Big media networks filtered. (Podcast Index needs a key → stub.) |
| sketchfab | working | Sketchfab v3 API: 3D-asset owner accounts (models, followers, website, last model date). |
| npm_abandoned | working | npm registry search: company-scoped packages whose last publish is 2+ yrs old with a company homepage. |
| openlibrary_publishers | working | Open Library search.json by subject (comics, manga, RPG, picture books, study guides…): small/micro publishers, title counts, latest title year. Big houses/imprints filtered. |
| music_labels | working | MusicBrainz labels API (keyless, 1 req/s): country, active/ended, release count, releases in last 2 yrs, homepage + Bandcamp URL; Bandcamp `/music` page count. Discogs API needs auth now → stub (dumps noted). |
| site_watch | working | Change tracking on previous leads' homepages: dead site, 404/410, parked/for-sale domain, closure text, sharp content change. |
| browser_agent | optional | jev-ultrafast (Browser Use x TypeSafe Jev) on an isolated headless Chrome for JS-heavy pages. |
| stubs.py | notes | X, Product Hunt, Discord, Clutch, GoodFirms, TIGSource, IndieDB/ModDB, GameDev.net, BizBuySell, Acquire, Flippa, Microns/Empire Flippers, Craigslist, layoffs.fyi, WARN, ASIC, Google Play/App Store, G2/Capterra, Google Maps, trade associations. |

### Data types (`data_type` column)
`game`, `video`, `podcast`, `mobile_app`, `3d_assets`, `codebase`, `books_comics`, `music_label`, `operational` (non-game firms: insolvencies, MSPs, agencies, research).
Ranking = richness (catalogue size, reviews/ratings, downloads, episodes, archive length) + distress (insolvency, closure, sale, layoffs, **dormant**)
+ exclusivity (on-marketplace unknown). Deliberately **not built**: data-marketplace sellers (Kaggle, Hugging Face, AWS Data Exchange).

Stubs with notes (in `adapters/stubs.py`): Unity Asset Store (publisher pages need a parser), Fab (JS app), TurboSquid (403), PyPI (no search API),
Discogs (API 401; monthly dumps are keyless), Product Hunt dead listings (use the MCP connector manually), G2 (blocked), Udemy instructors (API 403), Podcast Index (needs key).

### Merged output columns (`out_leads/leads_merged.csv`)
`data_type, source, company, domain, website, country, eu_eea, listing_url, listing_title, contact_names, contact_emails, email_status, signals, ...scores`.
- `source` = `<adapter>:<method>` (e.g. `google_play:play html`, `music_labels:musicbrainz api+bandcamp`).
- `contact_emails` = only emails already shown on the listing or published on the company's own site; `email_status` = `unverified` (or `none`).
  The engine does not find or verify emails; Sales swarm does that.
- Full-capacity runs in parallel, then merge:
  `python engine.py --sources <group> --limit 3000 --no-merge` for each group, then `python engine.py --merge-raw`.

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

### Crawl4AI (optional JS renderer)
`pip install crawl4ai` + `python -m playwright install chromium` (done in `venv/`). `USE_CRAWL4AI=1` makes `common.fetch_page()` render
through Crawl4AI (Playwright, full-page scroll, Markdown + HTML, nav/footer stripped) before Firecrawl Local / plain HTTP.
Quick test: `venv/bin/python crawl4ai_client.py https://www.fab.com/sellers/Quixel` (renders the Fab seller grid, which plain HTTP can't).
Intended for Google Play developer pages, Sketchfab, Bandcamp, Fab, Unity Asset Store and Product Hunt; Fab/Unity/Product Hunt
adapters are still stubs that should use `crawl4ai_client.render()`.

## Secrets

No keys in this repo. Scripts read keys from `/home/box/.secrets/*` (mode 600) or env vars, and never print them.

## Schedule daily (box)

```bash
crontab -e
# 06:15 local every day; logs in out_leads/
15 6 * * * cd /workspace/pipeline/scrape-engine && venv/bin/python engine.py --sources steam,youtube,itch,hackernews,uk_gazette,github_archived,gamenews,platforms,app_store,google_play,podcasts,sketchfab,npm_abandoned,openlibrary_publishers,music_labels,site_watch --limit 60 >> out_leads/cron.log 2>&1
```
Seeded sources (reddit, roundup_miner) need fresh connector searches; run them from an agent routine that refreshes `seeds/` first.

## PI-firm list and audit (pilot: TX, FL, CA, GA) - list and audit only

Separate from the lead engine above (own outputs in `/workspace/pipeline/pi-firms/`, nothing written to `out_leads/`). It contacts nobody:
read-only GETs of public pages, no forms, chats, calls or emails to firms, no accident/crash/police data. Method and fit_score formula:
`/workspace/pipeline/pi-firms/methodology.md`.

```bash
cd /workspace/pipeline/scrape-engine
python3 adapters/pi_firms.py findlaw --threads 8          # FindLaw PI city/county pages (FL_TAG=_b to run a parallel shard)
python3 adapters/pi_firms.py superlawyers                 # Super Lawyers metros (needs Firecrawl Local on :3002)
python3 adapters/pi_firms_maps.py                         # ingest Treg google.serp.maps result files saved under raw/treg_maps/
python3 adapters/pi_firms.py sl_resolve --threads 2       # firm websites from Super Lawyers profiles
python3 adapters/pi_firms_run.py build                    # dedupe on root domain -> out/firms_dedup.json
python3 adapters/pi_firms_audit.py --threads 16           # site audit -> raw/audit.jsonl (resumable)
python3 adapters/pi_firms_run.py contacts                 # fit score, decision-maker (Jev), email find + VeriMailX (resumable)
python3 adapters/pi_firms_run.py export                   # pi_firms_pilot.csv + pi_firms_<ST>.csv
```
Modules: `pi_firms.py` (harvest), `pi_firms_maps.py` (Google Maps ingest), `pi_firms_build.py` (dedupe), `pi_firms_audit.py` (chat/CRM/ad/intake detection),
`pi_firms_contacts.py` (decision-maker, MoltSets, VeriMailX), `pi_firms_score.py` (fit_score), `pi_firms_run.py` (driver and CSV export).
Keys are read from mode-600 files in `/home/box/.secrets` and never printed.
