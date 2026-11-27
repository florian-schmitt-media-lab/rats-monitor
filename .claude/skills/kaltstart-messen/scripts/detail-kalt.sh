#!/bin/bash
# Erste Erzeugung von Detailseiten (ISR auf Abruf): ruft N zufällige, sehr
# wahrscheinlich nie besuchte Vorlagen auf und misst die Zeit bis zum ersten
# Byte. Die erste Zeile nach einem Deploy oder langer Pause ist die kalte
# Instanz, die folgenden die warme.
# Aufruf: detail-kalt.sh [anzahl=8] [basis-url]
set -euo pipefail
N=${1:-8}
[[ "$N" =~ ^[0-9]+$ ]] || { echo "anzahl muss eine Zahl sein" >&2; exit 2; }
B=${2:-https://ratsmonitor.example.org}
FE="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)/frontend"
# Das Cookie geht über eine Datei an curl, nicht über die Kommandozeile: dort
# stünde es für jeden Prozess auf dem Rechner lesbar in `ps`.
HDR=$(mktemp); chmod 600 "$HDR"; trap 'rm -f "$HDR"' EXIT
printf 'Cookie: rm_user=%s\n' "$(cd "$FE" && node scripts/abnahme-cookie.mjs)" > "$HDR"
curl -s https://storage.googleapis.com/example-ratsmonitor-data/data/explorer-aktuell.json \
  | python3 -c "
import json,sys,random; r=json.load(sys.stdin)['records']
for v in random.sample(r,int(sys.argv[1])):
  s,i=v['id'].split(':',1); print(f'/vorlage/{s}/{i}')" "$N" \
  | while read -r p; do
      # Die Id kommt aus den Daten: nie in den -w-Format-String, sonst läse curl
      # ein "%" darin als Platzhalter.
      printf '%s %s\n' "$(curl -s -o /dev/null -H @"$HDR" -w '%{http_code} %{time_starttransfer}' "$B$p")" "$p"
    done
