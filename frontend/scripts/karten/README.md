# Karten für „Mein Gebiet"

Baut die statischen Kartendateien in `frontend/public/karten/`:

- `<gebiet>.json` je Gebiet (`osnabrueck`, `sh`, `friesland`, `emsland`, `pinneberg`, `steinburg`, `aurich`):
  Gebietsumriss, Einheiten (Facetten) mit Mitgliedern, Mitgliedsgemeinden der Samtgemeinden/Ämter/Verwaltungsgemeinschaften,
  Kreis- und Landesgrenzen ringsum (`umgebung`, nur Linien) und nicht erfasste Gemeinden (`nah`).
- `uebersicht.json`: Länder als Hintergrund, alle Gebiete mit Klickfläche (der ganze Kreis des Gebiets samt
  Kontext-Gemeinden), Hamburg und Bremen.

Projiziert (Web-Mercator, planar), 1000 Einheiten breit, Koordinaten mit einer Nachkommastelle, `d` als SVG-Pfad.

## Quelle und Lizenz

- **BKG VG250, Ebenen-Variante**, Gebietsstand **01.01.2026**
  (`https://daten.gdz.bkg.bund.de/produkte/vg/vg250_ebenen_0101/aktuell/vg250_01-01.utm32s.shape.ebenen.zip`, md5 geprüft).
- Lizenz **Datenlizenz Deutschland Namensnennung 2.0 (dl-de/by-2-0)**.
- Quellenvermerk, steht in `quelle` jeder Datei und gehört sichtbar an jede Karte: **„© GeoBasis-DE / BKG (2026), Daten verändert"** (dl-de/by-2-0 verlangt einen Hinweis auf Veränderungen; die Flächen sind vereinfacht, projiziert und in SVG-Pfade umgerechnet).
- Genutzt: GEM (Gemeinden, Landflächen GF=4), VWG (Samtgemeinden/Ämter), KRS (Kreisnamen), PK (Ortspunkte), LAN (Nachbarländer).
  Alle Flächen (Einheiten, Kreise, Gebiete, Länder) sind aus den Gemeinden aufgelöst und teilen ihre Bögen.

## Neu bauen

Vom Repo-Root:

```
sh frontend/scripts/karten/bauen.sh
```

Braucht `node`, `npm`, `python3`, `curl`, `unzip`. Alles Heruntergeladene und alle Zwischenstände liegen in
`frontend/scripts/karten/.arbeit/` (gitignored): `roh/` (VG250, nur wenn es fehlt; `live/raete.json` aus dem Daten-Bucket),
`tools/` (exakt gepinnt: mapshaper 0.6.121, topojson-client 3.1.0, d3-geo 3.1.1, polylabel 2.1.0; nicht im
`package.json` des Frontends), `zw/` (Zwischenstände, u. a. `zuordnung.json`), `kontrolle/` (Kontroll-SVGs je Gebiet,
grau = `nah`, grün gestrichelt = `breite`×`hoehe`).

| Schritt | liest | macht |
|---|---|---|
| `01_attribute.sh` | VG250 | Attributtabellen GEM (Nordländer und NRW), VWG, KRS, PK als JSON |
| `02_zuordnung.py` (`python3 -I`) | `frontend/lib/regionen.ts` (REGIONEN, `*_PLATZHALTER`), `frontend/lib/filter-sort.ts` (SAMTGEMEINDEN), optional `adapter_allrisnet.py` (CITIES per `ast`, ohne Ausführung: Verwaltungsgemeinschaften), `raete.json` (Amtsmitglieder) | Facetten auf VG250-Flächen abbilden, nicht raten; Lücken stehen in `zw/zuordnung.json` unter `nicht_gefunden` |
| `03_karten.sh` | VG250 GEM (SH, HH, NI, HB, NRW, MV), LAN | vereinfachte TopoJSON-Zwischenstände je Gebiet und für die Übersicht |
| `04_ausgabe.mjs` | Zwischenstände, `regionen.ts`, `filter-sort.ts` | projizierte JSON-Dateien, Kontroll-SVGs, Selbstprüfung |

Die Selbstprüfung bricht ab (Exit 1), wenn eine Facette aus `REGIONEN`/`GEBIET_FACETTEN` keine Einheit hat, ein Mitglied der
SAMTGEMEINDEN keinen Gemeinde-Pfad oder eine Datei das Budget reißt.

## Neues Gebiet

