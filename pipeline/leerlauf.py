#!/usr/bin/env python3
"""Leerlauf-Wächter: schlägt an, wenn das Vorlagen-Listing einer Kommune
dauerhaft leer bleibt (still kaputter Adapter).

Warum überhaupt: Der Deadman-Switch (`healthcheck.py`) hängt allein an "der Pass
lief ohne Exception". Baut ein RIS sein HTML um, trifft der Selektor nicht mehr,
der Parser liefert 0 Zeilen, HTTP 200, keine Exception -> Erfolgs-Ping, alles
grün, und die Kommune ist trotzdem seit Wochen blind. Genau diese Lücke schließt
dieses Modul.
"""
from notify_captcha import _send, ALERT_TO


import copy
import datetime as dt

# Mindest-Schwelle in Tagen. Auch die dichteste Kommune (Melle: in 13 Monaten keine
# einzige leere 30-Tage-Fensterlage) darf erst nach anderthalb Monaten Stille auffallen.
SCHWELLE_MIN = 45
# Schwelle = FAKTOR x längste je gemessene Leerphase. Faktor 2, damit eine Sommerpause,
# die doppelt so lang ausfällt wie die von 2026, immer noch schweigt.
FAKTOR = 2
# Darüber hinaus wird NICHT mehr alarmiert, sondern gar nicht mehr überwacht: eine
# Kommune, die regelmäßig über fünf Monate nichts veröffentlicht, gibt kein
# brauchbares Signal her — ein Fehlalarm wäre schlimmer als die Lücke.
SCHWELLE_MAX = 150
# Unbekannter Slug (neue Kommune, noch keine Messung): lockerste Überwachung.
SCHWELLE_UNBEKANNT = SCHWELLE_MAX
# Beobachtungslücke: liegt der letzte gesehene Lauf länger zurück (Job pausiert,
# Backfill, lokaler Teillauf), zählt die Kalenderzeit NICHT als Stille — die Phase
# beginnt neu. Sonst mailte der erste Lauf nach einer Betriebspause sofort.
LUECKE_STUNDEN = 36

# Gemessen am Prod-Index (data/explorer.json, 4.131 Vorlagen, 2025-06-19 .. 2026-08-24):
# je Kommune die längste Phase, in der das 30-Tage-Vorlagenfenster durchgehend leer
# war — inklusive der noch laufenden Sommerpause 2026. Schwelle = max(45, 2 x Messwert).
# Neu messen mit `python leerlauf.py --messen` (schreibt die Tabelle auf stdout).
MESSUNG_2026_08 = {
    "badessen": 26, "badlaer": 32,
    "badrothenfelde": 45, "belm": 30, "bersenbrueck": 1, "bohmte": 25,
    "bramsche": 38, "fuerstenau": 3, "georgsmarienhuette": 15,
    "glandorf": 20, "hilter": 32, "lkos": 26,
    "melle": 0, "neuenkirchen": 18,
}


def schwelle(slug, gelernt=0):
    """Tage Stille, ab denen eine Kommune als verdächtig gilt — oder None: nicht
    überwachen (die Kommune ist von Haus aus zu still für ein brauchbares Signal).

    `gelernt` ist die längste ABGESCHLOSSENE Leerphase, die der Wächter im Betrieb
    selbst gesehen hat: abgeschlossen heißt, das Listing kam von allein zurück, die
    Stille war also nachweislich echt. Damit wächst die Schwelle mit der Realität mit
    und kann nur weiter werden, nie enger.
    """
    basis = MESSUNG_2026_08.get(slug)
    wert = SCHWELLE_UNBEKANNT if basis is None else max(SCHWELLE_MIN, FAKTOR * basis)
    wert = max(wert, FAKTOR * (gelernt or 0))
    return None if wert > SCHWELLE_MAX else wert


def _iso(wert):
    """ISO-8601 -> aware datetime, oder None bei Müll/naivem Wert (nie werfend).
    None wirkt wie ein abgerissener Streak -> sauberer Neustart statt Fehlalarm."""
    try:
        wert = dt.datetime.fromisoformat(wert) if wert else None
    except (ValueError, TypeError):
        return None
    return None if (wert is not None and wert.tzinfo is None) else wert


