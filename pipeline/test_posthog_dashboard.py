"""Tests für das Dashboard-as-code-Skript (posthog_dashboard.py).

Rein, ohne Netz: die Definitionen werden als Daten geprüft, der Abgleich gegen
eine Fake-API, die sich wie die PostHog-REST-API verhält.
"""
import re

import pytest

import analytics_hogql as hq
import posthog_dashboard as pd


def _nutzer_markiert(sql: str) -> str:
    """NUTZER durch ein Zeichen ohne Klammern ersetzen, damit die
    Scope-Zerlegung die Nutzerregel als Ganzes sieht."""
    return sql.replace(hq.NUTZER, " §NUTZER§ ")


def _scopes(sql: str) -> list:
    """Zerlegt eine HogQL-Query in ihre SELECT-Ebenen.

    Jede Ebene enthält nur ihren eigenen Text; Unterabfragen `(SELECT …)`
    werden herausgeschnitten und bilden eigene Ebenen. Funktionsklammern
    bleiben in der Ebene, zu der sie gehören."""
    sql = _nutzer_markiert(sql)
    ebenen = [[]]          # Text je offener Ebene
    stapel = [0]           # Klammertiefe je offener Ebene
    fertig = []
    i = 0
    while i < len(sql):
        c = sql[i]
        if c == "(" and re.match(r"\(\s*SELECT\b", sql[i:], re.I):
            ebenen.append([])
            stapel.append(0)
            i += 1
            continue
        if c == "(":
            stapel[-1] += 1
        elif c == ")":
            if stapel[-1] == 0 and len(stapel) > 1:
                fertig.append("".join(ebenen.pop()))
                stapel.pop()
                i += 1
                continue
            stapel[-1] -= 1
        ebenen[-1].append(c)
        i += 1
    fertig.append("".join(ebenen[0]))
    return fertig


def _aeussere_spalten(sql: str) -> str:
    """Die Spaltenliste der äußersten SELECT-Ebene (bis zu ihrem FROM)."""
    aussen = _scopes(sql)[-1]
    m = re.search(r"\bSELECT\b(.*?)\bFROM\b", aussen, re.I | re.S)
    return m.group(1) if m else aussen


SYSTEM_MARKER = re.compile(
    r"distinct_id\s*=\s*'(ratsmonitor-system|anonym:[^']*)'"
    r"|event\s*=\s*'(abo_bestand|abo_im_bestand|versand|datenbestand)'")


# ---------------------------------------------------------------------------
# Definitionen
# ---------------------------------------------------------------------------
def test_insight_namen_sind_eindeutig_und_ohne_gedankenstrich():
    namen = [d["name"] for d in pd.INSIGHTS]
    assert len(namen) == len(set(namen))
    for d in pd.INSIGHTS:
        for feld in ("name", "beschreibung", "hogql"):
            assert "—" not in d[feld], (d["name"], feld)


def test_nutzer_kennzahlen_zaehlen_nur_exportierte_ereignisse():
    """Wie /statistik: das Journal ist die Quelle. Das Browser-Skript bringt
    Personen mit, die nie ein Journal-Ereignis hatten (Autocapture, Web Vitals;
    gemessen 2026-09-25: 3 von 31), und hob „besucht" und WAU sonst an."""
    for d in pd.INSIGHTS:
        if d["quelle"] == "nutzer":
            assert hq.AUS_EXPORT in d["hogql"], d["name"]


def test_nutzer_kennzahlen_wenden_den_testkonto_filter_des_projekts_an():
    """Die Test-Konten der Browser-Abnahme schließt das Projekt über seine
    Testkonto-Filter aus (Kohorte, `testkonto`, Alt-Pseudonym vom 23.09.). Eine
    SQL-Kachel wendet sie nur über `{filters}` mit `filterTestAccounts` an;
    ohne zählte „besucht" eine Person mehr als /statistik (2026-09-25)."""
    for d in pd.INSIGHTS:
        if d["quelle"] != "nutzer":
            continue
        assert "{filters}" in d["hogql"], d["name"]
        assert pd.insight_query(d)["source"]["filters"]["filterTestAccounts"] is True, d["name"]


def test_jede_nutzer_kennzahl_filtert_mit_nutzer():
    nutzer = [d for d in pd.INSIGHTS if d["quelle"] == "nutzer"]
    assert nutzer, "keine Nutzer-Kennzahlen definiert"
    for d in nutzer:
        assert hq.NUTZER in d["hogql"], d["name"]


