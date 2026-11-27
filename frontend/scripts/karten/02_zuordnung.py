"""Schritt 2: Top-Facetten des Ratsmonitors auf VG250-Flächen abbilden.

Liest
  - frontend/lib/regionen.ts      (REGIONEN, *_PLATZHALTER, GEBIET_FACETTEN-Logik)
  - frontend/lib/filter-sort.ts   (SAMTGEMEINDEN mit Mitgliedern)
  - optional adapter_allrisnet.py (CITIES: Mitglieder der Verwaltungsgemeinschaften, per ast, ohne Ausführung)
  - zw/attr_{GEM,VWG,KRS}.json    (aus Schritt 1)
  - optional roh/live/raete.json  (Mitgliedsgemeinden der Ämter laut Pipeline-Daten)
schreibt (alles in .arbeit/zw/)
  - zuordnung.json                (je Gebiet je Facette: typ, Schlüssel, Mitglieder)
  - gem_zuordnung.csv             (je Gemeinde: gebiet, einheit, kreis_facette; für Schritt 3)

Grundsatz: nicht raten. Ein Name wird zuerst in den Suchkreisen des Gebiets
gesucht, danach in den Nachbarkreisen (Treffer dann markiert); mehrdeutig oder
gar nicht gefunden landet er in `nicht_gefunden`.

Aufruf: python3 -I 02_zuordnung.py <repo> <arbeitsordner .arbeit>
"""

import ast
import csv
import json
import re
import sys
from pathlib import Path

REPO = Path(sys.argv[1])
GEO = Path(sys.argv[2])
ZW = GEO / "zw"
OUT = GEO / "zw"

# ---------------------------------------------------------------------------
# Gebiets-Konfiguration: Suchkreise (Primär) und Nachbarkreise (Treffer markiert)
# ---------------------------------------------------------------------------
GEBIETE = ["osnabrueck", "sh", "friesland", "emsland", "pinneberg", "steinburg", "aurich"]
GEBIETS_LABEL = {
    "osnabrueck": "Landkreis Osnabrück",
    "sh": "Nordfriesland",
    "friesland": "Friesland/Wilhelmshaven",
    "emsland": "Emsland",
    "pinneberg": "Kreis Pinneberg",
    "steinburg": "Kreis Steinburg",
    "aurich": "Landkreis Aurich",
}
SUCHKREISE = {
    "osnabrueck": ["03404", "03459"],
    "sh": ["01054"],
    "friesland": ["03455", "03405"],
    "emsland": ["03454"],
    "pinneberg": ["01056"],
    "steinburg": ["01061"],
    "aurich": ["03452"],
}
# Eine Facette, die nur in einem Nachbarkreis gefunden wird, bekommt ihre
# Fläche mit dem Hinweis `ausserhalb_suchkreise`. Ein Nachbarkreis macht,
# anders als ein Suchkreis, seine übrigen Gemeinden nicht zu Kontext-Gemeinden
# des Gebiets.
NACHBARKREISE = {
    "osnabrueck": ["03460", "03453", "03454", "03251"],
    "sh": ["01059", "01051", "01058"],
    "friesland": ["03462", "03461", "03451", "03452"],
    "emsland": ["03456", "03457", "03453", "03459"],
    "pinneberg": ["01060", "01061", "02000"],
    "steinburg": ["01051", "01058", "01060", "01056"],
    "aurich": ["03462", "03457", "03402"],
}

# Verwaltungsgemeinschaften (kein VG250-Objekt): aus adapter_allrisnet.CITIES
# (`kommune_default` + `kommune_namen`), gelesen per ast.literal_eval, also ohne
# das Modul auszuführen. Ein Eintrag "Amt X" wird zu allen Gemeinden des
# VG250-Amts aufgelöst und steht als Verwaltungsebene vorn. Fehlt der Adapter
# oder führt er keine Verwaltungsgemeinschaft, bleibt die Tabelle leer; eine
# Facette "Verwaltungsgemeinschaft …" ohne Mitglieder bricht dann unten ab.


