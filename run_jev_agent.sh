#!/bin/bash
# Usage: ./run_jev_agent.sh URL "GOAL"   -- optional browser_agent fallback (TypeSafe Jev + own headless Chrome)
# Starts an ISOLATED headless Chrome on port 9333 (own profile) so it never touches other agents' browsers.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
PORT=${JEV_CDP_PORT:-9333}
if ! curl -s "http://127.0.0.1:$PORT/json/version" >/dev/null; then
  google-chrome --headless=new --remote-debugging-port=$PORT --user-data-dir="$HERE/browser_agent_profile" \
    --no-first-run --no-default-browser-check --window-size=1120,780 about:blank >/dev/null 2>&1 &
  echo $! > "$HERE/browser_agent_profile/chrome.pid"; sleep 3
fi
export BU_NAME=scrape-engine BU_CDP_URL="http://127.0.0.1:$PORT" BH_UPDATE_CHECK=0
export TYPESAFE_API_KEY="$(cat /home/box/.secrets/typesafe.key)"   # never echoed
export TYPESAFE_MODEL=${TYPESAFE_MODEL:-jev-latest}
export TEXT_MODEL_API_KEY="$(cat /home/box/.secrets/openrouter.key 2>/dev/null || true)"  # only used on TYPE_TEXT
export TEXT_MODEL_BASE_URL=https://openrouter.ai/api/v1 TEXT_MODEL=inception/mercury-2.5 TEXT_MODEL_REASONING=none
cd "$HERE/vendor_jev-ultrafast"
exec .venv/bin/python "$HERE/jev_agent_task.py" --url "$1" --goal "$2"