def entscheide(eintrag, *, slug, leer, jetzt):
    """Reine Entscheidung (kein Netz): was folgt aus diesem Listing-Ergebnis?"""
    neu = dict(eintrag or {})
    gesehen = _iso(neu.get("zuletzt_gesehen"))
    neu["zuletzt_gesehen"] = jetzt.isoformat()
    if gesehen is None or (jetzt - gesehen) > dt.timedelta(hours=LUECKE_STUNDEN):
        # Unbeobachtete Kalenderzeit ist keine Stille (s. LUECKE_STUNDEN).
        neu.pop("leer_seit", None)
    if not leer:
        # Eine ÜBERSTANDENE Leerphase (das Listing kam von allein zurück) ist der
        # Beweis, dass diese Stille normal war -> als gelernte Untergrenze merken.
        # Nur abgeschlossene Phasen zählen: eine offene könnte der Defekt selbst sein.
        beginn = _iso(neu.get("leer_seit"))
        if beginn is not None and gesehen is not None:
            # Länge = bis zur LETZTEN leeren Beobachtung, nicht bis jetzt: dazwischen
            # liegt schon der Lauf, der wieder etwas gefunden hat.
            neu["gelernt"] = max(neu.get("gelernt", 0), (gesehen - beginn).days)
        neu["zuletzt_gefuellt"] = jetzt.isoformat()
        neu.pop("leer_seit", None)
        return "gefuellt", neu
    if not neu.get("leer_seit"):
        neu["leer_seit"] = jetzt.isoformat()
        return "neustart", neu
    grenze = schwelle(slug, neu.get("gelernt", 0))
    if grenze is None:
        return "unueberwacht", neu
    beginn = _iso(neu["leer_seit"])
    if (jetzt - beginn).days >= grenze:
        if neu.get("zuletzt_gemeldet") == jetzt.date().isoformat():
            return "gedrosselt", neu
        return "alarm", neu
    return "laeuft", neu


def auswerten(stand, beobachtungen, jetzt):
    """Wendet `entscheide` auf alle Beobachtungen eines Laufs an (kein Netz).

    `beobachtungen` = {slug: anzahl_zeilen_im_listing}. Rückgabe: (alarme, neuer_stand);
    `alarme` trägt je fälliger Kommune slug/tage/schwelle für die Meldung.
    """
    neu = dict(stand or {})
    alarme = []
    for slug in sorted(beobachtungen):
        aktion, eintrag = entscheide(neu.get(slug), slug=slug,
                                     leer=not beobachtungen[slug], jetzt=jetzt)
        if aktion == "alarm":
            beginn = _iso(eintrag["leer_seit"])
            alarme.append({"slug": slug, "tage": (jetzt - beginn).days,
                           "schwelle": schwelle(slug, eintrag.get("gelernt", 0)),
                           "seit": beginn.date().isoformat()})
        neu[slug] = eintrag
    return alarme, neu


# ---------------------------------------------------------------------------
# Betrieb: Stand in GCS, Meldung per Mail
# ---------------------------------------------------------------------------
STAND_KEY = "data/leerlauf.json"

def _jetzt():
    """Jetzt als aware datetime (Europe/Berlin). Monkeypatchbar in Tests."""
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo("Europe/Berlin"))
    except Exception:                                   # pragma: no cover
        return dt.datetime.now().astimezone()


def _lade_stand(s3=None):
    import s3util
    s3 = s3 or s3util.get_client()
    return s3util.get_json(s3, STAND_KEY, default={}) or {}


def _speichere_stand(mutator, s3=None):
    """Schreibt den Stand per CAS: `mutator(alt)` baut ihn aus dem frischen
    Stand. Seit 2026-09-23 laufen drei Gruppen des Stundenlaufs nebeneinander;
    ein unbedingter Write des ganzen Dicts verlöre die Einträge der anderen."""
    import s3util
    s3 = s3 or s3util.get_client()
    s3util.cas_update(s3, STAND_KEY, lambda alt: mutator(alt or {}), default={},
                      cache_control="no-cache")


def _text(alarme, namen):
    zeilen = [
        "Diese Kommunen liefern seit ungewöhnlich langer Zeit ein LEERES Vorlagen-Listing.",
        "Der Scrape-Lauf selbst meldet keinen Fehler, und genau das ist der Verdacht:",
        "ein umgebautes RIS, ein nicht mehr greifender Selektor, ein verschobenes Zeitfenster.",
        "",
    ]
    for a in alarme:
        zeilen.append(f"  {namen.get(a['slug'], a['slug'])} ({a['slug']}): seit {a['seit']} leer "
                      f"= {a['tage']} Tage (Schwelle {a['schwelle']} Tage)")
    zeilen += [
        "",
        "Die Schwelle ist je Kommune aus ihrer eigenen Veröffentlichungs-Historie",
        "abgeleitet und großzügig gesetzt (Faktor 2 auf die längste je gemessene",
        "Stille). Eine normale Sommerpause löst sie nicht aus.",
        "",
        "Prüfen: Listing-Zeile im Job-Log ('… Vorlagen, … neu') und die Quelle im Browser.",
    ]
    return "\n".join(zeilen)


