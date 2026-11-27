#!/bin/sh
# Baut die Kartendateien für „Mein Gebiet" neu (frontend/public/karten/*.json).
# Aufruf vom Repo-Root:  sh frontend/scripts/karten/bauen.sh
# Voraussetzungen: node, npm, python3, curl, unzip. Alles Heruntergeladene und
# alle Zwischenstände liegen in .arbeit/ (gitignored).
set -eu
HIER="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HIER/../../.." && pwd)"
ARB="$HIER/.arbeit"
URL=https://daten.gdz.bkg.bund.de/produkte/vg/vg250_ebenen_0101/aktuell/vg250_01-01.utm32s.shape.ebenen.zip

# Werkzeuge, exakt gepinnt, nur in .arbeit/tools (nicht im package.json des Frontends)
PINS="mapshaper@0.6.121 topojson-client@3.1.0 d3-geo@3.1.1 polylabel@2.1.0"
mkdir -p "$ARB/tools"
ok=ja
for p in $PINS; do
  n=${p%@*}; v=${p##*@}
  ist=$(node -p "try{require('$ARB/tools/node_modules/$n/package.json').version}catch(e){''}")
  [ "$ist" = "$v" ] || ok=nein
done
if [ $ok = nein ]; then
  [ -f "$ARB/tools/package.json" ] || printf '{"name":"karten-werkzeuge","private":true}\n' > "$ARB/tools/package.json"
  (cd "$ARB/tools" && npm i --save-exact --no-audit --no-fund $PINS)
fi

# Quelle: BKG VG250 Ebenen, Stand 01.01.2026 (untrusted, md5 geprüft)
mkdir -p "$ARB/roh/live" "$ARB/zw" "$ARB/kontrolle"
if [ ! -f "$ARB/roh/vg250_ebenen_0101/VG250_GEM.shp" ]; then
  (
    cd "$ARB/roh"
    curl -sSfLO "$URL" && curl -sSfLO "$URL.md5"
    soll=$(cut -d' ' -f1 vg250_01-01.utm32s.shape.ebenen.zip.md5)
    ist=$(md5 -q vg250_01-01.utm32s.shape.ebenen.zip 2>/dev/null || md5sum vg250_01-01.utm32s.shape.ebenen.zip | cut -d' ' -f1)
    [ "$soll" = "$ist" ] || { echo "md5 stimmt nicht" >&2; exit 1; }
    unzip -q -o vg250_01-01.utm32s.shape.ebenen.zip
  )
fi
# Optional: Mitgliedsgemeinden der Ämter laut Pipeline (nur Abgleich, keine Geometrie)
curl -sSfL -o "$ARB/roh/live/raete.json" https://storage.googleapis.com/example-ratsmonitor-data/data/raete.json \
  || echo "raete.json nicht geladen, Abgleich nutzt den letzten Stand oder entfällt"

sh "$HIER/01_attribute.sh"
python3 -I "$HIER/02_zuordnung.py" "$REPO" "$ARB"
sh "$HIER/03_karten.sh"
node "$HIER/04_ausgabe.mjs" "$ARB" "$REPO/frontend/public/karten"
