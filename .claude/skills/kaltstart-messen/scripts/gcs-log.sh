#!/bin/bash
# Zeigt die [gcs-laden]-Zeilen (lib/ladezeit.ts) der letzten Minuten aus dem
# Vercel-Log: welche Datei wie lange lud und wie alt der Prozess war.
# "prozess 0.5 s" heißt: kalte Instanz. Liegt die Gesamtzeit einer Antwort weit
# über der längsten Ladezeit, steckt der Rest im Rendern, nicht im Laden.
# Aufruf: gcs-log.sh [seit=10m]
set -euo pipefail
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)/frontend"
vercel logs --environment production --since "${1:-10m}" --no-branch --json -n 500 2>/dev/null \
  | python3 -c "
import json,sys
seen=set()
for l in sys.stdin:
  try: d=json.loads(l)
  except ValueError: continue
  for x in d.get('logs') or []:
    m=x.get('message','')
    k=(d.get('requestPath'),m)
    if '[gcs-laden]' in m and k not in seen:
      seen.add(k); print(d.get('requestPath'), m)"
