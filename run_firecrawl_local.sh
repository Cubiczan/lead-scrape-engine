#!/bin/bash
# Firecrawl Local (free, MIT, one Rust binary): Firecrawl v2 API on 127.0.0.1:3002, nothing sent to Firecrawl Cloud.
# --allow-private is needed only because this box's DNS answers with 198.18.x fake-IPs for public hosts.
export FIRECRAWL_CLOUD=off FIRECRAWL_LOCAL_HOME="$(cd "$(dirname "$0")" && pwd)/cache/firecrawl-home"
mkdir -p "$FIRECRAWL_LOCAL_HOME"
exec ${FIRECRAWL_BIN:-$HOME/.cargo/bin/firecrawl-local} serve --allow-private