def verwaltungsgemeinschaften():
    pfad = REPO / "adapter_allrisnet.py"
    if not pfad.exists():
        return {}
    baum = ast.parse(pfad.read_text(encoding="utf-8"))
    cities = None
    for knoten in baum.body:
        if isinstance(knoten, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "CITIES" for t in knoten.targets):
            cities = knoten.value
    if not isinstance(cities, ast.Dict):
        return {}
    vg = {}
    for wert in cities.values:
        try:
            cfg = ast.literal_eval(wert)
        except ValueError:
            continue  # Eintrag mit berechneten Werten, für die Karte ohne Belang
        stadt = cfg.get("stadt", "")
        if not stadt.startswith("Verwaltungsgemeinschaft "):
            continue
        namen = [cfg.get("kommune_default")] + list(cfg.get("kommune_namen") or ())
        namen = [n for n in namen if n]
        # Verwaltungsebene (Amt) zuerst, Doppelte raus
        namen = sorted(dict.fromkeys(namen), key=lambda n: 0 if n.startswith("Amt ") else 1)
        vg[stadt] = namen
    return vg


VERWALTUNGSGEMEINSCHAFTEN = verwaltungsgemeinschaften()

# Mitglieder, die weit weg vom Gebiet liegen und deshalb bewusst keine Fläche auf
# dessen Karte bekommen (die Einheit risse sonst über das halbe Land). Die App
# zeigt sie als Schalter „liegt im Kreis …".
# (Facette, Mitglied) -> (AGS zur Prüfung, Kreis)
FERNE_MITGLIEDER: dict[tuple[str, str], tuple[str, str]] = {}

# ---------------------------------------------------------------------------
# TypeScript-Quellen lesen (Regex, bewusst eng an die heutige Schreibweise)
# ---------------------------------------------------------------------------

def ts_block(text: str, name: str) -> str:
    m = re.search(r"export const " + re.escape(name) + r"\b[^=]*=\s*\[", text)
    if not m:
        m = re.search(r"const " + re.escape(name) + r"\b[^=]*=\s*\[", text)
    if not m:
        raise SystemExit(f"{name} nicht gefunden")
    i = m.end() - 1
    tiefe = 0
    for j in range(i, len(text)):
        c = text[j]
        if c == "[":
            tiefe += 1
        elif c == "]":
            tiefe -= 1
            if tiefe == 0:
                return text[i : j + 1]
    raise SystemExit(f"{name}: Klammer nicht geschlossen")


regionen_ts = (REPO / "frontend/lib/regionen.ts").read_text(encoding="utf-8")
filter_ts = (REPO / "frontend/lib/filter-sort.ts").read_text(encoding="utf-8")

PLATZHALTER_JE_GEBIET = {
    "sh": "SH_PLATZHALTER",
    "friesland": "FRIESLAND_PLATZHALTER",
    "emsland": "EMSLAND_PLATZHALTER",
    "pinneberg": "PINNEBERG_PLATZHALTER",
    "steinburg": "STEINBURG_PLATZHALTER",
    "aurich": "AURICH_PLATZHALTER",
}


def gruppen_aus_platzhalter(const: str):
    block = ts_block(regionen_ts, const)
    gruppen = []
    # Gruppen beginnen mit titel: "..."; Namen darunter bis zur nächsten Gruppe.
    teile = re.split(r'titel:\s*"', block)[1:]
    for t in teile:
        titel = t.split('"', 1)[0]
        namen = re.findall(r'name:\s*"([^"]+)"', t)
        gruppen.append({"titel": titel, "kommunen": namen})
    return gruppen


def gruppen_osnabrueck():
    block = ts_block(regionen_ts, "REGIONEN")
    gruppen = []
    for t in re.split(r'titel:\s*"', block)[1:]:
        titel = t.split('"', 1)[0]
        kom = re.search(r"kommunen:\s*\[(.*?)\]", t, re.S).group(1)
        gruppen.append({"titel": titel, "kommunen": re.findall(r'"([^"]+)"', kom)})
    return gruppen


def samtgemeinden_app():
    block = ts_block(filter_ts, "SAMTGEMEINDEN")
    sg = {}
    for m in re.finditer(r'top:\s*"([^"]+)",\s*members:\s*\[(.*?)\]', block, re.S):
        sg[m.group(1)] = re.findall(r'"([^"]+)"', m.group(2))
    return sg


