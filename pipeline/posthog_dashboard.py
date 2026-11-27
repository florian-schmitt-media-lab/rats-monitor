#!/usr/bin/env python3
"""Das PostHog-Dashboard als Code (seit 2026-09-25).

/statistik und /statistik/protokoll werden mittelfristig abgeschaltet; alles,
was dort steht, steht dann als Insight in PostHog Cloud EU (Projekt aus
`POSTHOG_PROJECT_ID`).
Dieses Skript legt die Insights an oder zieht sie nach, idempotent:

- **Nur eigene Insights werden angefasst.** Sie tragen den Tag `as-code`. Ein
  handgebautes Insight mit demselben Namen bricht den Lauf ab, statt es zu
  überschreiben; nur die in `UEBERNOMMEN` genannten Handbauten werden
  bewusst übernommen (gleicher Name, danach `as-code`).
- **Vor jedem Schreiben rechnet jede Query einmal gegen die Query-API.** Ein
  Syntaxfehler bricht ab, bevor irgendetwas geschrieben ist, und nennt das
  Insight.
- **Die Nutzerregel kommt aus `analytics_hogql`** (docs/analytics.md § PostHog,
  Regel 6): jede Nutzer-Kennzahl hängt `NUTZER` an, keine Abfrage auf
  Systemereignisse (Bestand, Versand, Datenbestand) tut es, sonst zählte sie
  still 0.

Aufruf:
    POSTHOG_PERSONAL_KEY=… POSTHOG_PROJECT_ID=… ./.venv/bin/python posthog_dashboard.py --dry-run
Der Key ist ein Personal API Key des PostHog-Projekts.
"""
import os
import urllib.parse

import analytics_hogql as hq

POSTHOG_API = "https://eu.posthog.com"
PROJEKT = int(os.environ.get("POSTHOG_PROJECT_ID") or "0")
TAG_AS_CODE = "as-code"

DASHBOARD_NUTZUNG = "Ratsmonitor: Nutzung"
DASHBOARD_PROTOKOLL = "Ratsmonitor: Protokoll"
#: Bekannte Dashboard-IDs; fehlt eine, wird per Name gesucht, sonst angelegt.
DASHBOARD_IDS = ({DASHBOARD_NUTZUNG: int(os.environ["POSTHOG_DASHBOARD_ID"])}
                 if os.environ.get("POSTHOG_DASHBOARD_ID") else {})
DASHBOARD_BESCHREIBUNG = {
    DASHBOARD_PROTOKOLL: ("Was im Themen-Monitoring und im Explorer eingegeben wurde und was "
                          "zurückkam. Personen nur als Pseudonym; aufgelöst wird lokal "
                          "(analytics_aufloesung.py). Ersetzt /statistik/protokoll."),
}

#: Am 2026-09-25 von Hand gebaute Insights, die dieses Skript übernimmt. Alle
#: anderen Handbauten bleiben unberührt.
UEBERNOMMEN = frozenset({
    "Abonnierte Themen (aktueller Bestand)",
    "Beobachtete Mandatsträger (aktueller Bestand)",
    "Abos je Redakteur (Pseudonym)",
    "Abo-Bestand je Art (Abos und Abonnenten)",
    "Abo-Mails je Art (versandt)",
    "Klicks aus Abo-Mails je Art",
})

#: Zehn Minuten, der Funnel-Schritt „gearbeitet" (kennzahlen.ts ARBEIT_MIN_MS).
ARBEIT_MIN_MS = 10 * 60 * 1000
#: Fenster des Wiederkehr-Rhythmus (kennzahlen.ts RHYTHMUS_FENSTER).
RHYTHMUS_FENSTER = 28
#: Standard-Zeitraum, wie /statistik ohne `?range`: 30 Kalendertage EINSCHLIESSLICH
#: heute (`berlinDayRange`). PostHogs „-30d" beginnt einen Tag früher; gemessen
#: 2026-09-25 hob das „besucht" von 27 auf 28.
ZEITRAUM = "-29d"

#: Beschriftungen der Archiv-Fächer (frontend/app/statistik/page.tsx).
ARCHIV_LABELS = {
    "u7t": "bis 7 Tage alt",
    "u30t": "bis 30 Tage",
    "u90t": "bis 90 Tage",
    "u365t": "bis 1 Jahr",
    "mehr_als_1j": "älter als 1 Jahr",
    "unbekannt": "Alter unbekannt",
}

N = f"{hq.NUTZER} AND {hq.AUS_EXPORT}"
T = hq.TAG
F = "{filters}"
SYS = f"distinct_id = '{hq.SYSTEM}'"
ZEIT = "toTimeZone(timestamp, 'Europe/Berlin')"
#: Ereignis mit Dokument. Ein blankes `!= ''` ließe NULL durch.
MIT_DOKUMENT = "notEmpty(ifNull(properties.dokument, ''))"
#: Abo-Anlagen, wie der Rollup sie in den Recherche-Ertrag zählt.
#: `gremien_abo_angelegt` ist das Journal-Ereignis des Frontends; die
#: gleichnamige Protokoll-Art exportiert `analytics_posthog` bewusst nicht.
ABO_ANLAGEN = ("abo_angelegt", "person_abo_angelegt", "abo_uebernommen",
               "gremien_abo_angelegt")
#: Geändert, gelöscht, beendet: der Gegenpart zu den Anlagen.
ABO_AENDERUNGEN = ("abo_geloescht", hq.EV_ABO_GEAENDERT, "gremien_abo_beendet",
                   "gremien_abo_geaendert")
ABO_EREIGNISSE = ABO_ANLAGEN + ABO_AENDERUNGEN
#: Ereignisse, die nur das Protokoll kennt; sie sind keine Feature-Nutzung.
PROTOKOLL_ONLY = ("suchbegriff", hq.EV_VORSCHAU, hq.EV_VORSCHAU_FEHLER, hq.EV_RUECKBLICK,
                  hq.EV_ABO_GEAENDERT, "gremien_abo_geaendert")
#: Die Versand-Läufe: Themen und Mandatsträger (täglich) und Gremien (stündlich,
#: bis zu zwölf Ereignisse am Tag). Mails zählen deshalb immer als Summe.
VERSAND = "event = 'versand' AND distinct_id IN ('anonym:abo-lauf', 'anonym:gremien-abo-lauf')"
#: Eingeschaltete Journal-Ereignisse der Mandatsträger-Seite
#: (frontend/lib/analytics/registry.ts).
MANDATSTRAEGER_EREIGNISSE = (
    "mandatstraeger_filter", "mandatstraeger_seite_geaendert",
    "mandatstraeger_ansicht_gespeichert", "mandatstraeger_ansicht_entfernt",
    "mandatstraeger_export", "mandatstraeger_veraenderungen",
    "ratsansicht_geoeffnet", "ratsansicht_stand")
#: Ereignisse des Storyalarms (frontend/lib/analytics/storyalarm-meldung.ts);
#: `storyalarm_rueckmeldung` kommt aus der Mail auch serverseitig ins Journal.
STORYALARM_EREIGNISSE = (
    "storyalarm_fund_geoeffnet", "storyalarm_filter", "storyalarm_rueckmeldung",
    "storyalarm_gemerkt", "storyalarm_kopiert", "storyalarm_abo", "storyalarm_wunsch")
