#!/bin/sh
# Apre il pannello del vault: avvia il server se non è già attivo, poi apre il browser.
cd "$(dirname "$0")/../.." || exit 1
if ! curl -s -o /dev/null http://localhost:8787/; then
  nohup python3 .claude/pannello/server.py --no-browser > .claude/pannello/server.log 2>&1 &
  for i in 1 2 3 4 5 6 7 8 9 10; do curl -s -o /dev/null http://localhost:8787/ && break; sleep 0.3; done
fi
xdg-open http://localhost:8787 >/dev/null 2>&1 &