GRUPPEN = {"osnabrueck": gruppen_osnabrueck()}
for g, const in PLATZHALTER_JE_GEBIET.items():
    GRUPPEN[g] = gruppen_aus_platzhalter(const)
SG_APP = samtgemeinden_app()

# Pipeline-Daten (optional): Mitgliedsgemeinden je Portal-Facette
DATEN_MITGLIEDER: dict[str, set] = {}
raete_pfad = GEO / "roh/live/raete.json"
if raete_pfad.exists():
    raete = json.loads(raete_pfad.read_text(encoding="utf-8"))
    for r in raete.get("raete", {}).values():
        if r.get("kommune") and r.get("stadt") and r["kommune"] != r["stadt"]:
            DATEN_MITGLIEDER.setdefault(r["stadt"], set()).add(r["kommune"])

# ---------------------------------------------------------------------------
# VG250 laden
# ---------------------------------------------------------------------------

def lade(name):
    return [r for r in json.loads((ZW / f"attr_{name}.json").read_text(encoding="utf-8")) if r["GF"] == 4]


GEM = lade("GEM")
VWG = lade("VWG")
KRS = lade("KRS")
KRS_BY = {r["AGS"]: r for r in KRS}
GEM_BY = {r["AGS"]: r for r in GEM}
for r in GEM:
    r["KRS"] = r["AGS"][:5]
    r["VWG_ARS"] = r["ARS"][:9]
VWG_BY = {r["ARS"]: r for r in VWG}
GEM_JE_VWG: dict[str, list] = {}
for r in GEM:
    GEM_JE_VWG.setdefault(r["VWG_ARS"], []).append(r)


def norm(s: str) -> str:
    s = s.strip().lower()
    s = s.replace("a.t.w.", "am teutoburger wald")
    s = re.sub(r"^(verwaltungsgemeinschaft|samtgemeinde|landkreis|gemeinde|flecken|stadt|kreis|amt)\s+", "", s)
    s = re.sub(r"\s*\([^)]*\)", "", s)
    s = re.sub(r",.*$", "", s)
    s = re.sub(r"\s+(b\.|bei|an der|am|auf)\s.*$", lambda m: m.group(0) if "teutoburger" in m.group(0) else "", s)
    s = re.sub(r"^hallig\s+", "", s)
    s = s.replace("st. ", "sankt ").replace("-", " ")
    return re.sub(r"\s+", " ", s).strip()


def gem_kurz(r):
    return {"name": app_name(r), "vg250_name": r["GEN"], "ags": r["AGS"], "bez": r["BEZ"]}


def app_name(r):
    """Name in der Schreibweise der Pipeline ("Gemeinde X", "Stadt X")."""
    praefix = "Stadt" if r["BEZ"] == "Stadt" else "Gemeinde"
    return f"{praefix} {r['GEN']}"


def suche_gem(name, gebiet, nur_in=None, stadt_bevorzugt=False):
    """-> (treffer|None, status, kandidaten). status: primaer|nachbar|mehrdeutig|fehlt"""
    n = norm(name)
    stufen = [("primaer", nur_in if nur_in is not None else SUCHKREISE[gebiet])]
    if nur_in is None:
        stufen.append(("nachbar", NACHBARKREISE[gebiet]))
    for status, kreise in stufen:
        kand = [r for r in GEM if r["KRS"] in kreise and norm(r["GEN"]) == n]
        if len(kand) > 1 and stadt_bevorzugt:
            st = [r for r in kand if r["BEZ"] == "Stadt"]
            if len(st) == 1:
                kand = st
        if len(kand) == 1:
            return kand[0], status, kand
        if len(kand) > 1:
            return None, "mehrdeutig", kand
    return None, "fehlt", []


def suche_vwg(name, gebiet, bez):
    n = norm(name)
    kand = [r for r in VWG if r["ARS"][:5] in SUCHKREISE[gebiet] and r["BEZ"] == bez and norm(r["GEN"]) == n]
    if len(kand) == 1:
        return kand[0], "primaer"
    return None, ("mehrdeutig" if kand else "fehlt")