ABO_SEITE_EREIGNISSE = ("abos_art_gewechselt", "themen_aktion", "person_ausloeser_geaendert",
                        "gremien_abo_angelegt", "gremien_abo_beendet")
#: Der jüngste Tag mit Abo-Bestand (Muster der handgebauten Bestands-Insights).
JUENGSTER_BESTAND = (f"toDate(timestamp) = (SELECT max(toDate(timestamp)) FROM events "
                     f"WHERE event = '{hq.EV_ABO_IM_BESTAND}')")


def _liste(namen) -> str:
    return "(" + ", ".join(f"'{n}'" for n in namen) + ")"


def _merkmal(*ausdruecke) -> str:
    """Die Aufzählungs-Properties eines Ereignisses als EINE Spalte, leere
    weggelassen: „gremium · setzen · leiste". Je Ereignis sind andere Felder
    belegt, eine Spalte je Feld wäre fast überall leer."""
    teile = ", ".join(a if a.startswith("if(") else f"ifNull(toString({a}), '')"
                      for a in ausdruecke)
    return f"arrayStringConcat(arrayFilter(x -> x != '', [{teile}]), ' · ')"


#: Die Kommune nur bei der Ratsansicht: sonst stempelt der Export sie aus dem
#: Pfad, und auf /personen ist sie Rauschen.
MANDATSTRAEGER_MERKMAL = _merkmal(
    "properties.filter", "properties.aktion", "properties.kachel", "properties.art",
    "properties.stand",
    "if(event LIKE 'ratsansicht%', ifNull(toString(properties.kommune), ''), '')",
    "properties.weg")
STORYALARM_MERKMAL = _merkmal(
    "properties.weg", "properties.kategorie", "properties.herkunft", "properties.filter",
    "properties.wert", "properties.urteil", "properties.was", "properties.aktion",
    "properties.takt", "properties.an")
ABO_SEITE_MERKMAL = _merkmal("properties.art", "properties.aktion", "properties.ausloeser",
                             "properties.typ", "properties.weg")


def _zeilen(spalten, paare, quelle) -> str:
    """Feste Zeilen (Beschriftung, Zahl) aus EINER Abfrage, auch mit Nullen und
    in der angegebenen Reihenfolge. Ein GROUP BY ließe leere Fächer weg."""
    tupel = ", ".join(f"tuple('{label}', {ausdruck})" for label, ausdruck in paare)
    return (f"SELECT tupleElement(p, 1) AS {spalten[0]}, tupleElement(p, 2) AS {spalten[1]} "
            f"FROM (SELECT arrayJoin([{tupel}]) AS p FROM {quelle})")


def _je_redakteur_ms() -> str:
    return (f"(SELECT distinct_id, sum(toFloat(properties.dauer_ms)) AS ms FROM events "
            f"WHERE event = 'verweildauer' AND {N} AND {F} GROUP BY distinct_id)")


def _rhythmus_paare():
    paare, obere = [], None
    for untere, label in hq.RHYTHMUS_BAENDER:
        bedingung = f"tage >= {untere}" + (f" AND tage < {obere}" if obere else "")
        paare.append((label, f"countIf({bedingung})"))
        obere = untere
    return paare


def _aelter_als_90():
    faecher = list(hq.ARCHIV_FAECHER)
    return [f for f in faecher[faecher.index("u90t") + 1:] if f != "unbekannt"]


def _serie(x, *y, art="ActionsLineGraph"):
    return {"display": art,
            "chartSettings": {"xAxis": {"column": x},
                              "yAxis": [{"column": s} for s in y]}}


def _i(name, dashboard, beschreibung, hogql, *, quelle="nutzer", anonym=False,
       zeitraum=ZEITRAUM, diagramm=None):
    return {"name": name, "dashboard": dashboard, "beschreibung": beschreibung,
            "hogql": hogql, "quelle": quelle, "anonym": anonym, "zeitraum": zeitraum,
            "diagramm": diagramm or {}}


NU, PR = DASHBOARD_NUTZUNG, DASHBOARD_PROTOKOLL
LEER_BIS_EXPORT = " Bleibt leer, bis der erweiterte PostHog-Export läuft."