def melden(beobachtungen, *, namen=None, s3=None, to=None, jetzt=None):
    """Wertet die Beobachtungen eines Laufs aus, mailt die fälligen Kommunen und
    schreibt den Stand zurück. Nie werfend — ein Wächter darf den Lauf nie kippen.

    Rückgabe: Anzahl gemeldeter Kommunen.
    """
    if not beobachtungen:
        return 0
    try:
        ohne_messung = sorted(s for s in beobachtungen if s not in MESSUNG_2026_08)
        if ohne_messung:
            # Sichtbar im Job-Log, damit es beim Einbau einer neuen Kommune auffällt:
            # bis zur Messung läuft sie auf der lockersten Schwelle (s. Runbook).
            print(f"[leerlauf] ohne eigene Messung, Schwelle {SCHWELLE_UNBEKANNT} Tage: "
                  f"{', '.join(ohne_messung)} — nach einem Jahr Bestand "
                  f"`python leerlauf.py --messen` und MESSUNG_2026_08 nachziehen", flush=True)
        jetzt = jetzt or _jetzt()
        alarme, _ = auswerten(_lade_stand(s3), beobachtungen, jetzt)
        gemeldet = set()
        if alarme:
            namen = namen or {}
            titel = ", ".join(namen.get(a["slug"], a["slug"]) for a in alarme)
            text = _text(alarme, namen)
            print(f"[leerlauf] VERDACHT: {titel} — Listing dauerhaft leer", flush=True)
            if _send(to or ALERT_TO, f"Ratsmonitor: Listing dauerhaft leer — {titel}",
                     "<pre>" + text + "</pre>", text):
                # Tages-Drossel erst NACH erfolgreichem Versand setzen: ein
                # gescheiterter Versand soll es im nächsten Lauf erneut versuchen.
                gemeldet = {a["slug"] for a in alarme}

        def fortschreiben(alt):
            # Wiederholbar: `auswerten` fasst nur die eigenen Slugs an und läuft
            # bei einem Konflikt auf dem frischen Stand erneut.
            _, neu = auswerten(copy.deepcopy(alt), beobachtungen, jetzt)
            for slug in gemeldet:
                neu[slug]["zuletzt_gemeldet"] = jetzt.date().isoformat()
            return neu

        _speichere_stand(fortschreiben, s3)
        return len(alarme)
    except Exception as ex:                             # noqa: BLE001
        print(f"[leerlauf] WARN melden(): {ex!r}", flush=True)
        return 0


# ---------------------------------------------------------------------------
# Sammler für den Lauf (ein Prozess = ein Lauf; GCS wird genau einmal angefasst)
# ---------------------------------------------------------------------------
_BEOBACHTET = {}
_STADT = {}


def beobachte(slug, anzahl, stadt=None):
    """Meldet die Länge des Vorlagen-Listings einer Kommune an den Wächter.

    Bewusst die LISTING-Länge, nicht die Zahl der neuen Vorlagen: "40 Vorlagen im
    Fenster, davon 0 neu" ist der gesunde Normalfall, "0 Vorlagen im Fenster" ist
    der Verdachtsfall. Kein Netz, kein Wurf — nur Buchhaltung.
    """
    _BEOBACHTET[slug] = anzahl
    if stadt:
        _STADT[slug] = stadt


def melden_gesammelte(s3=None, to=None):
    """Wertet am Laufende alles Beobachtete aus (s. melden)."""
    return melden(_BEOBACHTET, namen=_STADT, s3=s3, to=to)


# ---------------------------------------------------------------------------
# Messung: MESSUNG_2026_08 aus dem Prod-Index neu bestimmen
# ---------------------------------------------------------------------------
FENSTER_TAGE = 30       # LOOKBACK_DAYS des stündlichen Laufs