def suche_kreis(name, gebiet):
    n = norm(name)
    kand = [KRS_BY[k] for k in SUCHKREISE[gebiet] if norm(KRS_BY[k]["GEN"]) == n and KRS_BY[k]["BEZ"] != "Kreisfreie Stadt"]
    return (kand[0] if len(kand) == 1 else None)


def ordne_mitglied_in_vwg(name, vwg_gems):
    """Name aus den Daten einer Gemeinde des VG250-Amts zuordnen."""
    n = norm(name)
    kand = [r for r in vwg_gems if norm(r["GEN"]) == n]
    if len(kand) == 1:
        return kand[0], "exakt"
    # Rückfall: Präfix in einer Richtung, nur eindeutig
    kand = [r for r in vwg_gems if norm(r["GEN"]).startswith(n) or n.startswith(norm(r["GEN"]))]
    if len(kand) == 1:
        return kand[0], "praefix"
    return None, "fehlt"


# ---------------------------------------------------------------------------
# Zuordnung
# ---------------------------------------------------------------------------
ergebnis = {}
nicht_gefunden = []
quote = {}
gem_einheit: dict[str, dict] = {}  # AGS -> {gebiet, einheit, einheit_typ, kreis_facette}


def setze(ags, gebiet, feld, wert):
    e = gem_einheit.setdefault(ags, {"gebiet": gebiet})
    if e["gebiet"] != gebiet:
        raise SystemExit(f"Gemeinde {ags} in zwei Gebieten: {e['gebiet']} / {gebiet}")
    e.setdefault(feld, []).append(wert)