INSIGHTS = [
    # ------------------------------------------------------------------ Nutzung
    _i("Aktive Redakteure je Kalenderwoche (WAU)", NU,
       "Verschiedene Redakteure mit mindestens einem Ereignis je Woche (ab Montag). "
       "Randwochen zählen nur die Tage im Zeitraum.",
       f"SELECT toStartOfWeek({T}, 1) AS Woche, count(DISTINCT distinct_id) AS Redakteure "
       f"FROM events WHERE {N} AND {F} GROUP BY Woche ORDER BY Woche",
       diagramm=_serie("Woche", "Redakteure", art="ActionsBar")),
    _i("Aktive Redakteure je Tag (DAU)", NU,
       "Verschiedene Redakteure mit mindestens einem Ereignis je Kalendertag (Berlin).",
       f"SELECT {T} AS Tag, count(DISTINCT distinct_id) AS Redakteure "
       f"FROM events WHERE {N} AND {F} GROUP BY Tag ORDER BY Tag",
       diagramm=_serie("Tag", "Redakteure", art="ActionsBar")),
    _i("Aktive Arbeitszeit im Zeitraum (gesamt, Median, Mittel)", NU,
       "Summe der gedeckelten Verweildauer und je aktivem Redakteur Median und Mittel. "
       "Der Median beschreibt den typischen Menschen, das Mittel zieht ein Vielnutzer hoch.",
       f"SELECT `Stunden gesamt`, `aktive Redakteure`, `Median (min)`, `Mittel (min)` "
       f"FROM (SELECT round(sum(ms) / 3600000, 1) AS `Stunden gesamt`, "
       f"count() AS `aktive Redakteure`, arraySort(groupArray(ms)) AS s, "
       # Exakter Median wie kennzahlen.ts: bei gerader Anzahl das Mittel der
       # beiden mittleren Werte (HogQL kennt quantileExactLow/High nicht).
       f"round((arrayElement(s, intDiv(length(s) + 1, 2)) "
       f"+ arrayElement(s, intDiv(length(s), 2) + 1)) / 2 / 60000) AS `Median (min)`, "
       f"round(avg(ms) / 60000) AS `Mittel (min)` FROM {_je_redakteur_ms()})"),
    _i("Aktive Zeit je Redakteur (anonym, Minuten)", NU,
       "Ein Balken je aktivem Redakteur, aufsteigend sortiert. Nur der Rang, keine Kennung.",
       f"SELECT row_number() OVER (ORDER BY ms) AS Rang, round(ms / 60000) AS Minuten "
       f"FROM {_je_redakteur_ms()} ORDER BY Rang",
       anonym=True, diagramm=_serie("Rang", "Minuten", art="ActionsBar")),
    _i("Portale angesehen (von allen erfassten)", NU,
       "Wie viele der erfassten Portale im Zeitraum jemand angesehen hat (Seitenaufruf oder "
       "PDF). Die Gesamtzahl kommt aus dem jüngsten Ereignis datenbestand."
       + LEER_BIS_EXPORT.replace("Bleibt leer", "Die Gesamtzahl bleibt leer"),
       f"SELECT angesehen AS `Portale angesehen`, erfasst AS `Portale erfasst`, "
       f"if(erfasst > 0, round(100 * angesehen / erfasst), NULL) AS `Anteil in Prozent` "
       f"FROM (SELECT (SELECT count(DISTINCT properties.kommune) FROM events "
       f"WHERE event IN ('$pageview', 'pdf_opened') AND {N} AND {F} "
       f"AND notEmpty(ifNull(properties.kommune, ''))) AS angesehen, "
       f"(SELECT toInt(properties.portale) FROM events WHERE event = '{hq.EV_DATENBESTAND}' "
       f"AND {SYS} ORDER BY timestamp DESC LIMIT 1) AS erfasst)"),
    _i("Zugriffe auf Dokumente älter als 90 Tage", NU,
       "Anteil gegen die Zugriffe mit bekanntem Dokumentalter; unbekanntes Alter zählt weder "
       "dafür noch dagegen. Die Kernzahl für das 12-Jahres-Archiv." + LEER_BIS_EXPORT,
       f"SELECT countIf(fach IN {_liste(_aelter_als_90())}) AS `älter als 90 Tage`, "
       f"countIf(fach != 'unbekannt') AS `Alter bekannt`, "
       f"if(`Alter bekannt` > 0, round(100 * `älter als 90 Tage` / `Alter bekannt`, 1), NULL) "
       f"AS `Anteil in Prozent` FROM (SELECT properties.archiv_fach AS fach FROM events "
       f"WHERE {N} AND {F} AND fach IS NOT NULL)"),
    _i("Archiv-Tiefe der geöffneten Dokumente", NU,
       "Wie alt war das Dokument, das jemand aufgeschlagen hat? Je Ereignis mit Dokument."
       + LEER_BIS_EXPORT,
       _zeilen(("Alter", "Zugriffe"),
               [(ARCHIV_LABELS[f], f"countIf(properties.archiv_fach = '{f}')")
                for f in hq.ARCHIV_FAECHER],
               f"events WHERE {N} AND {F} AND {MIT_DOKUMENT}"),
       diagramm=_serie("Alter", "Zugriffe", art="ActionsBar")),
    _i("Bisher angemeldet (kumuliert)", NU,
       "Wie viele verschiedene Redakteure bis zu diesem Tag je da waren, über die ganze "
       "Datenhistorie (der Datumsfilter greift hier nicht). Bewusst ohne Nenner.",
       f"SELECT Tag, sum(neu) OVER (ORDER BY Tag) AS `bisher angemeldet`, "
       f"neu AS `neu an diesem Tag` FROM (SELECT erster AS Tag, count() AS neu "
       f"FROM (SELECT distinct_id, min({T}) AS erster FROM events WHERE {N} AND {F} "
       f"GROUP BY distinct_id) GROUP BY Tag) ORDER BY Tag",
       zeitraum=None, diagramm=_serie("Tag", "bisher angemeldet")),
    _i("Anmeldungen je Tag", NU,
       "Ereignis login je Kalendertag.",
       f"SELECT {T} AS Tag, count() AS Anmeldungen FROM events "
       f"WHERE event = 'login' AND {N} AND {F} GROUP BY Tag ORDER BY Tag",
       diagramm=_serie("Tag", "Anmeldungen", art="ActionsBar")),
    _i("Zugangsanfragen und Freischaltungen", NU,
       "Abgewiesene Anmeldungen nach Ausgang der Mail an den Admin (erste, erneut, "
       "schon_gemeldet, voll, fehler) und Freischaltungen aus der Mail "
       "nach Art (domain, adresse). Beide ohne Person.",
       f"SELECT event AS Ereignis, coalesce(properties.mail, properties.art) AS Ausgang, "
       f"count() AS Anzahl FROM events WHERE event IN ('login_abgelehnt', 'zugang_freigeschaltet') "
       f"AND {hq.AUS_EXPORT} AND {F} GROUP BY Ereignis, Ausgang ORDER BY Ereignis, Anzahl DESC",
       quelle="system"),
    _i("Vom Besuch zur Arbeit zum Abo", NU,
       "Gearbeitet heißt: mindestens eine Recherche-Aktion und mindestens zehn Minuten aktive "
       "Zeit im Zeitraum. Abonniert zählt nur, wer im Zeitraum auch da war und ein Abo angelegt "
       "hat oder im jüngsten Bestand steht; daneben alle Abonnenten des Bestands.",
       f"SELECT count() AS besucht, countIf(gearbeitet) AS gearbeitet, "
       f"countIf(abonniert) AS abonniert, "
       f"(SELECT count(DISTINCT properties.abonnent) FROM events "
       f"WHERE event = '{hq.EV_ABO_IM_BESTAND}' AND {SYS} AND {JUENGSTER_BESTAND}) "
       f"AS `Abonnenten gesamt` "
       f"FROM (SELECT distinct_id, "
       f"countIf(event IN {_liste(sorted(hq.ARBEIT_FEATURES))}) > 0 "
       f"AND sumIf(toFloat(properties.dauer_ms), event = 'verweildauer') >= {ARBEIT_MIN_MS} "
       f"AS gearbeitet, "
       f"countIf(event IN {_liste(ABO_ANLAGEN)}) > 0 OR distinct_id IN "
       f"(SELECT properties.abonnent FROM events WHERE event = '{hq.EV_ABO_IM_BESTAND}' "
       f"AND {SYS} AND {JUENGSTER_BESTAND}) AS abonniert "
       f"FROM events WHERE {N} AND {F} GROUP BY distinct_id)"),
    _i("Seitenaufrufe je Bereich", NU,
       "Seitenaufrufe von Redakteuren je Bereich der App.",
       f"SELECT properties.bereich AS Bereich, count() AS Seitenaufrufe FROM events "
       f"WHERE event = '$pageview' AND {N} AND {F} AND Bereich IS NOT NULL "
       f"GROUP BY Bereich ORDER BY Seitenaufrufe DESC",
       diagramm=_serie("Bereich", "Seitenaufrufe", art="ActionsBar")),
    _i("Feature-Nutzung im Zeitraum", NU,
       "Aktionen aus dem Journal und Abo-Anlagen je Ereignisname, ohne Seitenaufrufe, "
       "Verweildauer und Protokoll-Einträge.",
       f"SELECT event AS Ereignis, count() AS Anzahl, count(DISTINCT distinct_id) AS Redakteure "
       f"FROM events WHERE {N} AND {F} AND properties.$lib = 'ratsmonitor-journal' "
       f"AND event NOT IN {_liste(('$pageview', 'verweildauer') + PROTOKOLL_ONLY)} "
       f"GROUP BY Ereignis ORDER BY Anzahl DESC",
       diagramm=_serie("Ereignis", "Anzahl", art="ActionsBar")),
    _i("Recherche-Ertrag", NU,
       "Was bei der Recherche herauskam: Suchen, geöffnete PDFs und Profile, neu erstellte "
       "Zusammenfassungen, Feedback, angelegte Abos. Suchen ohne Tipp-Zwischenstände (ein Begriff, "
       "auf den derselbe Redakteur binnen 4 Sekunden einen weiteren folgen lässt).",
       _zeilen(("Ertrag", "Anzahl"), [
           ("Suchen", f"countIf({hq.SUCHE})"),
           ("PDFs geöffnet", "countIf(event = 'pdf_opened')"),
           ("Personenprofile geöffnet", "countIf(event = 'person_opened')"),
           ("Zusammenfassungen neu erstellt", "countIf(event = 'summary_regenerated')"),
           ("Feedback gesendet", "countIf(event = 'feedback_sent')"),
           ("Abos angelegt", f"countIf(event IN {_liste(ABO_ANLAGEN)})"),
       ], f"events WHERE {N} AND {F}"),
       diagramm=_serie("Ertrag", "Anzahl", art="ActionsBar")),
    _i("Volltextsuchen je Tag", NU,
       "Anfragen an den Suchdienst je Tag, wie im Rollup: auch ohne Anmeldung, ohne "
       "Systemereignisse und Test-Konto.",
       f"SELECT {T} AS Tag, count() AS Volltextsuchen FROM events "
       f"WHERE event = 'search_performed' AND properties.quelle = 'search' "
       f"AND distinct_id != '{hq.SYSTEM}' AND isNull(properties.testkonto) AND {F} "
       f"GROUP BY Tag ORDER BY Tag",
       quelle="system", diagramm=_serie("Tag", "Volltextsuchen", art="ActionsBar")),
    _i("Meistgeöffnete Dokumente", NU,
       "Dokumente mit den meisten Zugriffen durch Redakteure.",
       f"SELECT properties.dokument AS Dokument, count() AS Zugriffe, "
       f"count(DISTINCT distinct_id) AS Redakteure FROM events "
       f"WHERE {N} AND {F} AND {MIT_DOKUMENT} GROUP BY Dokument "
       f"ORDER BY Zugriffe DESC LIMIT 50"),
    _i(f"Wiederkehr-Rhythmus (letzte {RHYTHMUS_FENSTER} Tage)", NU,
       "Aktive Tage je Redakteur in den letzten 28 Tagen, in Bänder sortiert. Ohne Kennung, "
       "unabhängig vom Datumsfilter.",
       _zeilen(("Rhythmus", "Redakteure"), _rhythmus_paare(),
               f"(SELECT distinct_id, count(DISTINCT {T}) AS tage FROM events WHERE {N} "
               f"AND {F} AND {T} >= toDate(toTimeZone(now(), 'Europe/Berlin')) - {RHYTHMUS_FENSTER - 1} "
               f"GROUP BY distinct_id)"),
       anonym=True, zeitraum=None, diagramm=_serie("Rhythmus", "Redakteure", art="ActionsBar")),
    _i("Abo-Bestand je Art (Abos und Abonnenten)", NU,
       "Täglicher Snapshot aus abos.json, ohne Eigen-Traffic. Nutzer je Art erst ab 26.09.2026, "
       "Gremien- und Sitzungs-Abos ab 07.10.2026.",
       f"SELECT {T} AS Tag, max(toInt(properties.aktive_abos)) AS `aktive Abos`, "
       f"max(toInt(properties.themen_abos)) AS `Themen-Abos`, "
       f"max(toInt(properties.personen_abos)) AS `Mandatsträger-Abos`, "
       f"max(toInt(properties.nutzer_mit_abo)) AS Abonnenten, "
       f"max(toInt(properties.nutzer_mit_themen_abo)) AS `Nutzer mit Themen-Abo`, "
       f"max(toInt(properties.nutzer_mit_personen_abo)) AS `Nutzer mit Mandatsträger-Abo`, "
       f"max(toInt(properties.gremien_abos)) AS `Gremien-Abos`, "
       f"max(toInt(properties.nutzer_mit_gremien_abo)) AS `Nutzer mit Gremien-Abo` "
       f"FROM events WHERE event = '{hq.EV_ABO_BESTAND}' AND {SYS} AND {F} "
       f"GROUP BY Tag ORDER BY Tag",
       quelle="system", zeitraum="-60d",
       diagramm=_serie("Tag", "aktive Abos", "Themen-Abos", "Mandatsträger-Abos",
                       "Gremien-Abos", "Nutzer mit Themen-Abo",
                       "Nutzer mit Mandatsträger-Abo", "Nutzer mit Gremien-Abo")),
    _i("Abo-Mails je Art (versandt)", NU,
       "Versand-Ereignisse des Themen- und des Gremien-Laufs je Woche, summiert über alle "
       "Läufe, ohne Eigen-Traffic. Aufteilung nach Art ab 26.09.2026, Gremien-Mails ab "
       "08.10.2026. Öffnungen werden bewusst nicht gemessen.",
       f"SELECT toStartOfWeek({T}, 1) AS Woche, "
       f"sum(toFloat(properties.mails_thema)) AS `Themen-Mails`, "
       f"sum(toFloat(properties.mails_person)) AS `Mandatsträger-Mails`, "
       f"sum(toFloat(properties.mails_gremium)) AS `Gremien-Mails`, "
       f"sum(toFloat(properties.mails)) AS `Mails gesamt` FROM events "
       f"WHERE {VERSAND} AND {F} "
       f"GROUP BY Woche ORDER BY Woche",
       quelle="system", zeitraum="-90d",
       diagramm=_serie("Woche", "Themen-Mails", "Mandatsträger-Mails", "Gremien-Mails",
                       "Mails gesamt", art="ActionsBar")),
    _i("Klicks aus Abo-Mails je Art", NU,
       "Klicks über /api/klick je Woche. Ohne Art: Mails von vor der Aufteilung (26.09.2026).",
       f"SELECT toStartOfWeek({T}, 1) AS Woche, "
       f"countIf(properties.abo_art = 'thema') AS Themen, "
       f"countIf(properties.abo_art = 'person') AS `Mandatsträger`, "
       f"countIf(properties.abo_art = 'gremium') AS Gremien, "
       f"countIf(isNull(properties.abo_art) "
       f"OR properties.abo_art NOT IN ('thema', 'person', 'gremium')) "
       f"AS `ohne Art` FROM events WHERE event = 'abo_klick' AND {N} AND {F} "
       f"GROUP BY Woche ORDER BY Woche",
       zeitraum="-90d",
       diagramm=_serie("Woche", "Themen", "Mandatsträger", "Gremien", "ohne Art",
                       art="ActionsBar")),
    _i("Klicks je versandter Abo-Mail", NU,
       "Klicks auf versandte Mails im Zeitraum, gesamt und je Art. Untergrenze: Öffnungen "
       "werden bewusst nicht gemessen, und ein Empfänger kann mehrfach klicken.",
       f"SELECT k.klicks AS Klicks, m.mails AS Mails, "
       f"if(m.mails > 0, round(100 * k.klicks / m.mails, 1), NULL) AS `Klicks je Mail in Prozent`, "
       f"k.thema AS `Klicks Themen`, m.thema AS `Mails Themen`, "
       f"k.person AS `Klicks Mandatsträger`, m.person AS `Mails Mandatsträger`, "
       f"k.gremium AS `Klicks Gremien`, m.gremium AS `Mails Gremien` "
       f"FROM (SELECT count() AS klicks, countIf(properties.abo_art = 'thema') AS thema, "
       f"countIf(properties.abo_art = 'person') AS person, "
       f"countIf(properties.abo_art = 'gremium') AS gremium FROM events "
       f"WHERE event = 'abo_klick' AND {N} AND {F}) AS k "
       f"CROSS JOIN (SELECT sum(toFloat(properties.mails)) AS mails, "
       f"sum(toFloat(properties.mails_thema)) AS thema, "
       f"sum(toFloat(properties.mails_person)) AS person, "
       f"sum(toFloat(properties.mails_gremium)) AS gremium FROM events "
       f"WHERE {VERSAND} AND {F}) AS m"),
    _i("Feedback zu Abo-Mails", NU,
       "Knopf „Feedback zu dieser Mail geben“ je Woche: geklickt (über /api/klick, vor dem "
       "Login), Dialog geöffnet, Feedback gesendet, dazu Gesendete je Abo-Art. Ab 09.10.2026.",
       f"SELECT toStartOfWeek({T}, 1) AS Woche, "
       f"countIf(event = 'abo_klick' AND properties.zielart = 'feedback') AS Geklickt, "
       f"countIf(event = 'mail_feedback' AND properties.schritt = 'geoeffnet') AS `Geöffnet`, "
       f"countIf(event = 'mail_feedback' AND properties.schritt = 'gesendet') AS Gesendet, "
       f"countIf(event = 'mail_feedback' AND properties.schritt = 'gesendet' "
       f"AND properties.abo_art = 'thema') AS `Gesendet Themen`, "
       f"countIf(event = 'mail_feedback' AND properties.schritt = 'gesendet' "
       f"AND properties.abo_art = 'person') AS `Gesendet Mandatsträger`, "
       f"countIf(event = 'mail_feedback' AND properties.schritt = 'gesendet' "
       f"AND properties.abo_art = 'gremium') AS `Gesendet Gremien` "
       f"FROM events WHERE event IN ('abo_klick', 'mail_feedback') AND {N} AND {F} "
       f"GROUP BY Woche ORDER BY Woche",
       zeitraum="-90d",
       diagramm=_serie("Woche", "Geklickt", "Geöffnet", "Gesendet", art="ActionsBar")),
    _i("Abonnierte Themen (aktueller Bestand)", NU,
       "Je Thema die Zahl der Abonnenten am jüngsten Bestands-Tag. Titel = Abo-Titel (ohne "
       "eigenen Titel der Satz, max. 80 Zeichen). Ohne Eigen-Traffic.",
       "SELECT properties.titel AS Thema, count(DISTINCT properties.abonnent) AS Abonnenten, "
       "countIf(properties.aktiv = true) AS aktiv, max(toDate(timestamp)) AS Stand FROM events "
       "WHERE event = 'abo_im_bestand' AND properties.abo_art = 'thema' AND "
       + JUENGSTER_BESTAND + " GROUP BY Thema ORDER BY Abonnenten DESC, Thema",
       quelle="system", zeitraum=None),
    _i("Beobachtete Mandatsträger (aktueller Bestand)", NU,
       "Je Mandatsträger die Zahl der Beobachter am jüngsten Bestands-Tag. Ohne Eigen-Traffic.",
       "SELECT properties.titel AS Mandatstraeger, any(properties.kommunen) AS Kommunen, "
       "count(DISTINCT properties.abonnent) AS Beobachter, "
       "countIf(properties.aktiv = true) AS aktiv, max(toDate(timestamp)) AS Stand FROM events "
       "WHERE event = 'abo_im_bestand' AND properties.abo_art = 'person' AND "
       + JUENGSTER_BESTAND + " GROUP BY Mandatstraeger ORDER BY Beobachter DESC, Mandatstraeger",
       quelle="system", zeitraum=None),
    _i("Abonnierte Gremien und Sitzungen (aktueller Bestand)", NU,
       "Je Gremien- oder Sitzungs-Abo die Zahl der Abonnenten am jüngsten Bestands-Tag. "
       "Kommune ist das Portal-Kürzel. Ohne Eigen-Traffic.",
       "SELECT properties.titel AS Titel, properties.typ AS Typ, "
       "properties.kommune AS Kommune, count(DISTINCT properties.abonnent) AS Abonnenten, "
       "countIf(properties.aktiv = true) AS aktiv, max(toDate(timestamp)) AS Stand FROM events "
       "WHERE event = 'abo_im_bestand' AND properties.abo_art = 'gremium' AND "
       + JUENGSTER_BESTAND + " GROUP BY Titel, Typ, Kommune ORDER BY Abonnenten DESC, Titel",
       quelle="system", zeitraum=None),
    _i("Abos je Redakteur (Pseudonym)", NU,
       "Was jede Person (Pseudonym) verfolgt, am jüngsten Bestands-Tag. Aufgelöst wird nur "
       "lokal (analytics_aufloesung.py).",
       "SELECT properties.abonnent AS Pseudonym, "
       "arrayStringConcat(groupArrayIf(properties.titel, properties.abo_art = 'thema'), ' · ') "
       "AS Themen, "
       "arrayStringConcat(groupArrayIf(properties.titel, properties.abo_art = 'person'), ' · ') "
       "AS Mandatstraeger, "
       "arrayStringConcat(groupArrayIf(properties.titel, properties.abo_art = 'gremium'), ' · ') "
       "AS Gremien FROM events WHERE event = 'abo_im_bestand' AND "
       + JUENGSTER_BESTAND + " GROUP BY Pseudonym ORDER BY Pseudonym",
       quelle="system", zeitraum=None),
    _i("Mandatsträger-Seite: Aktionen", NU,
       "Was auf der Mandatsträger-Seite und in der Ratsansicht getan wird, je Ereignis und "
       "Merkmal (Filterart, Aktion, Kachel, Exportart, Kommune der Ratsansicht, Weg). Nie der "
       "gewählte Wert, nur seine Art.",
       f"SELECT event AS Ereignis, "
       f"{MANDATSTRAEGER_MERKMAL} "
       f"AS Merkmal, count() AS Anzahl, count(DISTINCT distinct_id) AS Redakteure FROM events "
       f"WHERE event IN {_liste(MANDATSTRAEGER_EREIGNISSE)} AND {N} AND {F} "
       f"GROUP BY Ereignis, Merkmal ORDER BY Ereignis, Anzahl DESC"),
    _i("Storyalarm: Aktionen", NU,
       "Was im Storyalarm getan wird, je Ereignis und Merkmal: Fund geöffnet (Weg, Kategorie, "
       "Herkunft), Filter, Einschätzung (Urteil, Weg Ansicht oder Mail), Merken, Kopieren, Abo "
       "und Wunsch fürs eigene Gebiet. Nie ein Titel, nur Schlüssel aus dem Katalog.",
       f"SELECT event AS Ereignis, "
       f"{STORYALARM_MERKMAL} "
       f"AS Merkmal, count() AS Anzahl, count(DISTINCT distinct_id) AS Redakteure FROM events "
       f"WHERE event IN {_liste(STORYALARM_EREIGNISSE)} AND {N} AND {F} "
       f"GROUP BY Ereignis, Merkmal ORDER BY Ereignis, Anzahl DESC"),
    _i("Seiten anpassen (Heute, Mandatsträger)", NU,
       "Wer die Spalte auf Heute oder die Startseite der Mandatsträger umstellt: je Ereignis, "
       "Aktion, Kasten bzw. Kachel und Weg. Aktion „offen“ ist das Aufklappen eines Kastens im "
       "Akkordeon der Heute-Spalte (Weg kopf oder taste), nur zweispaltig gezählt: einspaltig "
       "klappt man flüchtig auf und zu, das bleibt ungezählt.",
       f"SELECT event AS Ereignis, properties.aktion AS Aktion, "
       f"coalesce(properties.kasten, properties.kachel) AS `Kasten oder Kachel`, "
       f"properties.weg AS Weg, count() AS Anzahl, count(DISTINCT distinct_id) AS Redakteure "
       f"FROM events WHERE event IN ('heute_spalte_geaendert', 'mandatstraeger_seite_geaendert') "
       f"AND {N} AND {F} GROUP BY Ereignis, Aktion, `Kasten oder Kachel`, Weg "
       f"ORDER BY Ereignis, Anzahl DESC"),
    _i("Gebietswahl: Karte und Liste", NU,
       "Bedienung von „Mein Gebiet“: Auswahl je Aktion und Weg (karte, liste, leiste), "
       "Gebietswechsel samt Abbruch und Rückgängig, Zoom und Ansicht der Karte, Suche "
       "(Ergebnisart, nie der Begriff) und Kommunen-Vorschläge je Weg. Zeigt, ob die Karte "
       "die Liste ablöst. Dazu geteilte Links in ein fremdes Gebiet (gast_gebiet: angezeigt "
       "oder „Zu meinem Gebiet“, Merkmal ist die Seite).",
       f"SELECT event AS Ereignis, coalesce(properties.aktion, toString(properties.bescheid)) AS Aktion, "
       f"coalesce(properties.weg, properties.ansicht, properties.ergebnis, properties.seite) AS `Weg oder Merkmal`, "
       f"count() AS Anzahl, count(DISTINCT distinct_id) AS Redakteure FROM events "
       f"WHERE event IN ('gebiet_geaendert', 'gebiet_karte', 'kommune_gewuenscht', 'gast_gebiet') AND {N} AND {F} "
       f"GROUP BY Ereignis, Aktion, `Weg oder Merkmal` ORDER BY Ereignis, Anzahl DESC"),
    _i("Abos-Seite und Themen-Karten", NU,
       "Bedienung auf /abos: Wechsel der Abo-Art, Aktionen der Themen-Karten, Auslöser der "
       "Personen-Abos, Gremien-Abos angelegt und beendet; je Ereignis und Merkmal.",
       f"SELECT event AS Ereignis, "
       f"{ABO_SEITE_MERKMAL} "
       f"AS Merkmal, count() AS Anzahl, count(DISTINCT distinct_id) AS Redakteure FROM events "
       f"WHERE event IN {_liste(ABO_SEITE_EREIGNISSE)} AND {N} AND {F} "
       f"GROUP BY Ereignis, Merkmal ORDER BY Ereignis, Anzahl DESC"),

    # ---------------------------------------------------------------- Protokoll
    _i("Vorschauen im Themen-Monitoring", PR,
       "Jede Eingabe auf /themen-monitoring mit der daraus gebauten Regel und den Zahlen, "
       "jüngste zuerst. Gescheiterte Vorschauen mit Fehlermeldung. Begriffe: Gruppen durch "
       "Semikolon, Begriffe einer Gruppe durch senkrechten Strich getrennt." + LEER_BIS_EXPORT,
       f"SELECT {ZEIT} AS Zeit, distinct_id AS Pseudonym, "
       f"if(event = '{hq.EV_VORSCHAU_FEHLER}', 'gescheitert', 'Vorschau') AS Art, "
       f"properties.satz AS Satz, properties.hinweis AS `Nachgeschärft`, "
       f"properties.regel_begriffe AS Begriffe, properties.regel_orte AS Orte, "
       f"properties.regel_slugs AS Kommunen, properties.regel_not AS Nicht, "
       f"toInt(properties.treffer_n) AS Treffer, toInt(properties.knapp_n) AS `knapp daneben`, "
       f"toInt(properties.kandidaten) AS Kandidaten, toInt(properties.geprueft) AS `geprüft`, "
       f"round(toFloat(properties.dauer_ms) / 1000, 1) AS Sekunden, "
       f"properties.regel_begruendung AS `Begründung der Regel`, properties.meldung AS Fehler "
       f"FROM events WHERE event IN {_liste((hq.EV_VORSCHAU, hq.EV_VORSCHAU_FEHLER))} "
       f"AND {N} AND {F} ORDER BY timestamp DESC LIMIT 1000"),
    _i("Treffer je Vorschau (aufgeklappt)", PR,
       "Eine Zeile je zurückgekommenem Dokument aus Vorschau und Rückblick, mit Begründung "
       "und Fundstelle; knapp verworfene Dokumente stehen als eigene Liste." + LEER_BIS_EXPORT,
       f"SELECT Zeit, Pseudonym, Art, Satz, tupleElement(t, 1) AS Liste, "
       f"JSONExtractString(tupleElement(t, 2), 'betreff') AS Betreff, "
       f"JSONExtractString(tupleElement(t, 2), 'kommune') AS Kommune, "
       f"JSONExtractString(tupleElement(t, 2), 'gremium') AS Gremium, "
       f"JSONExtractString(tupleElement(t, 2), 'datum') AS Datum, "
       f"if(JSONHas(tupleElement(t, 2), 'konfidenz'), "
       f"round(100 * JSONExtractFloat(tupleElement(t, 2), 'konfidenz')), NULL) "
       f"AS `Konfidenz in Prozent`, "
       f"JSONExtractString(tupleElement(t, 2), 'begruendung') AS `Begründung`, "
       f"JSONExtractString(tupleElement(t, 2), 'fundstelle') AS Fundstelle, "
       f"JSONExtractString(tupleElement(t, 2), 'pdf_view_url') AS PDF "
       f"FROM (SELECT timestamp, {ZEIT} AS Zeit, distinct_id AS Pseudonym, "
       f"if(event = '{hq.EV_RUECKBLICK}', 'Rückblick', 'Vorschau') AS Art, "
       f"properties.satz AS Satz, arrayJoin(arrayConcat("
       f"arrayMap(x -> tuple('Treffer', x), JSONExtractArrayRaw(ifNull(toString(properties.treffer_liste), '[]'))), "
       f"arrayMap(x -> tuple('knapp daneben', x), "
       f"JSONExtractArrayRaw(ifNull(toString(properties.knapp_liste), '[]'))))) AS t "
       f"FROM events WHERE event IN {_liste((hq.EV_VORSCHAU, hq.EV_RUECKBLICK))} "
       f"AND {N} AND {F}) ORDER BY timestamp DESC LIMIT 2000"),
    _i("Rückblicke (90 Tage)", PR,
       "Die 90-Tage-Rückblicke beim Anlegen eines Abos, jüngste zuerst." + LEER_BIS_EXPORT,
       f"SELECT {ZEIT} AS Zeit, distinct_id AS Pseudonym, properties.titel AS Titel, "
       f"properties.satz AS Satz, properties.regel_begriffe AS Begriffe, "
       f"toInt(properties.treffer_n) AS Treffer, toInt(properties.kandidaten) AS Kandidaten, "
       f"toInt(properties.geprueft) AS `geprüft`, toInt(properties.tage) AS Tage, "
       f"round(toFloat(properties.dauer_ms) / 1000, 1) AS Sekunden FROM events "
       f"WHERE event = '{hq.EV_RUECKBLICK}' AND {N} AND {F} ORDER BY timestamp DESC LIMIT 1000"),
    _i("Abo-Ereignisse", PR,
       "Angelegt, übernommen, geändert, gelöscht: je Ereignis Titel, bei Mandatsträgern die "
       "Person, bei Änderungen alter und neuer Satz. Änderungen erst mit dem erweiterten Export. "
       "Gremien- und Sitzungs-Abos mit Typ, Kommune und Takt.",
       f"SELECT {ZEIT} AS Zeit, distinct_id AS Pseudonym, multiIf("
       f"event = 'abo_angelegt', 'Themen-Abo angelegt', "
       f"event = 'person_abo_angelegt', 'Mandatsträger-Abo angelegt', "
       f"event = 'abo_uebernommen', 'Abo übernommen', "
       f"event = 'abo_geloescht', 'Abo gelöscht', "
       f"event = '{hq.EV_ABO_GEAENDERT}', 'Abo geändert', "
       f"event = 'gremien_abo_angelegt', 'Gremien-Abo angelegt', "
       f"event = 'gremien_abo_beendet', 'Gremien-Abo beendet', "
       f"event = 'gremien_abo_geaendert', 'Gremien-Abo geändert', event) AS Art, "
       f"properties.titel AS Titel, properties.person_id AS Person, "
       f"properties.satz AS Satz, properties.satz_alt AS `Satz vorher`, "
       f"properties.rhythmus AS Rhythmus, properties.typ AS Typ, "
       f"properties.kommune AS Kommune, properties.takt AS Takt FROM events "
       f"WHERE event IN {_liste(ABO_EREIGNISSE)} AND {N} AND {F} "
       f"ORDER BY timestamp DESC LIMIT 1000"),
    _i("Suchbegriffe gebündelt", PR,
       "Gleiche Begriffe zusammengefasst (Groß- und Kleinschreibung egal). Schreibweise und "
       "Trefferzahl des jüngsten Vorkommens. Ohne Tipp-Zwischenstände.",
       f"SELECT argMax(trim(properties.begriff), timestamp) AS Suchbegriff, count() AS Mal, "
       f"argMax(toInt(properties.treffer), timestamp) AS Treffer, max({ZEIT}) AS zuletzt "
       f"FROM events WHERE {hq.SUCHE} AND {N} AND {F} "
       f"AND trim(ifNull(properties.begriff, '')) != '' "
       f"GROUP BY lower(trim(properties.begriff)) ORDER BY Mal DESC, zuletzt DESC LIMIT 500"),
    _i("Suchbegriffe ohne Treffer (gebündelt)", PR,
       "Begriffe, deren jüngste Suche nichts fand. Dort fehlt ein Dokument oder ein Synonym.",
       f"SELECT argMax(trim(properties.begriff), timestamp) AS Suchbegriff, count() AS Mal, "
       f"argMax(toInt(properties.treffer), timestamp) AS Treffer, max({ZEIT}) AS zuletzt "
       f"FROM events WHERE {hq.SUCHE} AND {N} AND {F} "
       f"AND trim(ifNull(properties.begriff, '')) != '' "
       f"GROUP BY lower(trim(properties.begriff)) HAVING Treffer = 0 "
       f"ORDER BY Mal DESC, zuletzt DESC LIMIT 500"),
    _i("Protokoll je Pseudonym", PR,
       "Wer wie viel eingegeben hat, je Pseudonym. Aufgelöst wird nur lokal "
       "(analytics_aufloesung.py).",
       f"SELECT distinct_id AS Pseudonym, "
       f"countIf(event IN {_liste((hq.EV_VORSCHAU, hq.EV_VORSCHAU_FEHLER))}) AS Vorschauen, "
       f"countIf(event = '{hq.EV_RUECKBLICK}') AS `Rückblicke`, "
       f"countIf(event IN {_liste(ABO_ANLAGEN)}) AS `Abos angelegt`, "
       f"countIf(event IN {_liste(ABO_AENDERUNGEN)}) "
       f"AS `Abos geändert oder gelöscht`, "
       f"countIf({hq.SUCHE}) AS Suchen, max({ZEIT}) AS zuletzt FROM events "
       f"WHERE event IN {_liste(PROTOKOLL_ONLY + ABO_EREIGNISSE)} AND {N} AND {F} "
       f"GROUP BY Pseudonym ORDER BY count() DESC"),
]


