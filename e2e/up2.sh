#!/bin/bash
D=/tmp/claude-0/s/774633803909/scratchpad/e2e; R=${R:-/home/user/fanfic_fix}
pkill -f "mock-ollama.mjs --port 11555" ; pkill -f "mock-anthropic.mjs --port 11666"; pkill -f "server.mjs --port 8788"; sleep 0.5
nohup node $R/test/mock-ollama.mjs --port 11555 --delay ${DELAY:-30} > $D/ollama.log 2>&1 &
nohup node $R/test/mock-anthropic.mjs --port 11666 --delay ${DELAY:-30} > $D/anth.log 2>&1 &
sleep 0.5
nohup env -u ANTHROPIC_BASE_URL -u ANTHROPIC_API_KEY node $R/server.mjs --port 8788 --env $D/.env > $D/server.log 2>&1 &
sleep 1.2
cat $D/server.log | head -20
