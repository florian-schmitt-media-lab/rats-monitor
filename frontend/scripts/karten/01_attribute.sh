#!/bin/sh
# Schritt 1: Attributtabellen aus VG250 als JSON nach .arbeit/zw/.
#   GEM: die vier Nordländer (01 SH, 02 HH, 03 NI, 04 HB) und 05 NRW (Nachbar
#        des Gebiets Osnabrück), für die Zuordnung
#   VWG: die vier Nordländer
#   KRS: zusätzlich 05 NRW und 13 MV (Kreisnamen der Nachbarn)
#   PK: Ortspunkte (Hamburg, Bremen in der Übersicht)
set -eu
ARB="$(cd "$(dirname "$0")" && pwd)/.arbeit"
SRC="$ARB/roh/vg250_ebenen_0101"
MS="$ARB/tools/node_modules/.bin/mapshaper"
NORD="['01','02','03','04'].indexOf(SN_L)>-1"
mkdir -p "$ARB/zw"
for T in "GEM:$NORD || SN_L=='05'" "VWG:$NORD"; do
  L=${T%%:*}; F=${T#*:}
  "$MS" "$SRC/VG250_$L.shp" encoding=utf8 -filter "$F" \
    -filter-fields AGS,ARS,GEN,BEZ,GF,SN_L,SN_K,SN_V1,SN_V2,SN_G,BEM \
    -o "$ARB/zw/attr_$L.json" format=json force
done
"$MS" "$ARB/roh/vg250_ebenen_0101/VG250_KRS.shp" encoding=utf8 -filter "['01','02','03','04','05','13'].indexOf(SN_L)>-1" \
  -filter-fields AGS,ARS,GEN,BEZ,GF,SN_L,SN_K,SN_V1,SN_V2,SN_G,BEM \
  -o "$ARB/zw/attr_KRS.json" format=json force
"$MS" "$SRC/VG250_PK.shp" encoding=utf8 -filter "['01','02','03','04'].indexOf(AGS.slice(0,2))>-1" \
  -filter-fields AGS,ARS,GEN,BEZ,OTL,LAT_DEZ,LON_DEZ -o "$ARB/zw/attr_PK.json" format=json force