dedupliziert = hq.dedupliziert


def insight_query(d: dict) -> dict:
    """Die PostHog-Query eines Insights: HogQL als Datenvisualisierung."""
    quelle = {"kind": "HogQLQuery", "query": dedupliziert(d["hogql"])}
    if "{filters}" in d["hogql"]:
        # Ohne eigenen Zeitraum ganze Historie: `{filters}` trägt dann nur den
        # Testkonto-Filter (Kacheln, die ihr Fenster selbst rechnen).
        quelle["filters"] = {"dateRange": {"date_from": d.get("zeitraum") or "all"}}
        if d.get("quelle") == "nutzer":
            # Der Testkonto-Filter des Projekts (Kohorte, `testkonto`, Alt-
            # Pseudonym vom 23.09.); nur für Nutzer-Kennzahlen, Systemereignisse
            # tragen ohnehin keine Person.
            quelle["filters"]["filterTestAccounts"] = True
    query = {"kind": "DataVisualizationNode", "source": quelle}
    query.update(d.get("diagramm") or {})
    return query


# --------------------------------------------------------------------------
# Abgleich
# --------------------------------------------------------------------------
class ApiFehler(Exception):
    """Nicht-2xx der PostHog-API. Die Meldung nennt nie den Key."""

    def __init__(self, status, text):
        super().__init__(f"HTTP {status}: {text}")
        self.status = status
        self.text = text


