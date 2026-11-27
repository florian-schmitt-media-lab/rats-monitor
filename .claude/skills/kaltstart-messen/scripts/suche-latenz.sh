#!/bin/bash
# Latenz des Such-Dienstes für ECHTE Nutzer-Suchen (ohne die Abo-Läufe mit
# limit=500) aus Cloud Logging: Anzahl, p50, p90, Anteil über 5 s, und die
# langsamen Aufrufe einzeln (Kaltstarts sind die mit 10-20 s).
# Aufruf: suche-latenz.sh [tage=14]
set -euo pipefail
F="resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"ratsmonitor-search\" AND NOT httpRequest.requestUrl:\"limit=500\" AND (httpRequest.requestUrl:\"/search\" OR httpRequest.requestUrl:\"/warmup\")"
gcloud logging read "$F" --project example-gcp-project --freshness="${1:-14}d" --limit 5000 \
  --format='value(timestamp,httpRequest.latency,httpRequest.requestUrl)' \
  | python3 -c "
import sys
rows=[]
for l in sys.stdin:
  p=l.rstrip('\n').split('\t')
  if len(p)<3 or not p[1]: continue
  pfad=p[2].split('.run.app')[-1].split('?')[0]
  rows.append((p[0],float(p[1].rstrip('s')),pfad))
for art in ('/search','/warmup'):
  l=sorted(r[1] for r in rows if r[2]==art)
  if l: print(f'{art}: n={len(l)} p50={l[len(l)//2]:.2f}s p90={l[int(len(l)*.9)]:.2f}s ueber5s={sum(x>5 for x in l)}')
print('langsam (>5 s):')
for t,s,a in sorted(rows):
  if s>5: print(f'  {t[:19]} {s:5.1f}s {a}')"
