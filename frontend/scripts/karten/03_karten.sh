#!/bin/sh
# Schritt 3: TopoJSON-Zwischenstände nach .arbeit/zw/ (alle Flächen aus VG250_GEM
# aufgelöst, damit Gemeinde-, Einheits-, Kreis- und Gebietsgrenzen dieselben
# Bögen teilen und exakt aufeinanderliegen).
#
# Vereinfachung (Visvalingam, interval = Toleranz in Metern):
#   UEBERSICHT_M      Übersicht (~1000 px über ~340 km => ~340 m/px)
#   je Gebiet G:I:N   I = Gemeinden des Gebiets (~0,6 px bei 1000 px Ausschnittsbreite),
#                     N = nicht erfasste Nachbargemeinden („nah"), gröber.
#   Bögen, die ein Gebiet mit einer Nachbargemeinde teilt, bekommen die feinere
#   Toleranz (mapshaper -simplify variable nimmt je Bogen das Minimum).
set -eu
ARB="$(cd "$(dirname "$0")" && pwd)/.arbeit"
SRC="$ARB/roh/vg250_ebenen_0101"
MS="$ARB/tools/node_modules/.bin/mapshaper"
ZW="$ARB/zw"
UEBERSICHT_M=${UEBERSICHT_M:-350}
GEBIETE_TOL=${GEBIETE_TOL:-"osnabrueck:60:400 sh:75:800 friesland:35:150 emsland:55:250 pinneberg:30:150 steinburg:45:500 aurich:40:200"}
# Erweiterung des Gebietsausschnitts für die Vorauswahl der Nachbarn (je Seite,
# Anteil von Breite/Höhe); die genaue Auswahl (+25 % je Seite) trifft Schritt 4.
VORAUSWAHL=0.45
HELGOLAND=01056025

# Basis: SH, HH, NI, HB, NRW, MV; nur Landflächen (GF=4), WGS84, Zuordnung angehängt
"$MS" "$SRC/VG250_GEM.shp" encoding=utf8 \
  -filter "['01','02','03','04','05','13'].indexOf(SN_L)>-1 && GF==4" \
  -proj wgs84 \
  -each "KRS=AGS.slice(0,5), LAND=AGS.slice(0,2)" \
  -filter-fields AGS,GEN,BEZ,KRS,LAND \
  -join "$ZW/gem_zuordnung.csv" keys=AGS,ags string-fields=ags fields=gebiet,einheit,kreis_facette,kontext \
  -each "gebiet=gebiet||null, einheit=einheit||null, kreis_facette=kreis_facette||null, kontext=kontext=='1'" \
  -o "$ZW/gem_alle.json" format=geojson precision=0.000001 force

# Bounding Box je Gebiet (ohne Helgoland) in Grad
"$MS" -i "$ZW/gem_alle.json" \
  -filter "!!gebiet && AGS!='$HELGOLAND'" \
  -dissolve gebiet \
  -each "x0=this.bounds[0], y0=this.bounds[1], x1=this.bounds[2], y1=this.bounds[3]" \
  -o "$ZW/gebiet_bbox.json" format=json force

# Übersicht: Länder, Gebiete, Klickflächen, Nachbarländer.
# Die Klickfläche eines Gebiets umfasst seine Suchkreise samt Kontext-Gemeinden
# (etwa den ganzen Kreis Pinneberg um Uetersen), die sichtbare Gebietsfläche nur
# die erfassten Gemeinden. Gebietsgemeinden außerhalb der vier Nordländer
# blieben drin, damit sie in der Gebietsfläche nicht fehlen; die Länderflächen
# kommen nur aus den vier Nordländern.
NORDLAND="['01','02','03','04'].indexOf(LAND)>-1"
"$MS" -i "$ZW/gem_alle.json" name=gem \
  -filter "$NORDLAND || !!gebiet" target=gem \
  -simplify interval=$UEBERSICHT_M keep-shapes \
  -filter "$NORDLAND" target=gem + name=laender \
  -dissolve LAND target=laender \
  -filter "!!gebiet && AGS!='$HELGOLAND'" target=gem + name=klickflaechen \
  -dissolve gebiet target=klickflaechen \
  -filter "!!gebiet && !kontext && AGS!='$HELGOLAND'" target=gem + name=gebiete \
  -dissolve gebiet target=gebiete \
  -o "$ZW/uebersicht_basis.topo.json" format=topojson target=laender,klickflaechen,gebiete quantization=100000 force
"$MS" "$SRC/VG250_LAN.shp" encoding=utf8 \
  -filter "['01','02','03','04'].indexOf(SN_L)==-1 && GF==4" \
  -proj wgs84 -clip bbox=5.4,51.0,12.4,55.4 \
  -each "name=GEN" -filter-fields name \
  -simplify interval=$UEBERSICHT_M keep-shapes \
  -o "$ZW/nachbarlaender.topo.json" format=topojson quantization=100000 force

# Je Gebiet: Gemeinden des Gebiets (fein) + Nachbarn im erweiterten Ausschnitt (grob)
for T in $GEBIETE_TOL; do
  G=${T%%:*}; R=${T#*:}; I=${R%%:*}; N=${R##*:}
  BOX=$(node -e '
    const [f, g, a] = process.argv.slice(1);
    const r = JSON.parse(require("fs").readFileSync(f, "utf8")).find((x) => x.gebiet === g);
    const dx = (r.x1 - r.x0) * a, dy = (r.y1 - r.y0) * a;
    console.log([r.x0 - dx, r.y0 - dy, r.x1 + dx, r.y1 + dy].map((v) => v.toFixed(5)).join(" "));
  ' "$ZW/gebiet_bbox.json" "$G" "$VORAUSWAHL")
  set -- $BOX
  # Kreis-Facetten (überdecken die Einheiten darunter) nur, wo das Gebiet eine hat
  if grep -q ",$G,[^,]*,[^,]" "$ZW/gem_zuordnung.csv"; then
    KREIS_TEIL='-filter !!kreis_facette target=gemeinden + name=e2 -dissolve kreis_facette copy-fields=gebiet target=e2 -rename-fields facette=kreis_facette target=e2 -merge-layers target=e1,e2 name=einheiten force'
  else
    KREIS_TEIL='-rename-layers einheiten target=e1'
  fi
  IM_GEBIET="gebiet=='$G'"
  NACHBAR="!einheit && this.bounds[2]>$1 && this.bounds[0]<$3 && this.bounds[3]>$2 && this.bounds[1]<$4"
  "$MS" -i "$ZW/gem_alle.json" name=gem \
    -filter "AGS!='$HELGOLAND' && (($IM_GEBIET) || ($NACHBAR))" target=gem \
    -simplify variable interval="$IM_GEBIET ? $I : $N" keep-shapes \
    -filter "$IM_GEBIET" target=gem + name=gemeinden \
    -filter "!kontext" target=gemeinden + name=gebiete \
    -dissolve gebiet target=gebiete \
    -filter "!!einheit" target=gemeinden + name=e1 \
    -dissolve einheit copy-fields=gebiet target=e1 \
    -rename-fields facette=einheit target=e1 \
    $KREIS_TEIL \
    -join "$ZW/einheiten.csv" keys=facette,facette string-fields=schluessel target=einheiten \
    -filter-fields facette,gebiet,typ,ebene,schluessel target=einheiten \
    -o "$ZW/gebiet-$G.topo.json" format=topojson target=gem,einheiten,gebiete quantization=100000 force
done
ls -la "$ZW"/*.topo.json