def messen(index, heute, fenster=FENSTER_TAGE):
    """Längste Phase je Kommune, in der das Vorlagen-Fenster durchgehend leer war.

    Proxy für "das Listing lieferte 0 Zeilen": das Listing zeigt die Vorlagen mit
    Freigabedatum im Fenster [tag-fenster, tag], und genau die stehen im Index.
    Die noch LAUFENDE Phase zählt mit — sie ist eine Untergrenze, keine Obergrenze.
    """
    je_slug = {}
    for r in index:
        f = (r.get("freigabedatum") or "")[:10]
        if f:
            try:
                je_slug.setdefault(r["slug"], set()).add(dt.date.fromisoformat(f))
            except ValueError:
                continue
    ergebnis = {}
    for slug, tage in je_slug.items():
        tag = min(tage) + dt.timedelta(days=fenster)
        best = lauf = 0
        while tag <= heute:
            if any(tag - dt.timedelta(days=k) in tage for k in range(fenster + 1)):
                lauf = 0
            else:
                lauf += 1
                best = max(best, lauf)
            tag += dt.timedelta(days=1)
        ergebnis[slug] = best
    return ergebnis


# Erst nach einem vollen Jahr ist die längste Leerphase einer Kommune überhaupt
# einmal sichtbar gewesen (Sommerpause, Weihnachtspause, Wahlperiodenwechsel).
# Vorher aus dem kurzen Ausschnitt eine Schwelle abzuleiten hieße, sie zu eng zu
# setzen — bis dahin bleibt die Kommune auf SCHWELLE_UNBEKANNT.
REIFE_TAGE = 365


def pruefe(index, heute, fenster=FENSTER_TAGE):
    """Wartungs-Bericht zur Schwellentabelle (kein Netz).

    Rückgabe: {"reif": …, "jung": …, "zu_eng": …} — je Eintrag slug/gemessen/historie.
      - "reif":   ≥ REIFE_TAGE Bestand, aber noch kein Tabellen-Eintrag -> aufnehmen.
      - "jung":   noch zu wenig Bestand -> bewusst NICHT aufnehmen, weiter beobachten.
      - "zu_eng": Tabellen-Eintrag steht, die Wirklichkeit ist inzwischen stiller.
    """
    spanne = {}
    for r in index:
        f = (r.get("freigabedatum") or "")[:10]
        try:
            tag = dt.date.fromisoformat(f)
        except ValueError:
            continue
        lo, hi = spanne.get(r["slug"], (tag, tag))
        spanne[r["slug"]] = (min(lo, tag), max(hi, tag))

    gemessen = messen(index, heute, fenster)
    bericht = {"reif": [], "jung": [], "zu_eng": []}
    for slug in sorted(gemessen):
        lo, hi = spanne[slug]
        historie = (min(hi, heute) - lo).days
        eintrag = {"slug": slug, "gemessen": gemessen[slug], "historie": historie}
        if slug not in MESSUNG_2026_08:
            bericht["reif" if historie >= REIFE_TAGE else "jung"].append(eintrag)
        elif schwelle(slug) is not None and schwelle(slug) < FAKTOR * gemessen[slug]:
            bericht["zu_eng"].append(eintrag)
    return bericht


def _messen_cli():                                      # pragma: no cover - Werkzeug
    """`python leerlauf.py --messen` -> Tabelle für MESSUNG_2026_08 auf stdout."""
    import json
    import s3util
    index = s3util.get_json(s3util.get_client(), "data/explorer.json", default=[]) or []
    heute = dt.date.today()
    gemessen = messen(index, heute=heute)
    bericht = pruefe(index, heute=heute)
    print(f"# {len(index)} Vorlagen, Stand {heute}")
    print(json.dumps(dict(sorted(gemessen.items())), indent=4, ensure_ascii=False))
    for e in bericht["zu_eng"]:
        print(f"# ZU ENG: {e['slug']} misst {e['gemessen']} Tage, "
              f"Schwelle steht auf {schwelle(e['slug'])}")
    for e in bericht["reif"]:
        print(f"# AUFNEHMEN: {e['slug']} hat {e['historie']} Tage Bestand und misst "
              f"{e['gemessen']} Tage — gehört in MESSUNG_2026_08")
    for e in bericht["jung"]:
        print(f"# NOCH ZU JUNG: {e['slug']} hat erst {e['historie']} von "
              f"{REIFE_TAGE} Tagen Bestand — bis dahin Schwelle {SCHWELLE_UNBEKANNT}")
    return 1 if (bericht["zu_eng"] or bericht["reif"]) else 0


if __name__ == "__main__":                              # pragma: no cover
    import sys
    sys.exit(_messen_cli() if "--messen" in sys.argv else print(__doc__))