def test_system_versand_und_bestand_filtern_nie_mit_nutzer():
    """Mit NUTZER käme bei Systemereignissen still 0 heraus (Regel 6/8)."""
    system = [d for d in pd.INSIGHTS if d["quelle"] == "system"]
    assert system
    for d in system:
        assert hq.NUTZER not in d["hogql"], d["name"]
    # Auch in gemischten Queries: keine SELECT-Ebene, die Systemereignisse
    # liest, darf zugleich die Nutzerregel tragen.
    for d in pd.INSIGHTS:
        for ebene in _scopes(d["hogql"]):
            if SYSTEM_MARKER.search(ebene):
                assert "§NUTZER§" not in ebene, (d["name"], ebene)


def test_versand_und_bestand_sind_als_system_markiert():
    for d in pd.INSIGHTS:
        if re.search(r"event\s*=\s*'(versand|abo_bestand|abo_im_bestand)'", d["hogql"]) \
                and hq.NUTZER not in d["hogql"]:
            assert d["quelle"] == "system", d["name"]


def test_funnel_gearbeitet_nutzt_alle_arbeit_features():
    funnel = [d for d in pd.INSIGHTS if "gearbeitet" in d["hogql"]]
    assert len(funnel) == 1
    sql = funnel[0]["hogql"]
    for feature in hq.ARBEIT_FEATURES:
        assert f"'{feature}'" in sql, feature
    assert "600000" in sql   # zehn Minuten, kennzahlen.ARBEIT_MIN_MS


def test_rhythmus_und_archiv_kennen_alle_baender_und_faecher():
    alles = " ".join(d["hogql"] for d in pd.INSIGHTS)
    for _, label in hq.RHYTHMUS_BAENDER:
        assert f"'{label}'" in alles, label
    for fach in hq.ARCHIV_FAECHER:
        assert f"'{fach}'" in alles, fach


def test_anonyme_verteilungen_zeigen_kein_pseudonym():
    anonym = [d for d in pd.INSIGHTS if d.get("anonym")]
    assert len(anonym) >= 2   # Zeitverteilung, Wiederkehr-Rhythmus
    for d in anonym:
        spalten = _aeussere_spalten(d["hogql"]).lower()
        for verboten in ("distinct_id", "abonnent", "pseudonym", "person_id"):
            assert verboten not in spalten, (d["name"], verboten)


def test_insights_sind_hogql_visualisierungen_mit_zeitraum():
    for d in pd.INSIGHTS:
        q = pd.insight_query(d)
        assert q["kind"] == "DataVisualizationNode"
        assert q["source"]["kind"] == "HogQLQuery"
        assert q["source"]["query"] == pd.dedupliziert(d["hogql"])
        if "{filters}" in d["hogql"]:
            assert q["source"]["filters"]["dateRange"]["date_from"]


def test_jedes_insight_liegt_auf_einem_bekannten_dashboard():
    for d in pd.INSIGHTS:
        assert d["dashboard"] in (pd.DASHBOARD_NUTZUNG, pd.DASHBOARD_PROTOKOLL), d["name"]
    assert {d["name"] for d in pd.INSIGHTS} >= pd.UEBERNOMMEN


# ---------------------------------------------------------------------------
# Abgleich gegen eine Fake-API
# ---------------------------------------------------------------------------
P = f"/api/projects/{pd.PROJEKT}"


