"""Die Besetzung eines Gremiums zu einem Stichtag (`data/gremien-historie/<slug>.json`).

Reine Ableitung aus dem Journal (`mitgliedschafts_historie.py`), deshalb ohne
CAS: der Inhalt ist eine Funktion des gerade gemergten Stands, ein paralleler
Schreiber hat hier nichts beizutragen (Regel aus `docs/index-konsistenz.md`).

**Warum ein eigenes Artefakt und kein Feld in `gremien.json`.** Der Index geht
komplett an jeden Client (1,6 MB); die Historie ist ein Vielfaches davon — ein
großer Stadtrat allein trägt ein Mehrfaches seiner laufenden Sitze an
Mitgliedschaften. Sie
bleibt auf dem Server, und in die Seite wandert nur die aufgelöste Liste EINES
Gremiums zu EINEM Stichtag (CLAUDE.md, „eigenes, schlankes Artefakt mit
Server-Join").

**Das Feld `ab` ist der Kern.** Es sagt, ab welchem Tag die Liste VOLLSTÄNDIG
ist, und ist damit „schweigen statt raten" in Datenform:

- Tragen ALLE Zeilen eines Gremiums ein Datum aus der Quelle UND belegt die
  Kommune, dass ihr RIS Austritte festhält, reicht die Liste so weit zurück wie
  die Quelle (`ab = min(von)`, `quelle_datiert: true`). Dieselbe
  Vollständigkeitsforderung wie `s3gremien._besetzung_seit`.
- Sonst beginnt die Kenntnis mit der eigenen Beobachtung, also mit dem ersten
  Lauf, der diese Kommune gesehen hat.

Der zweite Fall trifft auch GEMISCHT datierte Gremien (Landkreis Osnabrück: 856
von 1.393 Mitgliedschaften datiert). Eine Teilliste für 2021 wäre dort eine
falsche Vollständigkeitsbehauptung — sie sähe richtig aus und wäre zu kurz.

**Ein Eintrittsdatum allein genügt nicht.** Eine Quelle, die `von` liefert und
zum Austritt schweigt, kennt nur ihre heutige Besetzung; ihre Liste für 2022
bestünde aus den heutigen Mitgliedern, die damals schon drin waren, und
verschwiege jeden, der seither gegangen ist. Genau dieselbe zu kurze Liste wie
oben, nur über den anderen Weg.

Der Beleg dafür ist **eine an der Quelle beendete Zeile, deren Ende schon
eingetreten ist** — gemessen je KOMMUNE, denn ob ein RIS Austritte festhält,
ist eine Eigenschaft der Quelle, nicht des einzelnen Gremiums. Beide Hälften
tragen Gewicht (Stand 2026-09-17, vergangene Quell-Enden je Slug: eine OParl-Stadt
über tausend, lkos 0, ALLRIS net 0, RIM 0):

- **Je Kommune, nicht je Gremium.** Junge Gremien einer Stadt haben oft noch
  keinen einzigen Austritt gesehen, obwohl dasselbe RIS über tausend belegt. Je
  Gremium geprüft verlören sie ihre Historie grundlos.
- **Nur vergangene Enden.** Ein RIM-Portal trug als einzige Quell-`bis` eine
  Handvoll Zeilen mit dem Ende der Wahlperiode, alle im selben Gremium. Ein
  Termin, der für das ganze Gremium gilt, belegt keinen Austritt; der Rat
  zeigte für einen Stichtag der Vorperiode sonst nur einen Bruchteil seiner
  Mitglieder.

Wo die Quelle den Eintritt datiert und zum Austritt schweigt, endet eine Zeile
trotzdem: bei der letzten positiven Sichtung des Journals, sobald sie im RIS
fehlt (`_beobachtetes_ende`). Ohne diesen Rückfall bliebe sie dauerhaft
amtierend, gleich wie viele Jahre das Journal mitschreibt.

Der Zwilling im Frontend ist `frontend/lib/gremien-stand.ts`: dieselbe
Stichtagsregel, damit Popover, Sitzungs-Seitenspalte und Gremienseite dasselbe
zeigen. `am_stichtag` hier ist der Prüfstein dafür (Paritätstest gegen
`s3gremien.build_for_slug`).
"""
import json

import s3gremien
import s3util

BESETZUNG_PREFIX = "data/gremien-historie"


def _key(slug: str) -> str:
    return f"{BESETZUNG_PREFIX}/{slug}.json"


def _beobachtetes_ende(rolle: dict):
    """Das Ende aus der Beobachtung: letzte positive Sichtung, sonst `None`.

    Eine noch laufende Beobachtung endet nicht — sonst saehe jedes amtierende
    Mitglied nach dem letzten Lauf ausgeschieden aus.
    """
    belegt = rolle.get("belegt") or []
    return belegt[-1]["bis"] if belegt and rolle.get("fehlt_seit") else None