def _p(pfad: str) -> str:
    return f"/api/projects/{PROJEKT}{pfad}"


def _alle(api, pfad):
    """Alle Ergebnisse einer Listen-Antwort, über `next` hinweg."""
    while pfad:
        antwort = api("GET", pfad)
        yield from antwort.get("results") or ()
        naechste = antwort.get("next")
        if not naechste:
            break
        teile = urllib.parse.urlsplit(naechste)
        pfad = teile.path + (f"?{teile.query}" if teile.query else "")


def _dashboard_id(api, name):
    """ID des Dashboards oder None, wenn es (noch) nicht existiert."""
    if name in DASHBOARD_IDS:
        return DASHBOARD_IDS[name]
    for d in _alle(api, _p("/dashboards/?limit=200")):
        if d.get("name") == name and not d.get("deleted"):
            return d["id"]
    return None


class AbfrageFehler(Exception):
    """Mindestens eine Insight-Query rechnet nicht; die Meldung nennt die Namen."""


def pruefe_abfragen(api, definitionen) -> None:
    """Rechnet jede Query einmal gegen die Query-API (liest nur).

    Sammelt alle Fehler, statt beim ersten aufzuhören: ein Lauf soll alle
    kaputten Insights auf einmal nennen."""
    fehler = []
    for d in definitionen:
        try:
            api("POST", _p("/query/"), {"query": insight_query(d)["source"]})
        except ApiFehler as exc:
            fehler.append(f"{d['name']}: {exc.text[:300]}")
    if fehler:
        raise AbfrageFehler("Query rechnet nicht:\n  " + "\n  ".join(fehler))