class FakePosthog:
    """Hält Dashboards und Insights im Speicher und beantwortet die Pfade, die
    auch die echte REST-API beantwortet. `schreibe` protokolliert jede
    schreibende Anfrage außer der Query-Prüfung."""

    def __init__(self, dashboards=None, insights=None, kaputt=()):
        self.dashboards = {d["id"]: dict(d) for d in (dashboards or
                                                      [{"id": 1001, "name": pd.DASHBOARD_NUTZUNG}])}
        self.insights = {i["id"]: dict(i) for i in (insights or [])}
        self.kaputt = set(kaputt)          # Teiltexte, an denen die Query-API scheitert
        self.schreibe = []
        self.abfragen = []
        self._naechste = 9000

    def _id(self):
        self._naechste += 1
        return self._naechste

    def __call__(self, methode, pfad, json=None):
        pfad_ohne, _, query = pfad.partition("?")
        params = dict(pd.urllib.parse.parse_qsl(query))
        if methode == "POST" and pfad_ohne == f"{P}/query/":
            sql = json["query"]["query"]
            self.abfragen.append(sql)
            if any(k in sql for k in self.kaputt):
                raise pd.ApiFehler(400, '{"detail": "hogql_syntax_error"}')
            return {"results": []}
        if methode != "GET":
            self.schreibe.append((methode, pfad_ohne, json))
        if methode == "GET" and pfad_ohne == f"{P}/dashboards/":
            return {"results": [d for d in self.dashboards.values() if not d.get("deleted")],
                    "next": None}
        if methode == "POST" and pfad_ohne == f"{P}/dashboards/":
            d = dict(json, id=self._id())
            self.dashboards[d["id"]] = d
            return d
        if methode == "GET" and pfad_ohne == f"{P}/insights/":
            s = params.get("search", "").lower()
            return {"results": [i for i in self.insights.values()
                                if s in i["name"].lower() and not i.get("deleted")],
                    "next": None}
        if methode == "POST" and pfad_ohne == f"{P}/insights/":
            i = dict(json, id=self._id(), short_id=f"s{self._naechste}")
            self.insights[i["id"]] = i
            return i
        m = re.fullmatch(rf"{P}/insights/(\d+)/", pfad_ohne)
        if methode == "PATCH" and m:
            i = self.insights[int(m.group(1))]
            i.update(json)
            return i
        raise AssertionError(f"unerwartet: {methode} {pfad}")


def _stumm(*_a, **_k):
    pass


def test_leeres_projekt_legt_protokoll_dashboard_und_alle_insights_an():
    api = FakePosthog()
    bericht = pd.lauf(api, ausgabe=_stumm)

    protokoll = [d for d in api.dashboards.values() if d["name"] == pd.DASHBOARD_PROTOKOLL]
    assert len(protokoll) == 1
    assert sorted(bericht["angelegt"]) == sorted(d["name"] for d in pd.INSIGHTS)
    assert bericht["geaendert"] == [] and bericht["unveraendert"] == []
    for d in pd.INSIGHTS:
        [i] = [i for i in api.insights.values() if i["name"] == d["name"]]
        ziel = 1001 if d["dashboard"] == pd.DASHBOARD_NUTZUNG else protokoll[0]["id"]
        assert i["dashboards"] == [ziel]
        assert pd.TAG_AS_CODE in i["tags"]
        assert i["description"] == d["beschreibung"]
        assert i["query"]["source"]["query"] == pd.dedupliziert(d["hogql"])


FREMD = {"id": 6094697, "short_id": "c7YqKd5E", "name": "Wöchentlich aktive Redakteure (WAU)",
         "description": "handgebaut", "tags": [], "dashboards": [1001],
         "query": {"kind": "InsightVizNode", "source": {"kind": "TrendsQuery"}}}


def test_zweiter_lauf_aendert_nichts_und_laesst_fremde_kacheln_stehen():
    api = FakePosthog(insights=[FREMD])
    pd.lauf(api, ausgabe=_stumm)
    # PostHog ergänzt beim Speichern eigene Felder in der Query.
    for i in api.insights.values():
        if i["id"] != FREMD["id"]:
            i["query"] = dict(i["query"], version=2)
    api.schreibe.clear()

    bericht = pd.lauf(api, ausgabe=_stumm)

    assert api.schreibe == []
    assert bericht["angelegt"] == [] and bericht["geaendert"] == []
    assert sorted(bericht["unveraendert"]) == sorted(d["name"] for d in pd.INSIGHTS)
    assert api.insights[FREMD["id"]] == FREMD


def test_uebernommene_handbauten_werden_gepatcht_statt_doppelt_angelegt():
    alt = {"id": 6139241, "short_id": "AekQ9NIG", "name": "Abo-Bestand je Art (Abos und Abonnenten)",
           "description": "alt", "tags": ["handarbeit"], "dashboards": [1001, 5],
           "query": {"kind": "InsightVizNode", "source": {"kind": "TrendsQuery"}}}
    api = FakePosthog(insights=[alt])

    bericht = pd.lauf(api, ausgabe=_stumm)

    assert alt["name"] in bericht["geaendert"]
    assert alt["name"] not in bericht["angelegt"]
    assert [i for i in api.insights.values() if i["name"] == alt["name"]] == [api.insights[alt["id"]]]
    neu = api.insights[alt["id"]]
    assert neu["query"]["kind"] == "DataVisualizationNode"
    assert set(neu["tags"]) == {"handarbeit", pd.TAG_AS_CODE}
    assert neu["dashboards"] == [1001, 5]
    assert bericht["short_ids"][alt["name"]] == "AekQ9NIG"


