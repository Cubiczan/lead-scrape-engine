"""Optional Crawl4AI renderer (github.com/unclecode/crawl4ai): Playwright JS rendering + scrolling, returns clean
Markdown and raw HTML. Used by common.fetch_page when USE_CRAWL4AI=1 (or call render() directly) for JS-heavy pages:
Google Play developer pages, Sketchfab, Bandcamp, Fab, Unity Asset Store, Product Hunt. Local only, no keys.
Cached on disk in cache/ (c4a:<url>)."""
import asyncio, hashlib, json, os, time
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache")

async def _render(url, scroll, timeout):
    from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode
    bc = BrowserConfig(headless=True, verbose=False)
    rc = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, scan_full_page=scroll, page_timeout=timeout * 1000,
                          excluded_tags=["nav", "footer", "aside"], remove_overlay_elements=True)
    async with AsyncWebCrawler(config=bc) as c:
        r = await c.arun(url=url, config=rc)
        md = getattr(r.markdown, "raw_markdown", None) or str(r.markdown or "")
        return {"status": r.status_code or (200 if r.success else 0), "html": r.html or "", "markdown": md}

def render(url, scroll=True, ttl_h=24 * 7, timeout=45):
    """Return dict(status, html, markdown). Raises ImportError if crawl4ai/playwright isn't installed."""
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, hashlib.sha1(("c4a:" + url).encode()).hexdigest())
    if os.path.exists(p) and time.time() - os.path.getmtime(p) < ttl_h * 3600:
        return json.load(open(p))
    d = asyncio.run(_render(url, scroll, timeout))
    json.dump(d, open(p, "w")); time.sleep(2)   # polite
    return d

if __name__ == "__main__":
    import sys
    d = render(sys.argv[1]); print(d["status"], len(d["html"]), "html chars"); print(d["markdown"][:1500])