class Kollision(Exception):
    """Ein fremdes (handgebautes) Insight trägt den Namen eines eigenen."""


def _vorhandenes(api, name):
    """Das eigene Insight dieses Namens oder None.

    Exakt per Name; eigen ist, was `as-code` trägt oder in `UEBERNOMMEN` steht.
    Gibt es nur ein fremdes gleichen Namens, wirft das `Kollision`: es zu
    überschreiben wäre ein Eingriff in Handarbeit, ein zweites daneben zu legen
    machte die Namenssuche beim nächsten Lauf mehrdeutig."""
    pfad = _p(f"/insights/?search={urllib.parse.quote(name)}&limit=100")
    gleich = [i for i in _alle(api, pfad) if i.get("name") == name and not i.get("deleted")]
    eigene = [i for i in gleich
              if TAG_AS_CODE in (i.get("tags") or ()) or name in UEBERNOMMEN]
    if eigene:
        return eigene[0]
    if gleich:
        raise Kollision(f"Handgebautes Insight „{name}\" ({gleich[0].get('short_id')}) "
                        f"trägt denselben Namen; umbenennen oder mit Tag {TAG_AS_CODE} "
                        f"freigeben.")
    return None


#: Die Teile einer Query, die dieses Skript setzt. PostHog ergänzt beim
#: Speichern eigene Felder (etwa `version`); die zählen nicht als Änderung.
_QUERY_KERN = ("kind", "source", "display", "chartSettings", "tableSettings")
_QUELLE_KERN = ("kind", "query", "filters")