def test_geaenderte_definition_wird_gepatcht(monkeypatch):
    api = FakePosthog()
    pd.lauf(api, ausgabe=_stumm)
    api.schreibe.clear()
    ziel = pd.INSIGHTS[0]
    monkeypatch.setitem(ziel, "beschreibung", ziel["beschreibung"] + " Neu.")

    bericht = pd.lauf(api, ausgabe=_stumm)

    assert bericht["geaendert"] == [ziel["name"]]
    [(methode, pfad, body)] = api.schreibe
    assert methode == "PATCH" and body["description"].endswith(" Neu.")


def test_fremdes_insight_mit_eigenem_namen_bricht_ohne_schreiben_ab():
    name = pd.INSIGHTS[0]["name"]
    fremd = dict(FREMD, id=77, name=name)
    api = FakePosthog(insights=[fremd])

    with pytest.raises(pd.Kollision, match=re.escape(name)):
        pd.lauf(api, ausgabe=_stumm)

    assert api.schreibe == []
    assert api.insights[77] == fremd


def test_query_fehler_bricht_mit_namen_ab_bevor_etwas_geschrieben_ist():
    kaputt = [d for d in pd.INSIGHTS if d["dashboard"] == pd.DASHBOARD_PROTOKOLL][0]
    api = FakePosthog(kaputt=[pd.dedupliziert(kaputt["hogql"])])

    with pytest.raises(pd.AbfrageFehler, match=re.escape(kaputt["name"])):
        pd.lauf(api, ausgabe=_stumm)

    assert api.schreibe == []   # auch kein Protokoll-Dashboard


def test_jede_neue_oder_geaenderte_query_wird_vorher_gerechnet():
    api = FakePosthog()
    pd.lauf(api, ausgabe=_stumm)
    assert sorted(api.abfragen) == sorted(pd.dedupliziert(d["hogql"]) for d in pd.INSIGHTS)
    api.abfragen.clear()
    pd.lauf(api, ausgabe=_stumm)
    assert api.abfragen == []   # unverändert: nichts zu prüfen, Query-Kontingent geschont


def test_dry_run_schreibt_nichts_und_meldet_den_plan():
    uebernommen = sorted(pd.UEBERNOMMEN)[0]
    alt = dict(FREMD, id=5, name=uebernommen, short_id="alt5")
    api = FakePosthog(insights=[alt])
    zeilen = []

    bericht = pd.lauf(api, dry_run=True, ausgabe=zeilen.append)

    assert api.schreibe == []
    assert bericht["geaendert"] == [uebernommen]
    assert len(bericht["angelegt"]) == len(pd.INSIGHTS) - 1
    assert f"ändern: {uebernommen} (alt5)" in zeilen
    assert f"Dashboard anlegen: {pd.DASHBOARD_PROTOKOLL}" in zeilen


def test_vorhandenes_protokoll_dashboard_wird_per_name_gefunden():
    api = FakePosthog(dashboards=[{"id": 1001, "name": pd.DASHBOARD_NUTZUNG},
                                  {"id": 4242, "name": pd.DASHBOARD_PROTOKOLL}])
    pd.lauf(api, ausgabe=_stumm)
    assert not [s for s in api.schreibe if s[1].endswith("/dashboards/")]
    for d in pd.INSIGHTS:
        if d["dashboard"] == pd.DASHBOARD_PROTOKOLL:
            [i] = [i for i in api.insights.values() if i["name"] == d["name"]]
            assert i["dashboards"] == [4242]


def test_jede_abfrage_liest_nach_uuid_dedupliziert():
    """PostHog führt wiederholt gesendete Ereignisse nicht verlässlich zusammen
    (2026-09-25: 2.808 Zeilen, 2.416 UUIDs). Ohne Dedup lag die Arbeitszeit
    2,2 h über /statistik; nach UUID dedupliziert stimmte sie auf die Minute."""
    for d in pd.INSIGHTS:
        sql = pd.insight_query(d)["source"]["query"]
        roh = sql.count("FROM events")
        assert roh and sql.count("LIMIT 1 BY uuid") == roh, d["name"]
        # `{filters}` steht nur noch in den Unterabfragen auf `events`.
        for teil in sql.split("{filters}")[:-1]:
            assert teil.rstrip().endswith("FROM events WHERE"), d["name"]