for gebiet in GEBIETE:
    eintraege = []
    gefunden = 0
    facetten = [(gr["titel"], k) for gr in GRUPPEN[gebiet] for k in gr["kommunen"]]
    m_daten = m_daten_ok = 0
    for gruppe, fac in facetten:
        e = {"facette": fac, "gruppe": gruppe}
        hinweise = []
        mitglieder = []
        if re.match(r"^(Landkreis|Kreis)\s", fac):
            k = suche_kreis(fac, gebiet)
            if not k:
                nicht_gefunden.append({"gebiet": gebiet, "facette": fac, "grund": "kein Kreis dieses Namens in den Suchkreisen"})
                eintraege.append({**e, "typ": "kreis", "ags": None})
                continue
            e.update(typ="kreis", ags=k["AGS"], vg250_name=f"{k['BEZ']} {k['GEN']}")
            mitglieder = [gem_kurz(r) for r in GEM if r["KRS"] == k["AGS"]]
            for r in GEM:
                if r["KRS"] == k["AGS"]:
                    setze(r["AGS"], gebiet, "kreis_facette", fac)
        elif fac.startswith("Samtgemeinde ") or fac.startswith("Amt "):
            bez = "Samtgemeinde" if fac.startswith("Samtgemeinde ") else "Amt"
            v, st = suche_vwg(fac, gebiet, bez)
            if not v:
                nicht_gefunden.append({"gebiet": gebiet, "facette": fac, "grund": f"VWG ({bez}) {st} in den Suchkreisen"})
                eintraege.append({**e, "typ": bez.lower(), "ags": None})
                continue
            e.update(typ=bez.lower(), ags=v["ARS"], schluessel="ARS-VWG (9-stellig)", vg250_name=f"{v['BEZ']} {v['GEN']}",
                     kreis=v["ARS"][:5])
            vgems = sorted(GEM_JE_VWG.get(v["ARS"], []), key=lambda r: r["GEN"])
            # Mitgliedsnamen der App (Samtgemeinden) bzw. der Pipeline-Daten (Ämter)
            app_namen = [m for m in SG_APP.get(fac, []) if m != fac]
            daten_namen = sorted(DATEN_MITGLIEDER.get(fac, set()) - {fac})
            namen = app_namen or daten_namen
            quelle_namen = "filter-sort.SAMTGEMEINDEN" if app_namen else ("raete.json" if daten_namen else None)
            zugeordnet = {}
            for nm in namen:
                m_daten += 1
                r, art = ordne_mitglied_in_vwg(nm, vgems)
                if r:
                    m_daten_ok += 1
                    zugeordnet[r["AGS"]] = (nm, art)
                    continue
                # nicht im VG250-Amt: als angeschlossene Gemeinde im selben Kreis?
                r, st, kand = suche_gem(nm, gebiet, nur_in=[v["ARS"][:5]])
                if r:
                    m_daten_ok += 1
                    vw = VWG_BY.get(r["VWG_ARS"])
                    zugeordnet[r["AGS"]] = (nm, "angeschlossen")
                    hinweise.append(f"{nm}: laut {quelle_namen} beim {fac}, in VG250 aber {vw['BEZ'] if vw else '?'} ({r['AGS']}); als Mitglied geführt")
                else:
                    nicht_gefunden.append({"gebiet": gebiet, "facette": fac, "mitglied": nm,
                                           "grund": f"weder im VG250-{bez} noch {st} im Kreis {v['ARS'][:5]}"})
            mitglieder.append({"name": fac, "ags": v["ARS"], "ebene": "verwaltung"})
            for r in vgems:
                m = gem_kurz(r)
                if r["AGS"] in zugeordnet:
                    m["name"] = zugeordnet[r["AGS"]][0]
                    m["in_daten"] = True
                    if zugeordnet[r["AGS"]][1] == "praefix":
                        m["abgleich"] = "Namensvariante"
                elif namen:
                    m["in_daten"] = False
                mitglieder.append(m)
            for ags, (nm, art) in zugeordnet.items():
                if art == "angeschlossen":
                    m = gem_kurz(GEM_BY[ags]); m["name"] = nm; m["in_daten"] = True
                    m["angeschlossen"] = True
                    mitglieder.append(m)
            fehlend = [m["vg250_name"] for m in mitglieder if m.get("in_daten") is False]
            if namen and fehlend:
                hinweise.append(f"In VG250 Mitglied, in {quelle_namen} nicht genannt: {', '.join(fehlend)}")
            if quelle_namen:
                e["mitglieder_quelle"] = quelle_namen
            for m in mitglieder:
                if m.get("ebene") != "verwaltung":
                    setze(m["ags"], gebiet, "einheit", (fac, 1))
        elif fac.startswith("Verwaltungsgemeinschaft "):
            if fac not in VERWALTUNGSGEMEINSCHAFTEN:
                raise SystemExit(f"{fac}: keine Mitglieder in adapter_allrisnet.CITIES")
            e.update(typ="verwaltungsgemeinschaft", ags=None,
                     schluessel="kein amtlicher Schlüssel (Verwaltungsgemeinschaft nach § 19a GkZ, nicht in VG250)")
            for nm in VERWALTUNGSGEMEINSCHAFTEN.get(fac, []):
                m_daten += 1
                if nm.startswith("Amt "):
                    v, st = suche_vwg(nm, gebiet, "Amt")
                    if not v:
                        nicht_gefunden.append({"gebiet": gebiet, "facette": fac, "mitglied": nm, "grund": f"Amt {st}"})
                        continue
                    m_daten_ok += 1
                    mitglieder.append({"name": nm, "ags": v["ARS"], "ebene": "verwaltung"})
                    for r in sorted(GEM_JE_VWG[v["ARS"]], key=lambda r: r["GEN"]):
                        m = gem_kurz(r); m["ueber"] = nm
                        mitglieder.append(m)
                    continue
                fern = FERNE_MITGLIEDER.get((fac, nm))
                if fern:
                    ags, kreis = fern
                    if not any(x["AGS"] == ags and norm(x["GEN"]) == norm(nm) for x in GEM):
                        raise SystemExit(f"FERNE_MITGLIEDER: {nm} ({ags}) nicht in VG250")
                    m_daten_ok += 1
                    mitglieder.append({"name": nm, "ausserhalb": kreis})
                    hinweise.append(f"{nm} liegt im {kreis} ({ags}), ohne Fläche auf dieser Karte")
                    continue
                r, st, kand = suche_gem(nm, gebiet, stadt_bevorzugt=nm.startswith("Stadt "))
                if r:
                    m_daten_ok += 1
                    schon = next((x for x in mitglieder if x.get("ags") == r["AGS"]), None)
                    if schon:  # schon über das Amt aufgenommen: nur den Namen der Daten übernehmen
                        schon["name"] = nm
                        continue
                    m = gem_kurz(r); m["name"] = nm
                    if st == "nachbar":
                        m["ausserhalb_suchkreise"] = f"{KRS_BY[r['KRS']]['BEZ']} {KRS_BY[r['KRS']]['GEN']}"
                        hinweise.append(f"{nm} liegt im {m['ausserhalb_suchkreise']}, nicht im Kreis des Gebiets")
                    mitglieder.append(m)
                else:
                    weiter = [x for x in GEM if norm(x["GEN"]) == norm(nm)]
                    grund = f"{st} in Such- und Nachbarkreisen"
                    if weiter:
                        grund += "; gleichnamig nur " + ", ".join(
                            f"{x['GEN']} ({x['AGS']}, {KRS_BY[x['KRS']]['BEZ']} {KRS_BY[x['KRS']]['GEN']})" for x in weiter
                        ) + ", nicht benachbart, daher nicht übernommen"
                    nicht_gefunden.append({"gebiet": gebiet, "facette": fac, "mitglied": nm, "grund": grund})
            e["mitglieder_quelle"] = "adapter_allrisnet.CITIES (kommune_default + kommune_namen)"
            for m in mitglieder:
                if m.get("ebene") != "verwaltung" and m.get("ags"):
                    setze(m["ags"], gebiet, "einheit", (fac, 1))
        else:
            r, st, kand = suche_gem(fac, gebiet, stadt_bevorzugt=fac.startswith("Stadt "))
            if not r:
                grund = f"Gemeinde {st}"
                if kand:
                    grund += ": " + ", ".join(f"{x['GEN']} ({x['AGS']})" for x in kand)
                nicht_gefunden.append({"gebiet": gebiet, "facette": fac, "grund": grund})
                eintraege.append({**e, "typ": "gemeinde", "ags": None})
                continue
            krs = KRS_BY[r["KRS"]]
            typ = "kreisfrei" if krs["BEZ"] == "Kreisfreie Stadt" else "gemeinde"
            e.update(typ=typ, ags=r["AGS"], vg250_name=f"{r['BEZ']} {r['GEN']}", kreis=r["KRS"])
            vw = VWG_BY.get(r["VWG_ARS"])
            if vw and vw["BEZ"] in ("Amt", "Samtgemeinde"):
                e["verwaltung"] = f"{vw['BEZ']} {vw['GEN']}"
            if st == "nachbar":
                e["ausserhalb_suchkreise"] = f"{krs['BEZ']} {krs['GEN']}"
                hinweise.append(f"liegt im {krs['BEZ']} {krs['GEN']}, außerhalb der Kernkreise des Gebiets")
            setze(r["AGS"], gebiet, "einheit", (fac, 0))
        gefunden += 1
        if mitglieder:
            e["mitglieder"] = mitglieder
        else:
            e["mitglieder"] = []
        if hinweise:
            e["hinweise"] = hinweise
        eintraege.append(e)
    ergebnis[gebiet] = {"label": GEBIETS_LABEL[gebiet], "facetten": eintraege}
    quote[gebiet] = {
        "facetten": len(facetten),
        "gefunden": gefunden,
        "mitgliedsnamen_aus_daten": m_daten,
        "mitgliedsnamen_zugeordnet": m_daten_ok,
    }