def _rolle_zeitraum(rolle: dict) -> tuple:
    """Zeitraum EINER Rolle: (von, bis, aus_der_quelle).

    Die Quelle hat Vorrang. Fehlt sie, gilt die Beobachtung: Beginn = erste
    Sichtung, Ende = letzte POSITIVE Sichtung, und nur, wenn die Zeile seither
    vermisst wird. Eine noch laufende Beobachtung endet nicht — sonst sähe jedes
    amtierende Mitglied nach dem letzten Lauf ausgeschieden aus.
    """
    # Ein Quell-Beginn ohne Ende und ohne jede Beobachtung ist ein angekündigtes
    # Mandat, das nie lief (vorab eingetragen, vor Beginn wieder gelöscht): es
    # fällt unten auf „keinem Stichtag zuzuordnen", sonst stünde die Person ab
    # dem angekündigten Tag für immer im Gremium.
    if (rolle.get("von") and not rolle.get("mehrere_perioden")
            and (rolle.get("bis") or rolle.get("belegt"))):
        if rolle.get("bis"):
            return rolle["von"], rolle["bis"], True
        # Die Quelle datiert den Eintritt und schweigt zum Austritt (lkos,
        # manche ALLRIS-net- und RIM-Portale: kaum eine Zeile trägt ein `bis`).

        # Schweigen ist hier keine Aussage „laeuft noch": ist die Zeile im RIS
        # verschwunden, endet sie bei der letzten positiven Sichtung. Sonst
        # stuende die Person dauerhaft als amtierend da, egal wie lange das
        # Journal mitschreibt.
        return rolle["von"], _beobachtetes_ende(rolle), True
    belegt = rolle.get("belegt") or []
    if not belegt:
        # Nur ein Quell-`bis` ohne Beginn (SessionNets Tabelle „Mitgliedschaft
        # beendet" ohne Eintrittsdatum): der Beginn ist unbekannt, und ohne
        # Beginn lässt sich die Zeile keinem Stichtag zuordnen.
        return None, rolle.get("bis"), False
    # Beginn aus der Beobachtung, Ende aus der QUELLE, wenn sie eines nennt.
    # SessionNet liefert genau diese Mischung: eine Tabelle „Mitgliedschaft
    # beendet" mit Datum, aber in 0 von 2.097 Zeilen ein Eintrittsdatum. Ohne
    # den Vorrang des Quell-Endes bliebe hier nur `fehlt_seit` — und das wird
    # für eine Zeile, die der Lauf SIEHT, bewusst nicht gesetzt. Die Person
    # stünde dauerhaft im Gremium, obwohl ihr Austritt datiert vorliegt.
    return belegt[0]["ab"], (rolle.get("bis") or _beobachtetes_ende(rolle)), False


def _falte_person(person: dict) -> dict:
    """Eine Zeile je Person, Rollen zusammengefasst — wie beim Amtsstand.

    Die Tabelle hält je (Person, Gremium, Rolle) eine Zeile; wer 2021 einzog und
    2024 den Vorsitz übernahm, erzeugt zwei. Gefaltet wird nach derselben Regel
    wie in `s3gremien.build_for_slug`: `von` ist der früheste Eintritt, `bis`
    bleibt leer, solange eine Rolle läuft.
    """
    rollen, vons, bis_werte, laufend, quelle = [], [], [], False, True
    for name, rolle in person["rollen"].items():
        von, bis, aus_quelle = _rolle_zeitraum(rolle)
        if not von:
            continue
        rollen.append(name)
        vons.append(von)
        quelle = quelle and aus_quelle
        if bis:
            bis_werte.append(bis)
        else:
            laufend = True
    if not rollen:
        return {}
    eintrag = {
        "name": person.get("name"),
        "fraktion": person.get("fraktion"),
        "rolle": ", ".join(rollen),
        "person_ref": person.get("person_ref"),
        "von": min(vons),
        "bis": None if laufend else max(bis_werte),
    }
    partei = s3gremien._partei_zusatz(person.get("partei") or "", person.get("fraktion") or "")
    if partei:
        eintrag["partei"] = partei
    eintrag["_quelle_datiert"] = quelle
    eintrag["_nachname"] = person.get("nachname") or person.get("name") or ""
    return eintrag


def _ist_vergangener_austritt(rolle: dict, letzter_lauf) -> bool:
    """Belegt diese Zeile einen Austritt, der wirklich stattgefunden hat?

    Ein `bis` in der ZUKUNFT ist keiner. Ein RIS, das als einzige Quell-Enden
    eine Handvoll Zeilen mit dem Ende der Wahlperiode traegt, alle im selben
    Gremium, belegt damit nichts: ein Termin, der fuer das ganze Gremium gilt,
    sagt nichts darueber, ob dieses RIS einzelne Austritte festhaelt. Ein RIS
    mit vielen vergangenen Enden belegt es.
    """
    bis = rolle.get("bis")
    return bool(bis) and (not letzter_lauf or bis <= letzter_lauf)