def test_dedup_rechnet_dieselben_zahlen_auf_doppelten_zeilen():
    """Der Umbau ist rein textlich; die Definition bleibt lesbar und prüfbar."""
    d = pd._i("x", pd.NU, "x", f"SELECT count() FROM events WHERE {pd.N} AND {pd.F}")
    sql = pd.insight_query(d)["source"]["query"]
    assert sql.startswith("SELECT count() FROM (SELECT uuid, event, timestamp, distinct_id, "
                          "properties FROM events WHERE {filters} LIMIT 1 BY uuid)")


def test_snapshot_unterabfragen_erben_den_zeitraum_nicht():
    """Portale-Nenner und jüngster Abo-Bestand lesen den JÜNGSTEN Stand, auch
    wenn oben ein vergangener Zeitraum gewählt ist."""
    roh = "FROM (SELECT uuid, event, timestamp, distinct_id, properties FROM events LIMIT 1 BY uuid)"
    for name, marke in (("Portale angesehen (von allen erfassten)", "'datenbestand'"),
                        ("Vom Besuch zur Arbeit zum Abo", "'abo_im_bestand'")):
        [d] = [d for d in pd.INSIGHTS if d["name"] == name]
        sql = pd.insight_query(d)["source"]["query"]
        # Jede Quelle, die den Snapshot liest, ist ungefiltert.
        stellen = [i for i in range(len(sql)) if sql.startswith(marke, i)]
        assert stellen, name
        for i in stellen:
            davor = sql[:i]
            assert davor.rfind(roh) > davor.rfind("WHERE {filters} LIMIT 1 BY uuid"), name


def test_suchen_zaehlen_keine_tipp_zwischenstaende():
    """Bis 2026-09-29 protokollierte das Suchfeld jeden Tipp-Zwischenstand
    („k", „ku", „kun" binnen Sekunden); „Suchen" lag ~3× zu hoch (187 Einträge,
    davon 119 mit Folgesuche desselben Nutzers binnen 4 s). Jede Kachel, die
    Suchbegriffe zählt oder bündelt, liest sie über `hq.SUCHE`."""
    nutzen = [d["name"] for d in pd.INSIGHTS if hq.SUCHE in d["hogql"]]
    assert {"Recherche-Ertrag", "Suchbegriffe gebündelt",
            "Suchbegriffe ohne Treffer (gebündelt)", "Protokoll je Pseudonym"} <= set(nutzen)
    for d in pd.INSIGHTS:
        assert "event = 'suchbegriff'" not in d["hogql"].replace(hq.SUCHE, ""), d["name"]


# ---------------------------------------------------------------------------
# Gremien-Abos und Mandatsträger-Seite (gebaut 2026-10-07)
# ---------------------------------------------------------------------------
def _insight(name):
    (d,) = [d for d in pd.INSIGHTS if d["name"] == name]
    return d


def test_gremien_abos_zaehlen_als_abo_ereignisse():
    assert "gremien_abo_angelegt" in pd.ABO_ANLAGEN
    assert {"gremien_abo_beendet", "gremien_abo_geaendert"} <= set(pd.ABO_EREIGNISSE)
    sql = _insight("Abo-Ereignisse")["hogql"]
    for label in ("'Gremien-Abo angelegt'", "'Gremien-Abo beendet'", "'Gremien-Abo geändert'"):
        assert label in sql, label
    for spalte in ("properties.typ AS Typ", "properties.kommune AS Kommune",
                   "properties.takt AS Takt"):
        assert spalte in sql, spalte


def test_abo_bestand_zeigt_gremien_abos():
    sql = _insight("Abo-Bestand je Art (Abos und Abonnenten)")["hogql"]
    assert "properties.gremien_abos" in sql and "`Gremien-Abos`" in sql
    assert "properties.nutzer_mit_gremien_abo" in sql and "`Nutzer mit Gremien-Abo`" in sql


def test_abonnierte_gremien_und_sitzungen_aus_dem_bestand():
    d = _insight("Abonnierte Gremien und Sitzungen (aktueller Bestand)")
    assert d["quelle"] == "system" and d["dashboard"] == pd.DASHBOARD_NUTZUNG
    sql = d["hogql"]
    assert "properties.abo_art = 'gremium'" in sql
    for feld in ("properties.titel", "properties.typ", "properties.kommune",
                 "count(DISTINCT properties.abonnent) AS Abonnenten"):
        assert feld in sql, feld
    assert pd.JUENGSTER_BESTAND in sql


def test_abos_je_redakteur_nennt_gremien():
    sql = _insight("Abos je Redakteur (Pseudonym)")["hogql"]
    assert "properties.abo_art = 'gremium'" in sql and "AS Gremien" in sql


