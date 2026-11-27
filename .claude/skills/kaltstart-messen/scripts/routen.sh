#!/bin/bash
# Misst jede Route der Live-Seite zweimal hintereinander (1 = kalt, 2 = warm).
# Ausgabe je Zeile: <lauf> <route> <status> <ttfb s> <gesamt s> <bytes>.
# Aufruf: routen.sh [basis-url] [slug] [gebiet]
#   basis-url  Default: Produktionsdomain
#   slug       Kommune für die Beispiel-Routen; Default: die erste im Index
#              mit PDF-Ansicht (keine feste Kommune, die aus der Registry
#              fallen kann)
#   gebiet     Gebiets-Schlüssel der Explorer-API (frontend/lib/regionen.ts,
#              GebietKey, kein Slug); Default: STANDARD_GEBIET
set -euo pipefail
B=${1:-https://ratsmonitor.example.org}
WUNSCH_SLUG=${2:-}
GEBIET=${3:-osnabrueck}
FE="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)/frontend"
# Das Cookie geht über eine Datei an curl, nicht über die Kommandozeile: dort
# stünde es für jeden Prozess auf dem Rechner lesbar in `ps`.
HDR=$(mktemp); chmod 600 "$HDR"; trap 'rm -f "$HDR"' EXIT
printf 'Cookie: rm_user=%s\n' "$(cd "$FE" && node scripts/abnahme-cookie.mjs)" > "$HDR"
GCS=https://storage.googleapis.com/example-ratsmonitor-data/data
# Beispiel-Ids frisch aus den Daten, damit keine tote Id eine 404 misst.
read -r VSLUG VSRC PDF STADT < <(curl -s "$GCS/explorer-aktuell.json" | WUNSCH_SLUG="$WUNSCH_SLUG" python3 -c "
import json,os,sys; w=os.environ.get('WUNSCH_SLUG')
r=[x for x in json.load(sys.stdin)['records'] if x.get('pdf_view_url') and (not w or x['slug']==w)][0]
s,i=r['id'].split(':',1); print(s,i,r['pdf_view_url'].split('/example-ratsmonitor-data/')[1],(r.get('stadt') or '').replace(' ','_'))")
STADT=${STADT//_/ }
PID=$(curl -s "$GCS/personen-index.json" | STADT="$STADT" python3 -c "
import json,os,sys; st=os.environ.get('STADT') or ''
p=[x for x in json.load(sys.stdin) if x.get('aktuell')]
print(next((x['canonical_id'] for x in p if st and any(st in k for k in x.get('kommunen') or [])), p[0]['canonical_id']))")
GID=$(curl -s "$GCS/gremien.json" | VSLUG="$VSLUG" python3 -c "
import json,os,sys; print((json.load(sys.stdin).get(os.environ['VSLUG']) or [{'id': ''}])[0]['id'])")
URLS=(
  "/" "/explorer" "/api/explorer-aktuell/$GEBIET/0" "/api/explorer-archiv/$GEBIET/0"
  "/api/gebiet-daten" "/gebiet" "/personen" "/personen?p=$PID" "/person/$PID"
  "/gremium/$VSLUG/$GID" "/vorlage/$VSLUG/$VSRC" "/pdf?src=$PDF"
  "/themen" "/themen-monitoring" "/api/auth/me" "/api/preferences"
)
for u in "${URLS[@]}"; do
  for i in 1 2; do
    printf '%s %-58s %s\n' "$i" "$u" "$(curl -s -o /dev/null -H @"$HDR" \
      -w '%{http_code} %{time_starttransfer} %{time_total} %{size_download}' "$B$u")"
  done
done