def baue_slug(stand: dict, slug: str) -> dict:
    """Die Historien-Datei einer Kommune: Gremium.id -> {ab, zeilen}."""
    eintrag = (stand.get("slugs") or {}).get(slug) or {}
    seit = eintrag.get("seit")
    letzter_lauf = stand.get("stand")
    # Ob ein RIS Austritte festhaelt, ist eine Eigenschaft der QUELLE, nicht des
    # einzelnen Gremiums — deshalb einmal je Kommune gemessen. Je Gremium
    # gepruefte Evidenz naehme jungen Gremien die Historie, in denen
    # noch nie jemand ausschied, und liesse umgekehrt einen Periodenende-Fall
    # durch.
    austritt_belegt = any(
        _ist_vergangener_austritt(r, letzter_lauf)
        for g in (eintrag.get("mitgliedschaften") or {}).values()
        for p in g.values()
        for r in p["rollen"].values()
    )
    out = {}
    for gremium_id, personen in (eintrag.get("mitgliedschaften") or {}).items():
        zeilen = [z for z in (_falte_person(p) for p in personen.values()) if z]
        if not zeilen:
            continue
        # Reihenfolge wie `s3gremien.build_for_slug`: Fraktion (leere zuletzt),
        # dann Nachname, dann Name. Die Ansicht gruppiert danach.
        zeilen.sort(key=lambda z: (z["fraktion"] is None, z["fraktion"] or "",
                                   z["_nachname"], z["name"] or ""))
        # Ein Eintrittsdatum allein traegt noch keine Historie: erst eine an der
        # QUELLE beendete Zeile belegt, dass dieses RIS Austritte ueberhaupt
        # festhaelt. Ohne den Beleg zeigte ein Stichtag von 2022 die heutigen
        # Mitglieder, die damals schon drin waren, und verschwiege alle, die
        # seither gegangen sind — dieselbe zu kurze Liste wie beim gemischt
        # datierten Gremium, nur ueber den anderen Weg.
        # Erst poppen, dann werten: `all()` ueber einen Generator bricht beim
        # ersten False ab und liesse das interne Merkmal in den uebrigen Zeilen
        # stehen — bis in die ausgelieferte Datei.
        datiert = [z.pop("_quelle_datiert") for z in zeilen]
        quelle_datiert = all(datiert) and austritt_belegt
        for z in zeilen:
            z.pop("_nachname", None)
        doc = {
            # Alles aus der Quelle: so weit zurück wie die Quelle. Sonst
            # beginnt die Kenntnis mit dem ersten eigenen Lauf.
            "ab": min(z["von"] for z in zeilen) if quelle_datiert else seit,
            "zeilen": zeilen,
        }
        if quelle_datiert:
            doc["quelle_datiert"] = True
        out[gremium_id] = doc
    return out


def baue_alle(stand: dict, slugs) -> dict:
    """Je Slug eine Historien-Datei (leere Kommunen fallen weg)."""
    gebaut = {}
    for slug in slugs:
        doc = baue_slug(stand, slug)
        if doc:
            gebaut[slug] = doc
    return gebaut


def am_stichtag(doc: dict, datum: str):
    """Die Mitglieder zum Stichtag — oder `None`, wenn die Liste nichts hergibt.

    Der Python-Zwilling von `frontend/lib/gremien-stand.mitgliederAmStichtag`.
    Er steht hier, damit der Paritätstest gegen `s3gremien.build_for_slug` ohne
    Node laufen kann: „heute" aus der Historie und „heute" aus `gremien.json`
    müssen dieselbe Liste sein, sonst zeigt derselbe Rat je nach Ansicht etwas
    anderes.
    """
    if not doc or not doc.get("ab") or datum < doc["ab"]:
        return None
    return [{k: v for k, v in z.items() if k not in ("von", "bis")}
            for z in doc["zeilen"]
            if z["von"] and z["von"] <= datum and not (z["bis"] and z["bis"] < datum)]


def schreibe(s3, stand: dict, slugs) -> int:
    """Schreibt je Kommune eine Historien-Datei nach GCS (unbedingt).

    Kein CAS: reine Ableitung des übergebenen Stands. Fehler werden NICHT
    gefangen — 1.317 von 1.318 still geschriebene Dateien wären schlimmer als
    ein sichtbar gescheiterter Lauf.
    """
    gebaut = baue_alle(stand, slugs)
    for slug, doc in gebaut.items():
        s3util.put_bytes(s3, _key(slug),
                         json.dumps(doc, ensure_ascii=False).encode("utf-8"),
                         content_type="application/json; charset=utf-8",
                         cache_control="public, max-age=300")
    print(f"[gremien_besetzung] {len(gebaut)} Kommunen "
          f"({sum(len(d) for d in gebaut.values())} Gremien) geschrieben", flush=True)
    return len(gebaut)