def _kern(query) -> dict:
    query = query or {}
    kern = {k: query[k] for k in _QUERY_KERN if k in query}
    if isinstance(kern.get("source"), dict):
        kern["source"] = {k: kern["source"][k] for k in _QUELLE_KERN if k in kern["source"]}
    return kern


def _unveraendert(ist, d, dashboard_id) -> bool:
    return (ist.get("description") == d["beschreibung"]
            and _kern(ist.get("query")) == insight_query(d)
            and TAG_AS_CODE in (ist.get("tags") or ())
            and dashboard_id in (ist.get("dashboards") or ()))


def lauf(api, *, dry_run=False, ausgabe=print) -> dict:
    """Bringt die Insights in PostHog auf den Stand von `INSIGHTS`.

    Erst wird nur gelesen und geplant, dann geschrieben: eine Kollision bricht
    ab, bevor irgendetwas angelegt oder geändert ist."""
    bericht = {"angelegt": [], "geaendert": [], "unveraendert": [], "short_ids": {}}
    dashboards = {name: _dashboard_id(api, name)
                  for name in sorted({d["dashboard"] for d in INSIGHTS})}

    plan = []   # (Definition, vorhandenes Insight oder None)
    for d in INSIGHTS:
        ist = _vorhandenes(api, d["name"])
        if ist is not None and _unveraendert(ist, d, dashboards[d["dashboard"]]):
            ausgabe(f"unverändert: {d['name']} ({ist.get('short_id')})")
            bericht["unveraendert"].append(d["name"])
            bericht["short_ids"][d["name"]] = ist.get("short_id")
            continue
        plan.append((d, ist))
        if ist is None:
            ausgabe(f"anlegen: {d['name']}")
            bericht["angelegt"].append(d["name"])
        else:
            ausgabe(f"ändern: {d['name']} ({ist.get('short_id')})")
            bericht["geaendert"].append(d["name"])
            bericht["short_ids"][d["name"]] = ist.get("short_id")

    pruefe_abfragen(api, [d for d, _ in plan])

    for name, did in dashboards.items():
        if did is None:
            ausgabe(f"Dashboard anlegen: {name}")
            if not dry_run:
                dashboards[name] = api("POST", _p("/dashboards/"), {
                    "name": name, "description": DASHBOARD_BESCHREIBUNG.get(name, ""),
                    "tags": [TAG_AS_CODE]})["id"]
    if dry_run:
        return bericht

    for d, ist in plan:
        ziel = dashboards[d["dashboard"]]
        soll = {"name": d["name"], "description": d["beschreibung"], "query": insight_query(d)}
        if ist is None:
            neu = api("POST", _p("/insights/"), dict(
                soll, tags=[TAG_AS_CODE], dashboards=[ziel], saved=True))
            bericht["short_ids"][d["name"]] = neu.get("short_id")
            continue
        # Tags und Dashboards nur ergänzen: was jemand von Hand dazugetan hat, bleibt.
        tags = list(ist.get("tags") or ())
        tags += [TAG_AS_CODE] if TAG_AS_CODE not in tags else []
        auf = list(ist.get("dashboards") or ())
        auf += [ziel] if ziel not in auf else []
        api("PATCH", _p(f"/insights/{ist['id']}/"), dict(soll, tags=tags, dashboards=auf))
    return bericht