VERSAND_LAEUFE = "distinct_id IN ('anonym:abo-lauf', 'anonym:gremien-abo-lauf')"


@pytest.mark.parametrize("name", ["Abo-Mails je Art (versandt)",
                                  "Klicks je versandter Abo-Mail"])
def test_versand_summiert_themen_und_gremien_lauf(name):
    """Der Gremien-Lauf schreibt bis zu zwölf Versand-Ereignisse am Tag: die
    Zahl der Mails ist die Summe der Läufe, nie das Maximum eines Laufs."""
    sql = _insight(name)["hogql"]
    assert VERSAND_LAEUFE in sql
    assert "'anonym:abo-lauf' AND" not in sql
    assert "properties.mails_gremium" in sql
    for verboten in ("max(toFloat(properties.mails", "any(properties.mails",
                     "max(toInt(properties.mails"):
        assert verboten not in sql, verboten


def test_klicks_trennen_gremien_mails():
    sql = _insight("Klicks aus Abo-Mails je Art")["hogql"]
    assert "countIf(properties.abo_art = 'gremium') AS Gremien" in sql
    assert "NOT IN ('thema', 'person', 'gremium')" in sql
    quote = _insight("Klicks je versandter Abo-Mail")["hogql"]
    assert "`Klicks Gremien`" in quote and "`Mails Gremien`" in quote


MANDATSTRAEGER_EREIGNISSE = (
    "mandatstraeger_filter", "mandatstraeger_seite_geaendert",
    "mandatstraeger_ansicht_gespeichert", "mandatstraeger_ansicht_entfernt",
    "mandatstraeger_export", "mandatstraeger_veraenderungen",
    "ratsansicht_geoeffnet", "ratsansicht_stand")


def test_mandatstraeger_seite_zaehlt_aktionen_und_redakteure():
    d = _insight("Mandatsträger-Seite: Aktionen")
    assert d["quelle"] == "nutzer" and d["dashboard"] == pd.DASHBOARD_NUTZUNG
    sql = d["hogql"]
    for ev in MANDATSTRAEGER_EREIGNISSE:
        assert f"'{ev}'" in sql, ev
    for prop in ("filter", "aktion", "weg", "kachel", "art", "kommune", "stand"):
        assert f"properties.{prop}" in sql, prop
    assert "AS Merkmal" in sql and "count(DISTINCT distinct_id) AS Redakteure" in sql
    assert "GROUP BY Ereignis, Merkmal" in sql


def test_seiten_anpassen_heute_und_mandatstraeger():
    d = _insight("Seiten anpassen (Heute, Mandatsträger)")
    assert d["quelle"] == "nutzer"
    sql = d["hogql"]
    for ev in ("heute_spalte_geaendert", "mandatstraeger_seite_geaendert"):
        assert f"'{ev}'" in sql, ev
    for prop in ("aktion", "kasten", "kachel", "weg"):
        assert f"properties.{prop}" in sql, prop


def test_abos_seite_und_themen_karten():
    d = _insight("Abos-Seite und Themen-Karten")
    assert d["quelle"] == "nutzer"
    sql = d["hogql"]
    for ev in ("abos_art_gewechselt", "themen_aktion", "person_ausloeser_geaendert",
               "gremien_abo_angelegt", "gremien_abo_beendet"):
        assert f"'{ev}'" in sql, ev
    for prop in ("art", "aktion", "ausloeser", "typ", "weg"):
        assert f"properties.{prop}" in sql, prop
    assert "GROUP BY Ereignis, Merkmal" in sql


STORYALARM_EREIGNISSE = (
    "storyalarm_fund_geoeffnet", "storyalarm_filter", "storyalarm_rueckmeldung",
    "storyalarm_gemerkt", "storyalarm_kopiert", "storyalarm_abo", "storyalarm_wunsch")


def test_storyalarm_zaehlt_aktionen_und_redakteure():
    d = _insight("Storyalarm: Aktionen")
    assert d["quelle"] == "nutzer" and d["dashboard"] == pd.DASHBOARD_NUTZUNG
    sql = d["hogql"]
    for ev in STORYALARM_EREIGNISSE:
        assert f"'{ev}'" in sql, ev
    for prop in ("weg", "kategorie", "herkunft", "filter", "urteil", "was", "aktion", "takt"):
        assert f"properties.{prop}" in sql, prop
    assert "AS Merkmal" in sql and "count(DISTINCT distinct_id) AS Redakteure" in sql
    assert "GROUP BY Ereignis, Merkmal" in sql