# ---------------------------------------------------------------------------
# Je Gemeinde: Einheit (spezifischste Facette) und Kreis-Facette
# ---------------------------------------------------------------------------
zeilen = []
konflikte = []
for ags, e in sorted(gem_einheit.items()):
    einheit = None
    if e.get("einheit"):
        spez = sorted(e["einheit"], key=lambda t: t[1])
        einheit = spez[0][0]
        gleich = {t[0] for t in spez if t[1] == spez[0][1]}
        if len(gleich) > 1:
            konflikte.append({"ags": ags, "name": GEM_BY[ags]["GEN"], "facetten": sorted(gleich)})
        andere = sorted({t[0] for t in spez} - {einheit})
        if andere:
            e["auch_in"] = andere
    kreis = (e.get("kreis_facette") or [None])[0]
    r = GEM_BY[ags]
    zeilen.append({
        "ags": ags, "name": r["GEN"], "bez": r["BEZ"], "gebiet": e["gebiet"],
        "einheit": einheit or "", "kreis_facette": kreis or "",
        "auch_in": "|".join(e.get("auch_in", [])), "kontext": "",
    })

# Kontext: übrige Gemeinden der Suchkreise, die keine Facette trägt (etwa der
# Landkreis Emsland um Papenburg). Sie stehen in der
# Gebietskarte grau als Umgebung, zählen aber nicht zum Gebietsumriss.
kontext = {}
for g in GEBIETE:
    for r in GEM:
        if r["KRS"] in SUCHKREISE[g] and r["AGS"] not in gem_einheit:
            zeilen.append({"ags": r["AGS"], "name": r["GEN"], "bez": r["BEZ"], "gebiet": g,
                           "einheit": "", "kreis_facette": "", "auch_in": "", "kontext": "1"})
            kontext.setdefault(g, []).append(f"{r['GEN']} ({r['AGS']})")

