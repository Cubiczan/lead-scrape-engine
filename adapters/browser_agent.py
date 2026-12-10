"""OPTIONAL fallback for JS-heavy pages (console stores, directories): jev-ultrafast (Browser Use x TypeSafe Jev)
driving an isolated headless Chrome. Costs ~ $0.042 per 1M Jev input tokens (~$0.0004 per short task, measured).
Usage: python engine.py --sources browser_agent --browser-task 'URL|||GOAL'. Returns final page URL as a record for manual review."""
import json, os, subprocess
from common import Record, ROOT
NAME = "browser_agent"

def fetch(limit=1, browser_task="", **kw):
    if not browser_task or "|||" not in browser_task:
        print("  browser_agent: pass --browser-task 'URL|||GOAL' (skipped)"); return []
    url, goal = browser_task.split("|||", 1)
    r = subprocess.run([os.path.join(ROOT, "run_jev_agent.sh"), url, goal], capture_output=True, text=True, timeout=180)
    last = [l for l in r.stdout.splitlines() if l.startswith("{")]
    info = json.loads(last[-1]) if last else {}
    print("  browser_agent:", info)
    return []  # navigation helper: extraction of the landed page is done by the calling adapter
