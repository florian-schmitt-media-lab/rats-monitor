"""Der Namensvertrag zwischen PostHog-Export und Dashboard (seit 2026-09-25).

Florian schaltet /statistik mittelfristig ab; was dort steht, rechnet dann
PostHog. Drei Regeln, die sonst an zwei Stellen stünden und auseinanderliefen,
liegen deshalb hier:

- `NUTZER`: welche Ereignisse zu einem Redakteur gehören (docs/analytics.md
  § PostHog, Regel 6). Systemereignisse (`ratsmonitor-system`: Bestand,
  Datenbestand, Abo-Bestand je Abo) und anonyme Quellen zählen nie mit.
- `ARBEIT_FEATURES`: der Funnel-Schritt „gearbeitet", ein Spiegel von
  `arbeit: true` in `frontend/lib/analytics/registry.ts` (Paritätstest in
  `test_analytics_hogql.py`).
- `RHYTHMUS_BAENDER`: die Wiederkehr-Bänder aus `kennzahlen.ts`.
"""
import analytics_rollup as ar

#: Pseudonyme von Testkonten, deren Ereignisse OHNE `testkonto`-Stempel in
#: PostHog liegen: das Abnahme-Konto am 23./24.09., bevor Export und
#: Browser-Skript es ausschlossen bzw. stempelten. Spiegel der Klausel im
#: Testfilter des Projekts; das Dashboard hat sie über `filterTestAccounts`,
#: die Morgen-Mail nur über `NUTZER`. Seither kommt kein neues hinzu (Export:
#: `TESTKONTEN` in `analytics_pseudonym`, Browser: `testkonto: true`).
ALT_TESTKONTEN = ("0000000000000000",)

NUTZER = ("distinct_id NOT LIKE 'anonym:%' AND distinct_id != 'ratsmonitor-system' "
          "AND isNull(properties.testkonto) "
          f"AND distinct_id NOT IN ({', '.join(repr(p) for p in ALT_TESTKONTEN)})")
#: Nur Ereignisse aus dem nächtlichen Export (Journal, Protokoll, Bestand), nicht
#: aus dem Browser-Skript. Die Kennzahlen von /statistik rechnen auf dem Journal;
#: das Browser-Skript bringt Personen mit, die dort nie auftauchen (2026-09-25:
#: 3 von 31), und hob „besucht" und WAU sonst an. NICHT in `NUTZER`, weil die
#: Morgen-Mail Frust-Klicks und JS-Fehler aus dem Browser-Skript zählt.
AUS_EXPORT = "properties.$lib = 'ratsmonitor-journal'"
#: Tipp-Zwischenstände der Suche. Bis 2026-09-29 protokollierte das Suchfeld
#: jeden entprellten Zwischenstand („k", „ku", „kun", auch Korrekturen wie
#: „MAa" vor „Marien"); „Suchen" lag dadurch ~3× zu hoch (gemessen 2026-09-29:
#: 187 Einträge, 119 mit einer Folgesuche desselben Nutzers binnen 4 s). Als
#: Zwischenstand gilt ein `suchbegriff`, auf den derselbe Nutzer binnen
#: `ZWISCHENSTAND_SEK` einen weiteren folgt; es zählt der letzte eines Anlaufs.
#: Das Protokoll speichert Sekunden, gleiche Sekunden ordnet die UUID. Die
#: Ereignisse bleiben in PostHog; nur Zählungen und Bündelungen lassen sie weg.
ZWISCHENSTAND_SEK = 4
ZWISCHENSTAENDE = (
    "(SELECT uuid FROM (SELECT uuid, timestamp, leadInFrame(timestamp) OVER "
    "(PARTITION BY distinct_id ORDER BY timestamp, uuid "
    "ROWS BETWEEN CURRENT ROW AND 1 FOLLOWING) AS naechste "
    "FROM events WHERE event = 'suchbegriff') "
    # Die letzte Zeile bekommt den Leerwert (1970) als `naechste`: kein Zwischenstand.
    f"WHERE naechste >= timestamp AND dateDiff('second', timestamp, naechste) "
    f"<= {ZWISCHENSTAND_SEK})")
#: Bedingung für jedes Ereignis: kein Tipp-Zwischenstand (nur Suchbegriffe
#: können einer sein, alle anderen Ereignisse bestehen sie immer).
KEIN_ZWISCHENSTAND = f"uuid NOT IN {ZWISCHENSTAENDE}"
#: Eine gezählte Suche. Jede Kennzahl „Suchen" und jede Bündelung der
#: Suchbegriffe (Dashboard, Morgen-Mail) liest sie hierüber.
SUCHE = f"event = 'suchbegriff' AND {KEIN_ZWISCHENSTAND}"
#: Kalendertag in Berlin; Journal-Ereignisse tragen die Empfangszeit.
TAG ="toDate(toTimeZone(timestamp, 'Europe/Berlin'))"
#: distinct_id der personenfreien Systemereignisse.
SYSTEM = "ratsmonitor-system"