# --------------------------------------------------------------------------
# Außenkante: HTTP und CLI
# --------------------------------------------------------------------------
def posthog_api(key: str, *, host: str = POSTHOG_API, versuche: int = 3, schlaf=None):
    """`api(methode, pfad, json)` für einen Personal API Key.

    Wirft `ApiFehler` bei jedem Nicht-2xx; 429 (Query-Kontingent) wird nach
    `Retry-After` wiederholt. Der Key erscheint in keiner Meldung."""
    import time

    import requests
    schlaf = schlaf or time.sleep

    def api(methode, pfad, json=None):
        for versuch in range(1, versuche + 1):
            r = requests.request(methode, host.rstrip("/") + pfad, json=json, timeout=120,  # http-konvention: PostHog-API
                                 headers={"Authorization": f"Bearer {key}"})
            if r.status_code == 429 and versuch < versuche:
                schlaf(min(int(r.headers.get("Retry-After") or 30), 120))
                continue
            if r.status_code >= 300:
                raise ApiFehler(r.status_code, r.text[:600].replace(key, "phx_***"))
            return r.json() if r.content else {}
    return api


def main(argv=None) -> int:
    import argparse
    p = argparse.ArgumentParser(description="PostHog-Dashboard als Code (Insights anlegen/ändern).")
    p.add_argument("--dry-run", action="store_true",
                   help="nur lesen und Queries prüfen, nichts anlegen oder ändern")
    args = p.parse_args(argv)
    key = (os.environ.get("POSTHOG_PERSONAL_KEY") or "").strip()
    if not key:
        raise SystemExit("POSTHOG_PERSONAL_KEY fehlt (Personal API Key des PostHog-Projekts)")
    if not PROJEKT:
        raise SystemExit("POSTHOG_PROJECT_ID fehlt (numerische Projekt-ID in PostHog)")
    try:
        bericht = lauf(posthog_api(key), dry_run=args.dry_run)
    except (AbfrageFehler, Kollision) as exc:
        print(f"ABBRUCH: {exc}", flush=True)
        return 1
    print(f"{'[DRY-RUN] ' if args.dry_run else ''}angelegt {len(bericht['angelegt'])}, "
          f"geändert {len(bericht['geaendert'])}, unverändert {len(bericht['unveraendert'])}",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
