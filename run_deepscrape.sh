#!/bin/bash
# Start DeepScrape locally (http://127.0.0.1:3000) for self-healing CSS extraction (/api/extract-auto) and changeTracking.
# LLM: OpenRouter FREE model (selector derivation happens once per page type). Keys read from files, never echoed.
HERE="$(cd "$(dirname "$0")" && pwd)"
TOK=/home/box/.secrets/deepscrape-local.token
[ -f "$TOK" ] || (umask 077; python3 -c "import secrets;print(secrets.token_hex(24))" > "$TOK")
cd "$HERE/vendor_deepscrape"
export API_KEY="$(cat $TOK)" PORT=3000 HOST=127.0.0.1 NODE_ENV=production CACHE_ENABLED=true
# NVIDIA NIM free-tier OpenAI-compatible endpoint (OpenRouter free models hit their daily cap)
export OPENAI_BASE_URL=${DEEPSCRAPE_LLM_URL:-https://integrate.api.nvidia.com/v1} OPENAI_MODEL=${DEEPSCRAPE_MODEL:-google/gemma-3-12b-it}
export OPENAI_API_KEY="$(cat ${DEEPSCRAPE_LLM_KEYFILE:-/home/box/.secrets/nvidia-nim.key})"
# local redis-server from redislite (venv) for the selector cache
RS=$(ls $HERE/venv/lib/python3*/site-packages/redislite/bin/redis-server 2>/dev/null | head -1)
[ -n "$RS" ] && ! (echo PING | timeout 1 bash -c "cat > /dev/tcp/127.0.0.1/6379") 2>/dev/null && "$RS" --port 6379 --bind 127.0.0.1 --save "" --daemonize yes --dir "$HERE/cache" >/dev/null
# box DNS returns 198.18.x fake-IPs for every host, so the SSRF guard must allow them (server binds 127.0.0.1 + API key only)
export ALLOW_PRIVATE_NETWORK_SCRAPE=true RATE_LIMIT_DISABLE=true REDIS_HOST=127.0.0.1 REDIS_PORT=6379
exec npx ts-node -T src/index.ts