ARBEIT_FEATURES = frozenset({
    "search_performed", "filter_used", "pdf_opened", "person_opened",
    "gremium_opened", "summary_regenerated", "pdf_markiert_gespeichert",
    "archiv_geladen", "gremium_sitzung_geoeffnet", "kalender_eintrag",
    "person_beobachtet", "such_vorschlag", "gremien_abo_angelegt",
    "mandatstraeger_filter", "mandatstraeger_ansicht_gespeichert",
    "mandatstraeger_export", "ratsansicht_geoeffnet",
    "person_kontakt", "themen_filter", "pdf_suche",
    "storyalarm_fund_geoeffnet", "storyalarm_filter", "storyalarm_rueckmeldung",
    "storyalarm_gemerkt", "storyalarm_kopiert",
})

#: (untere Grenze aktiver Tage in 28 Tagen, Beschriftung), absteigend.
RHYTHMUS_BAENDER = (
    (16, "praktisch täglich"),
    (8, "mehrmals pro Woche"),
    (4, "etwa wöchentlich"),
    (2, "gelegentlich"),
    (1, "einmalig"),
)

ARCHIV_FAECHER = ar.ARCHIV_FAECHER

# Ereignisnamen, die Export und Dashboard teilen.
EV_VORSCHAU = "vorschau"
EV_VORSCHAU_FEHLER = "vorschau_fehler"
EV_RUECKBLICK = "rueckblick"
EV_ABO_GEAENDERT = "abo_geaendert"
EV_DATENBESTAND = "datenbestand"
EV_ABO_IM_BESTAND = "abo_im_bestand"
EV_ABO_BESTAND = "abo_bestand"


#: Die Spalten der deduplizierten Ereignis-Quelle; mehr braucht keine Abfrage.
_SPALTEN = "uuid, event, timestamp, distinct_id, properties"


def _hat_eigenen_filter(sql: str, start: int) -> bool:
    """Trägt die Abfrage, deren `FROM events` bei `start` steht, selbst ein
    `{filters}`? Gesucht wird auf derselben Klammerebene bis zum Ende dieser
    Abfrage (die schließende Klammer der umgebenden Unterabfrage)."""
    tiefe = sql[:start].count("(") - sql[:start].count(")")
    ebene = tiefe
    for j in range(start, len(sql)):
        zeichen = sql[j]
        if zeichen == "(":
            ebene += 1
        elif zeichen == ")":
            ebene -= 1
            if ebene < tiefe:
                return False
        elif zeichen == "{" and ebene == tiefe and sql.startswith("{filters}", j):
            return True
    return False


def dedupliziert(sql: str) -> str:
    """Jedes `FROM events` liest nach UUID dedupliziert.

    PostHog führt wiederholt gesendete Ereignisse (Wiederanlauf, Backfill,
    `--von --bis`) nicht verlässlich zusammen: am 2026-09-25 standen 2.808
    Zeilen für 2.416 UUIDs, und die Arbeitszeit lag 2,2 h über /statistik; nach
    UUID dedupliziert stimmte sie auf die Minute. `{filters}` darf nur in einer
    Abfrage stehen, die direkt aus `events` liest; es wandert deshalb in die
    Unterabfrage, und zwar nur bei der Quelle, in deren EIGENER Bedingung es
    stand. Eine Unterabfrage auf den jüngsten Snapshot (Portale-Nenner,
    Abo-Bestand) erbt den Zeitraum nicht. Idempotent."""
    if "LIMIT 1 BY uuid" in sql:
        return sql
    stellen = []
    i = sql.find("FROM events")
    while i >= 0:
        stellen.append((i, _hat_eigenen_filter(sql, i)))
        i = sql.find("FROM events", i + 1)
    teile, zuletzt = [], 0
    for i, gefiltert in stellen:
        teile.append(sql[zuletzt:i])
        teile.append(f"FROM (SELECT {_SPALTEN} FROM events"
                     f"{' WHERE {filters}' if gefiltert else ''} LIMIT 1 BY uuid)")
        zuletzt = i + len("FROM events")
    teile.append(sql[zuletzt:])
    # Die äußeren Vorkommen fallen weg; übrig bleiben nur die neuen in den
    # Unterabfragen (Muster `events WHERE {filters} LIMIT`).
    neu = "".join(teile)
    neu = neu.replace(" AND {filters}", "").replace("{filters} AND ", "")
    rest = neu.replace("events WHERE {filters} LIMIT", "")
    if "{filters}" in rest:
        raise ValueError("`{filters}` nur als `AND {filters}` verwenden")
    return neu