with open(ZW / "gem_zuordnung.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(zeilen[0].keys()))
    w.writeheader()
    w.writerows(zeilen)

# Gemeinden, die nur über die Kreis-Facette im Gebiet sind
nur_kreis = {}
for z in zeilen:
    if not z["einheit"] and not z["kontext"]:
        nur_kreis.setdefault(z["gebiet"], []).append(f"{z['name']} ({z['ags']})")
doppelt = [{"ags": z["ags"], "name": z["name"], "einheit": z["einheit"], "auch_in": z["auch_in"].split("|")}
           for z in zeilen if z["auch_in"]]

OUT.mkdir(exist_ok=True)
(OUT / "zuordnung.json").write_text(json.dumps({
    "quelle": "© GeoBasis-DE / BKG (2026), VG250 Stand 01.01.2026, dl-de/by-2-0",
    "schluessel": {
        "gemeinde/kreisfrei": "AGS 8-stellig",
        "kreis": "Kreisschlüssel 5-stellig",
        "samtgemeinde/amt": "ARS der Verwaltungsgemeinschaft, 9-stellig (VG250_VWG.ARS)",
        "verwaltungsgemeinschaft": "kein amtlicher Schlüssel, nur Mitglieder",
    },
    "gebiete": ergebnis,
    "trefferquote": quote,
    "nicht_gefunden": nicht_gefunden,
    "gemeinden_nur_ueber_kreis": nur_kreis,
    "kontext_gemeinden": kontext,
    "gemeinden_in_mehreren_facetten": doppelt,
    "konflikte_gleicher_rang": konflikte,
}, ensure_ascii=False, indent=1), encoding="utf-8")

for g in GEBIETE:
    q = quote[g]
    print(f"{g:11} Facetten {q['gefunden']}/{q['facetten']}  Mitgliedsnamen {q['mitgliedsnamen_zugeordnet']}/{q['mitgliedsnamen_aus_daten']}")
print("nicht gefunden:", json.dumps(nicht_gefunden, ensure_ascii=False, indent=1))
print("Konflikte:", konflikte)
print("Gemeinden im Gebiet:", len(zeilen))

# ---------------------------------------------------------------------------
# Hilfstabellen für Schritt 3 (Attribute der aufgelösten Flächen)
# ---------------------------------------------------------------------------
with open(ZW / "einheiten.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["facette", "typ", "ebene", "schluessel"])
    for g in GEBIETE:
        for e in ergebnis[g]["facetten"]:
            if e.get("ags") is None and e["typ"] != "verwaltungsgemeinschaft":
                continue
            w.writerow([e["facette"], e["typ"], "kreis" if e["typ"] == "kreis" else "einheit", e.get("ags") or ""])
with open(ZW / "kreise.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["KRS", "kreis_name", "kreis_bez", "kreis_gebiet"])
    kreis_gebiet = {k: g for g in GEBIETE for k in SUCHKREISE[g]}
    for r in KRS:
        w.writerow([r["AGS"], r["GEN"], r["BEZ"], kreis_gebiet.get(r["AGS"], "")])
with open(ZW / "gebiete.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["gebiet", "label"])
    for g in GEBIETE:
        w.writerow([g, GEBIETS_LABEL[g]])
