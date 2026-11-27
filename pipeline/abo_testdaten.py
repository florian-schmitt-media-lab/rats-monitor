#!/usr/bin/env python3
"""Lokale Testdaten für „Meine Themen" — NUR für den lokalen Abo-Speicher.

Wozu: Auf localhost stand die Seite ohne laufenden Abo-Dienst nur mit einer
Fehlermeldung und drei leeren Reitern da. Wer bloß die Oberfläche prüfen will,
braucht dort Themen in allen drei Reitern (Deine Themen, Themen der Redaktion,
Beispiele). `npm run dev` (frontend/scripts/dev.mjs) ruft dieses Skript vor dem
Start des lokalen Dienstes.

Die Treffer sind ECHTE Dokumente aus dem öffentlichen Bestand, per Stichwort
gefunden (`abo_regel.trifft_grob`) und nicht von der KI beurteilt. So führen
die Links in den Karten auf existierende PDFs, und es kostet kein Modellgeld.
Ist der Bestand nicht ladbar (offline), bleiben die Trefferlisten leer.

Additiv: ein Testthema, dessen Id schon im Speicher steht, bleibt unangetastet
(auch wenn es lokal bearbeitet wurde); ein gelöschtes kommt beim nächsten
Start wieder. Geschrieben wird ausschließlich in die lokale Datei, nie in GCS.

Dazu je Adresse ein Gremien- und ein Sitzungs-Abo (Reiter „Gremien &
Sitzungen" unter /abos): der Ausschuss für Planen und Stadtentwicklung
in Melle (`TEST_GREMIUM`) und dessen nächste anstehende Sitzung, beides aus den ECHTEN Indexen
(`abo_gremien_quelle.lade`), samt Zustand unter `.abo-daten/gremien-stand/`
mit einer erfundenen letzten Mail, damit die Übersicht „zuletzt" zeigen kann.
Eine Zusatz-Adresse hat sich abgemeldet, damit der Warnhinweis mit
„Verstanden" sichtbar ist. Offline entfallen diese beiden Abos.

Aufruf: `./.venv/bin/python abo_testdaten.py adresse@redaktion.example [weitere …]`
"""
import datetime
import hashlib
import pathlib
import sys

import abo_gremien
import abo_gremien_stand
import abo_regel
import abo_service
import abo_store

KOLLEGIN = "kollegin.test@redaktion.example"
BEGRUENDUNG = ("Lokale Testdaten: per Stichwort gefunden, nicht von der KI "
               "beurteilt.")
TREFFER_JE_THEMA = 4

# (Schlüssel, Titel, Satz, Begriffsgruppen, Rhythmus, geteilt)
EIGENE = [
    ("windpark", "Windkraft und Windparks",
     "Alles zu geplanten Windparks und Windenergieanlagen",
     [["windpark", "windenergie", "windkraft"]], "woechentlich", True),
    ("schule", "Schulneubau und Schulsanierung",
     "Neubau, Erweiterung oder Sanierung von Schulen",
     [["schule", "grundschule", "gesamtschule"],
      ["neubau", "sanierung", "erweiterung"]], "taeglich", False),
    ("radweg", "Radwege",
     "Neue Radwege und Radverkehrskonzepte",
     [["radweg", "radverkehr", "fahrradstraße"]], "woechentlich", False),
]
REDAKTION = [
    ("freibad", "Freibäder und Hallenbäder",
     "Was wird aus den Bädern in der Region?",
     [["freibad", "hallenbad", "schwimmbad"]], "woechentlich", True),
    ("baugebiet", "Neue Baugebiete",
     "Neue Wohnbaugebiete und Bebauungspläne für Wohnen",
     [["baugebiet", "wohngebiet", "wohnbaugebiet"]], "taeglich", True),
]
BEISPIELE = [
    ("kita", "Kita-Plätze und Kita-Neubau",
     "Ausbau der Kinderbetreuung: neue Kitas und Krippenplätze",
     [["kita", "kindertagesstätte", "krippe"]], "woechentlich", False),
    ("feuerwehr", "Feuerwehrhäuser",
     "Neubau und Sanierung von Feuerwehrhäusern",
     [["feuerwehrhaus", "feuerwehrgerätehaus"]], "woechentlich", False),
]