Die Gebietsliste steht in drei Skripten und muss zu `GEBIETE`/`GEBIETS_LABEL` in `frontend/lib/regionen.ts` passen:

- `02_zuordnung.py`: `GEBIETE`, `GEBIETS_LABEL`, `SUCHKREISE` (Kreisschlüssel des Gebiets), `NACHBARKREISE`
  (Treffer werden markiert), `PLATZHALTER_JE_GEBIET` (Name der `*_PLATZHALTER`-Konstante).
- `03_karten.sh`: Eintrag in `GEBIETE_TOL`.
- `04_ausgabe.mjs`: `GEBIETE`, `PLATZHALTER` (Präfix der Konstante), `FARBE` (nur Kontroll-SVG der Übersicht).

`lib/karten-dateien.test.ts` liest die Gebiete aus `regionen.ts` und wird rot, bis die Karte neu gebaut ist.

## Toleranzen

Visvalingam-Vereinfachung, Angabe in Metern (`interval`). Per Env überschreibbar:

- `UEBERSICHT_M` (Standard 350): Übersicht, etwa 1 Einheit bei rund 340 km Kartenbreite.
- `GEBIETE_TOL` (Standard `osnabrueck:60:400 sh:75:800 friesland:35:150 emsland:55:250 pinneberg:30:150 steinburg:45:500 aurich:40:200`),
  je Gebiet `gebiet:I:N`: `I` für die Gemeinden des Gebiets (etwa 0,6 bis 0,8 Einheiten), `N` gröber für die Nachbarn in `nah`.
  Bögen, die eine Gebietsgemeinde mit einer Nachbargemeinde teilt, bekommen die feinere Toleranz, die Grenzen liegen also exakt aufeinander.

Kleine Inseln und Halligen bleiben erhalten (`keep-shapes`).

## Budget

- je Gebiet höchstens 200 KB (unkomprimiert, mit `nah`), Übersicht höchstens 120 KB.
- Reißt ein Gebiet das Budget, zuerst `N` (Nachbarn) gröber stellen, dann `I`.

## Regeln der Auswahl

- `nah`: Gemeinden ohne eigene Facette, die man vorschlagen kann. Aus Nachbarkreisen und über Ländergrenzen hinweg alle, deren
  bbox den um 25 % je Seite erweiterten Ausschnitt schneidet; im Gebiet selbst alle, die nur über eine Kreis-Facette oder gar
  nicht erfasst sind (`imGebiet: true`). Gemeinden mit eigener Facette oder als Mitglied einer erfassten Samtgemeinde, eines
  Amts oder einer Verwaltungsgemeinschaft (auch in einem anderen Gebiet) stehen nicht in `nah`. Weit abgesetzte Teilflächen
  (Neuwerk/Scharhörn bei Hamburg) fallen weg. `grenzt`: ein Eckpunkt liegt höchstens 6 Einheiten vom Gebietsumriss.
- Mitglieder weit außerhalb (`FERNE_MITGLIEDER` in `02_zuordnung.py`, heute leer) bekommen keine Fläche, nur `ausserhalb` mit ihrem Kreis; die App zeigt sie als
  Schalter. Der AGS steht zur Prüfung dabei, der Bau bricht ab, wenn VG250 ihn nicht kennt.
- Helgoland bleibt überall draußen (rund 60 km vor der Küste), auch aus dem Umriss und der Fläche des Kreises Pinneberg.
- Ausschnitt eines Gebiets: alle Gemeinden des Gebiets (auch Kontext-Gemeinden wie im Landkreis Emsland oder im Kreis
  Pinneberg) plus 4 % Rand.
- Gemeinden außerhalb der Kreise eines Gebiets (heute keine) findet
  `02_zuordnung.py` über `NACHBARKREISE`, nie über `SUCHKREISE`: ein Suchkreis machte alle übrigen Gemeinden des Kreises zu
  Kontext-Gemeinden und zöge den Ausschnitt auf. So bekommt nur die gelistete Facette eine Fläche, der Rest des Kreises
  steht in `nah`. In der Übersicht zählt sie zur Gebietsfläche, die Länderflächen bleiben die vier Nordländer.
- Inseln eines Kreises gehören zum Gebiet, auch wenn sie nicht erfasst sind (Juist, Baltrum und die Nordseeinsel Memmert
  im Landkreis Aurich, `imGebiet: true`), sie liegen im Umriss.