def _jetzt() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _kurz(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()[:6]


def _rueckblick(regel: dict, korpus: list) -> dict:
    passend = [k for k in korpus if abo_regel.trifft_grob(regel, k)]
    passend.sort(key=lambda k: k.get("datum") or "", reverse=True)
    treffer = [abo_service._treffer(k, {"begruendung": BEGRUENDUNG,
                                        "fundstelle": "", "konfidenz": None})
               for k in passend[:TREFFER_JE_THEMA]]
    return {"status": "fertig", "tage": 90, "kandidaten": len(passend),
            "geprueft": len(treffer), "treffer": treffer, "dauer_ms": 0,
            "stand": _jetzt()}


def _abo(abo_id, eintrag, email, korpus, *, beispiel=False) -> dict:
    _, titel, satz, gruppen, rhythmus, geteilt = eintrag
    regel = {"titel": titel, "satz": satz, "slugs": [], "orte": [],
             "any_of": gruppen, "not": [], "begruendung": BEGRUENDUNG,
             "rueckfrage": ""}
    abo = abo_service.neues_abo(regel, email, rhythmus, geteilt=geteilt)
    abo.update(id=abo_id, testdaten=True,
               rueckblick=_rueckblick(regel, korpus))
    if beispiel:
        abo["beispiel"] = True
    return abo


def testabos(emails: list, korpus: list) -> list:
    """Alle Testthemen: je Adresse die eigenen, dazu Redaktion und Beispiele."""
    out = []
    for email in emails:
        for e in EIGENE:
            out.append(_abo(f"test-{e[0]}-{_kurz(email)}", e, email, korpus))
    for e in REDAKTION:
        out.append(_abo(f"test-{e[0]}", e, KOLLEGIN, korpus))
    for e in BEISPIELE:
        out.append(_abo(f"test-{e[0]}", e, KOLLEGIN, korpus, beispiel=True))
    return out


# Das Testgremium: ein Ausschuss mit regelmäßigen Sitzungen und Protokollen.
# Fehlt es in den Stammdaten, nimmt `_test_gremium` das erste Gremium mit einer
# anstehenden Sitzung.
TEST_GREMIUM = ("melle", "Ausschuss für Planen und Stadtentwicklung")


def _gremium_dict(slug, g, stadt):
    return {"slug": slug, "stadt": stadt, "id": g.get("id"), "name": g.get("name"),
            "kommune": g.get("kommune")}


def _test_gremium(quelle, heute):
    """(gremium-dict, anstehende Sitzung) aus der echten Quelle, oder None."""
    slug, name = TEST_GREMIUM
    kandidaten = [(slug, g) for g in quelle.gremien.get(slug) or []
                  if g.get("name") == name]
    kandidaten += [(sl, g) for sl in sorted(quelle.gremien)
                   for g in quelle.gremien.get(sl) or []]
    for sl, g in kandidaten:
        stadt = next((s.get("stadt") for s in quelle.sitzungen if s.get("slug") == sl),
                     None)
        gremium = _gremium_dict(sl, g, stadt)
        sitzungen, _ = quelle.fuer_abo({"typ": "gremium", "gremium": gremium}, heute)
        kommend = sorted((s for s in sitzungen
                          if (s.get("sitzungsdatum") or "") >= heute.isoformat()),
                         key=lambda s: s.get("sitzungsdatum"))
        if kommend:
            return gremium, kommend[0]
    return None


def gremien_testabos(emails: list, quelle) -> list:
    """Je Adresse ein Gremien- und ein Sitzungs-Abo (stabile Ids)."""
    if quelle is None:
        return []
    jetzt = datetime.datetime.now(datetime.timezone.utc)
    gefunden = _test_gremium(quelle, jetzt.date())
    if not gefunden:
        print("[testdaten] kein Gremium mit anstehender Sitzung gefunden")
        return []
    gremium, sitzung = gefunden
    out = []
    for email in emails:
        g = abo_gremien.neues_abo(
            {"typ": "gremium", "gremium": gremium, "sitzung": None,
             "takt": "taeglich", "ausloeser": abo_gremien.standard_ausloeser("gremium")},
            email, ["ressort@redaktion.example", KOLLEGIN], jetzt)
        g["empfaenger"][1].update(status="abgemeldet", abgemeldet_am=_jetzt(),
                                  quittiert=False)
        g.update(id=f"test-gremium-{_kurz(email)}", testdaten=True)
        s = abo_gremien.neues_abo(
            {"typ": "sitzung", "gremium": gremium,
             "sitzung": {"id": sitzung["id"], "sitzungsdatum": sitzung["sitzungsdatum"],
                         "uhrzeit": sitzung.get("uhrzeit"), "ort": sitzung.get("ort")},
             "takt": "sofort", "ausloeser": abo_gremien.standard_ausloeser("sitzung")},
            email, [], jetzt)
        s.update(id=f"test-sitzung-{_kurz(email)}", testdaten=True)
        out += [g, s]
    return out


def gremien_staende(stand_speicher, abos: list, quelle) -> int:
    """Zustand je Gremien-Testabo anlegen (create-only, also additiv): der
    echte Erststand plus eine erfundene letzte Mail vor zwei Tagen."""
    jetzt = datetime.datetime.now(datetime.timezone.utc)
    vorgestern = (jetzt - datetime.timedelta(days=2)).isoformat(timespec="seconds")
    angelegt = 0
    for abo in abos:
        # Nur die Testabos: ein lokal echt angelegtes Gremien-Abo bekäme sonst
        # eine erfundene letzte Mail.
        if not abo_gremien.ist_gremien_abo(abo) or not abo.get("testdaten"):
            continue
        sitzungen, vorlagen = quelle.fuer_abo(abo, jetzt.date())
        stand = abo_gremien.erststand(abo["id"], sitzungen, vorlagen, jetzt)
        stand.update(letzte_zustellung=vorgestern,
                     zustellungen=[{"ts": vorgestern, "mails": 1, "ereignisse": 2}],
                     letzte_meldung={"art": "tagesordnung_neu",
                                     "datum": vorgestern[:10],
                                     "titel": "Tagesordnung veröffentlicht"})
        if stand_speicher.anlegen(abo["id"], stand):
            angelegt += 1
    return angelegt


def ergaenze(bestand: list, emails: list, korpus: list, gremien_quelle=None) -> list:
    """`bestand` plus die Testthemen, die dort noch fehlen (nach Id)."""
    da = {a.get("id") for a in bestand}
    alle = testabos(emails, korpus) + gremien_testabos(emails, gremien_quelle)
    neue = [a for a in alle if a["id"] not in da]
    return list(bestand) + neue


def main(argv: list) -> int:
    emails = [a.strip() for a in argv if "@" in a]
    if not emails:
        print("Aufruf: abo_testdaten.py adresse@redaktion.example [weitere …]")
        return 2
    speicher = abo_store.LokalerStore(pathlib.Path(abo_service.DATEN_DATEI))
    try:
        import abo_korpus
        korpus = abo_korpus.alle_kandidaten()
    except Exception as exc:  # noqa: BLE001 - offline heißt: ohne Treffer
        print(f"[testdaten] Bestand nicht ladbar, Themen ohne Treffer: {exc}")
        korpus = []
    try:
        import abo_gremien_quelle
        quelle = abo_gremien_quelle.lade()
    except Exception as exc:  # noqa: BLE001 - offline heißt: ohne Gremien-Abos
        print(f"[testdaten] Sitzungen nicht ladbar, ohne Gremien-Abos: {exc}")
        quelle = None

    def mutator(abos):
        neu = ergaenze(abos, emails, korpus, gremien_quelle=quelle)
        anzahl = len(neu) - len(abos)
        return (neu if anzahl else None), anzahl

    anzahl = speicher.aendere_abos(mutator)
    print(f"[testdaten] {anzahl} Testabos ergänzt ({speicher.datei})")
    if quelle is not None:
        stand = abo_gremien_stand.LokalerStand(speicher.datei.parent / "gremien-stand")
        n = gremien_staende(stand, speicher.lade_abos(), quelle)
        print(f"[testdaten] {n} Gremien-Zustände angelegt ({stand.ordner})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
