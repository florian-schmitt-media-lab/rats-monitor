"""Tests für `analytics_nutzungsmail` — die werktägliche Nutzungs-Mail aus PostHog.

Drei Nahtstellen (mit Florian abgestimmt, 2026-09-24):
1. `berichtszeitraum`: welche Kalendertage eine Mail abdeckt (rein),
2. `bericht_rendern`: aus festen Abfrage-Ergebnissen werden Betreff, HTML, Text,
3. `lauf`: mit Abfrage- und Versand-Attrappe (Export-Rückstand, Deadman).
Die HogQL-Abfragen selbst werden live gegen PostHog geprüft, nicht hier.
"""
import datetime

import analytics_nutzungsmail as anm


# ---------------------------------------------------------------------------
# 1. Berichtszeitraum
# ---------------------------------------------------------------------------
def test_dienstag_bis_freitag_berichten_den_vortag():
    # 2026-09-22 ist ein Dienstag
    assert anm.berichtszeitraum(datetime.date(2026, 9, 22)) == (
        datetime.date(2026, 9, 21), datetime.date(2026, 9, 21))
    assert anm.berichtszeitraum(datetime.date(2026, 9, 25)) == (
        datetime.date(2026, 9, 24), datetime.date(2026, 9, 24))


def test_montag_berichtet_freitag_bis_sonntag():
    # 2026-09-28 ist ein Montag: Freitag käme sonst in keiner Mail vor
    assert anm.berichtszeitraum(datetime.date(2026, 9, 28)) == (
        datetime.date(2026, 9, 25), datetime.date(2026, 9, 27))


def test_marker_holt_nach_wenn_eine_mail_ausfiel():
    # Freitagsmail (über Donnerstag) ist ausgefallen, letzte Mail deckte Mittwoch
    assert anm.berichtszeitraum(datetime.date(2026, 9, 28),
                                letzter=datetime.date(2026, 9, 23)) == (
        datetime.date(2026, 9, 24), datetime.date(2026, 9, 27))


def test_marker_nachholen_ist_auf_eine_woche_gedeckelt():
    von, bis = anm.berichtszeitraum(datetime.date(2026, 9, 30),
                                    letzter=datetime.date(2026, 8, 1))
    assert (von, bis) == (datetime.date(2026, 9, 23), datetime.date(2026, 9, 29))


def test_schon_verschickt_heisst_kein_zeitraum():
    # Hand-Lauf oder Scheduler-Wiederholung am selben Morgen: keine zweite Mail
    assert anm.berichtszeitraum(datetime.date(2026, 9, 22),
                                letzter=datetime.date(2026, 9, 21)) is None


# ---------------------------------------------------------------------------
# 2. Rendern
# ---------------------------------------------------------------------------
def daten(**ueber):
    """Abfrage-Ergebnisse eines Dienstags, wie `abfragen` sie liefert."""
    d = {
        "von": datetime.date(2026, 9, 21), "bis": datetime.date(2026, 9, 21),
        "export_bis": datetime.date(2026, 9, 21),
        "zeitraum": {
            "aktive": 7, "neu": 2, "seitenaufrufe": 23, "stunden": 3.5,
            "aktionen": {"suchbegriff": 10, "pdf_opened": 4, "person_opened": 1,
                         "abo_angelegt": 1},
            "bereiche": [("explorer", 12), ("sitzung", 6)],
            "kommunen": [("oparla", 5, 40), ("badrothenfelde", 1, 3)],
            "suchbegriffe": [("Windpark", 5, 0), ("Kita Schölerberg", 2, 0),
                             ("Stadthalle", 1, 1)],
            "probleme": {"$exception": 0, "$rageclick": 1, "$dead_click": 2},
        },
        "tage": [(datetime.date(2026, 8, 23) + datetime.timedelta(days=i), i % 8)
                 for i in range(30)],
        "wochen": [(datetime.date(2026, 8, 24), 6), (datetime.date(2026, 8, 31), 10),
                   (datetime.date(2026, 9, 7), 8), (datetime.date(2026, 9, 14), 8),
                   (datetime.date(2026, 9, 21), 15)],
        "summe30": {"aktive": 20, "stunden": 30.0, "seitenaufrufe": 600, "suchen": 150,
                    "pdfs": 100},
        "summe30_vorher": {"aktive": 10, "stunden": 40.0, "seitenaufrufe": 600,
                           "suchen": 0, "pdfs": 50},
        "bestand": {"aktive_abos": 12, "nutzer_mit_abo": 5, "themen_abos": 9,
                    "personen_abos": 3},
    }
    d.update(ueber)
    return d


NAMEN = {"oparla": "Musterstadt", "badrothenfelde": "Bad Rothenfelde"}


def test_betreff_nennt_tag_und_aktive_redakteure():
    betreff, _, _ = anm.bericht_rendern(daten(), namen=NAMEN)
    assert "Mo 21.09." in betreff
    assert "7 aktiv" in betreff


def test_montagsmail_nennt_das_wochenende_im_betreff():
    d = daten(von=datetime.date(2026, 9, 25), bis=datetime.date(2026, 9, 27),
              export_bis=datetime.date(2026, 9, 27))
    betreff, _, _ = anm.bericht_rendern(d, namen=NAMEN)
    assert "Fr 25.09.–So 27.09." in betreff


def test_html_und_text_tragen_die_kernzahlen():
    _, html, text = anm.bericht_rendern(daten(), namen=NAMEN)
    for teil in (html, text):
        assert "Musterstadt" in teil          # Anzeigename statt Slug
        assert "Windpark" in teil
        assert "3,5 h" in teil              # deutsche Dezimalzahl
        assert "Kita Schölerberg" in teil


def test_suchen_ohne_treffer_werden_eigens_ausgewiesen():
    _, html, text = anm.bericht_rendern(daten(), namen=NAMEN)
    assert "ohne Treffer" in text
    ohne = text.split("ohne Treffer", 1)[1]
    assert "Stadthalle" in ohne and "Windpark" not in ohne


def test_dreissig_tage_vergleich_mit_vorzeichen():
    _, _, text = anm.bericht_rendern(daten(), namen=NAMEN)
    assert "+100 %" in text     # aktive 10 -> 20
    assert "−25 %" in text      # Stunden 40 -> 30
    assert "±0 %" in text       # Seitenaufrufe gleich
    assert "neu" in text        # Suchen 0 -> 150: kein Prozentwert möglich


def test_ohne_volle_vorperiode_kein_prozentvergleich():
    # Das Journal beginnt am 24.08.: bis 23.10. gibt es keine vollen 30 Tage davor,
    # ein Delta wie +2400 % wäre ein Artefakt des Datenbeginns.
    d = daten(summe30_vorher=None, vergleich_ab=datetime.date(2026, 10, 23))
    _, html, text = anm.bericht_rendern(d, namen=NAMEN)
    assert "%" not in text.split("30 Tage", 1)[1].split("Dashboard", 1)[0]
    assert "Fr 23.10." in text and "Fr 23.10." in html
    assert "20" in text    # die 30-Tage-Summe selbst bleibt


def test_suchbegriffe_werden_html_escaped():
    z = daten()["zeitraum"] | {"suchbegriffe": [("<script>x</script>", 1, 0)]}
    _, html, _ = anm.bericht_rendern(daten(zeitraum=z), namen=NAMEN)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_warnt_oben_wenn_der_export_hinterherhaengt():
    d = daten(export_bis=datetime.date(2026, 9, 20))
    betreff, html, text = anm.bericht_rendern(d, namen=NAMEN)
    assert "unvollständig" in betreff
    assert text.lstrip().startswith("ACHTUNG")
    assert "unvollständig" in html.split("Aktive Redakteure", 1)[0]


def test_warnt_wenn_posthog_weniger_seitenaufrufe_hat_als_der_rollup():
    # Export lief, aber PostHog hat noch nicht alles eingelesen (Ingestion-Lag)
    d = daten(luecken=[datetime.date(2026, 9, 21)])
    betreff, _, text = anm.bericht_rendern(d, namen=NAMEN)
    assert "unvollständig" in betreff
    assert "Mo 21.09." in text.split("\n", 1)[0]


def test_ohne_warnung_bei_aktuellem_export():
    betreff, _, text = anm.bericht_rendern(daten(), namen=NAMEN)
    assert "unvollständig" not in betreff + text


# ---------------------------------------------------------------------------
# 3. Lauf mit Attrappen
# ---------------------------------------------------------------------------
DIENSTAG = datetime.date(2026, 9, 22)
MONTAG_21 = datetime.date(2026, 9, 21)


class Speicher:
    def __init__(self, letzter=None, export_bis=MONTAG_21, rollup_seiten=None):
        self._stand = {"letzterBerichtstag": letzter.isoformat()} if letzter else {}
        self._export_bis = export_bis
        self._rollup = rollup_seiten or {}
        self.geschrieben = []

    def stand(self):
        return self._stand

    def export_bis(self):
        return self._export_bis

    def rollup_seiten(self, tag):
        return self._rollup.get(tag)

    def schreibe_stand(self, neu):
        self.geschrieben.append(neu)


class Post:
    def __init__(self, ok=True):
        self.ok, self.mails = ok, []

    def __call__(self, empfaenger, betreff, html, text):
        self.mails.append((empfaenger, betreff, html, text))
        return self.ok


def abfragen_fake(aktive=7, seiten=None):
    aufrufe = []

    def abfragen(von, bis, heute):
        aufrufe.append((von, bis, heute))
        d = daten(von=von, bis=bis)
        d["zeitraum"] = d["zeitraum"] | {"aktive": aktive}
        d["seiten_je_tag"] = seiten if seiten is not None else {von: 23}
        for k in ("export_bis", "luecken"):
            d.pop(k, None)
        return d
    abfragen.aufrufe = aufrufe
    return abfragen


def laufen(speicher=None, post=None, abfragen=None, heute=DIENSTAG, **kw):
    speicher = speicher or Speicher()
    post = post or Post()
    abfragen = abfragen or abfragen_fake()
    bericht = anm.lauf(heute=heute, speicher=speicher, abfragen=abfragen, sende=post,
                       empfaenger="flo@example.org", namen=NAMEN, **kw)
    return bericht, speicher, post, abfragen


def test_normaler_lauf_schickt_eine_mail_und_merkt_sich_den_tag():
    bericht, speicher, post, abfragen = laufen()
    assert abfragen.aufrufe == [(MONTAG_21, MONTAG_21, DIENSTAG)]
    [(an, betreff, _, _)] = post.mails
    assert an == "flo@example.org" and "Mo 21.09." in betreff
    assert speicher.geschrieben[-1]["letzterBerichtstag"] == "2026-09-21"
    assert bericht["gesund"] is True


def test_zweiter_lauf_am_selben_morgen_schickt_nichts_und_pingt_nicht():
    # Ein Hand-Lauf nach einer Warnmail darf den ausgebliebenen Ping nicht nachholen
    bericht, speicher, post, abfragen = laufen(Speicher(letzter=MONTAG_21))
    assert post.mails == [] and abfragen.aufrufe == [] and speicher.geschrieben == []
    assert bericht["gesund"] is False


def test_gedeckeltes_nachholen_nennt_die_ausgelassenen_tage():
    heute = datetime.date(2026, 9, 30)
    bericht, _, post, _ = laufen(Speicher(letzter=datetime.date(2026, 9, 1),
                                          export_bis=datetime.date(2026, 9, 29)), heute=heute)
    [(_, _, html, text)] = post.mails
    assert "Mi 02.09. bis Di 22.09. nicht berichtet" in text
    assert "Mi 02.09. bis Di 22.09. nicht berichtet" in html


def test_gescheiterter_versand_haelt_den_marker_und_ist_ungesund():
    bericht, speicher, post, _ = laufen(post=Post(ok=False))
    assert len(post.mails) == 1
    assert speicher.geschrieben == []
    assert bericht["gesund"] is False


def test_haengender_export_warnt_und_ist_ungesund():
    bericht, speicher, post, _ = laufen(Speicher(export_bis=datetime.date(2026, 9, 20)))
    [(_, betreff, _, _)] = post.mails
    assert "unvollständig" in betreff
    assert bericht["gesund"] is False
    # Die Mail ging raus und sagte es: nicht morgen denselben Tag noch einmal
    assert speicher.geschrieben[-1]["letzterBerichtstag"] == "2026-09-21"


def test_posthog_mit_weniger_seitenaufrufen_als_der_rollup_ist_eine_luecke():
    bericht, _, post, _ = laufen(Speicher(rollup_seiten={MONTAG_21: 30}),
                                 abfragen=abfragen_fake(seiten={MONTAG_21: 20}))
    [(_, betreff, _, _)] = post.mails
    assert "unvollständig" in betreff
    assert bericht["gesund"] is False


def test_null_aktive_an_einem_werktag_ist_ungesund():
    bericht, _, post, _ = laufen(abfragen=abfragen_fake(aktive=0))
    assert len(post.mails) == 1
    assert bericht["gesund"] is False


def test_null_aktive_nur_am_wochenende_ist_gesund():
    # Montagsmail über Fr–So: kommt nur vor, wenn der Marker bei Sa steht
    samstag = datetime.date(2026, 9, 26)
    bericht, _, _, _ = laufen(Speicher(letzter=samstag, export_bis=datetime.date(2026, 9, 27)),
                              abfragen=abfragen_fake(aktive=0),
                              heute=datetime.date(2026, 9, 28))
    assert bericht["gesund"] is True


def test_probelauf_schickt_nichts_und_schreibt_nichts():
    bericht, speicher, post, _ = laufen(dry_run=True)
    assert post.mails == [] and speicher.geschrieben == []
    assert bericht["gesund"] is False


def test_abo_mails_und_klicks_je_art():
    d = daten(abo_mails={"mails": 5, "mails_thema": 2, "mails_person": 3,
                         "klicks": {"thema": 1, "person": 4, "unbekannt": 0}})
    _, html, text = anm.bericht_rendern(d, namen=NAMEN)
    for teil in (html, text):
        assert "Abo-Mails: 5 versandt (2 Themen, 3 Personen)" in teil
        assert "Klicks: 1 aus Themen-, 4 aus Personen-Mails" in teil


def test_abo_mails_ohne_vollstaendige_aufteilung_nennen_nur_die_summe():
    """Tage vor der Aufteilung tragen keine Art. Dann schweigt die Mail über
    die Arten, statt die fehlenden Mails einer Art zuzuschlagen."""
    d = daten(abo_mails={"mails": 5, "mails_thema": 1, "mails_person": 0,
                         "klicks": {"thema": 0, "person": 0, "unbekannt": 2}})
    _, _, text = anm.bericht_rendern(d, namen=NAMEN)
    assert "Abo-Mails: 5 versandt, 2 Klicks" in text
    assert "Themen-Mails" not in text


def test_klicks_aus_alten_mails_stehen_daneben_statt_die_aufteilung_zu_kippen():
    """Klick-Tokens verfallen nie; alte Klicks tröpfeln wochenlang nach. Sie
    sind ein bekanntes Unbekanntes und stehen deshalb eigens da."""
    d = daten(abo_mails={"mails": 5, "mails_thema": 2, "mails_person": 3,
                         "klicks": {"thema": 1, "person": 4, "unbekannt": 2}})
    _, _, text = anm.bericht_rendern(d, namen=NAMEN)
    assert "Klicks: 1 aus Themen-, 4 aus Personen-Mails, 2 aus älteren Mails" in text


def test_abo_bestand_nennt_nutzer_je_art():
    d = daten(bestand={"aktive_abos": 12, "nutzer_mit_abo": 5, "themen_abos": 9,
                       "personen_abos": 3, "nutzer_mit_themen_abo": 4,
                       "nutzer_mit_personen_abo": 2})
    _, html, text = anm.bericht_rendern(d, namen=NAMEN)
    for teil in (html, text):
        assert "von 5 Redakteuren (4 mit Themen-, 2 mit Personen-Abo)" in teil


def test_nutzerregel_laesst_das_test_konto_aussen_vor():
    """Das Test-Konto der Browser-Abnahme schickt nur auf ausdrücklichen
    Schalter an PostHog, und dann mit `testkonto: true` an jedem Ereignis
    (frontend/lib/analytics/posthog-config.ts). Die Mail zählt es nie mit."""
    assert "isNull(properties.testkonto)" in anm.NUTZER


def test_abfrage_liest_nach_uuid_dedupliziert():
    """PostHog führt wiederholt gesendete Ereignisse nicht verlässlich zusammen
    (2026-09-25: 2.808 Zeilen, 2.416 UUIDs); Summen der Mail lägen sonst zu hoch."""
    gesendet = []

    class Antwort:
        status_code = 200
        text = ""

        def json(self):
            return {"results": [[1]]}

    def post(url, headers=None, json=None, timeout=None):
        gesendet.append(json["query"]["query"])
        return Antwort()

    anm.posthog_abfrage("phx_x", post=post)("SELECT count() FROM events WHERE 1")
    assert gesendet == ["SELECT count() FROM (SELECT uuid, event, timestamp, distinct_id, "
                        "properties FROM events LIMIT 1 BY uuid) WHERE 1"]


def _spalten(sql: str) -> int:
    """Zahl der Spalten der äußersten SELECT-Liste (Kommas auf Ebene 0)."""
    tiefe, n = 0, 1
    rumpf = sql[len("SELECT "):]
    for i, c in enumerate(rumpf):
        if c == "(":
            tiefe += 1
        elif c == ")":
            tiefe -= 1
        elif c == "," and tiefe == 0:
            n += 1
        elif tiefe == 0 and rumpf.startswith(" FROM ", i):
            return n
    return n


def _ebene0(sql: str) -> str:
    """Nur der Text der äußersten Ebene, ohne Klammerinhalte."""
    tiefe, out = 0, []
    for c in sql:
        tiefe += c == "("
        if tiefe == 0:
            out.append(c)
        tiefe -= c == ")"
    return "".join(out)


def test_suchen_zaehlen_keine_tipp_zwischenstaende():
    """Bis 2026-09-29 protokollierte das Suchfeld jeden Tipp-Zwischenstand
    („k", „ku", „kun"); die Mail nannte ~3× so viele Suchen wie Recherchen.
    Jede Abfrage, die Suchbegriffe zählt, schließt sie aus (`hq.SUCHE`)."""
    import analytics_hogql as hq
    gestellt = []

    def abfrage(sql):
        gestellt.append(sql)
        if "GROUP BY" in _ebene0(sql):
            return []
        return [[0] * _spalten(sql)]

    tag = datetime.date(2026, 9, 28)
    anm.abfragen_posthog(abfrage)(tag, tag, tag + datetime.timedelta(days=1))
    mit_suche = [s for s in gestellt if "suchbegriff" in s]
    assert len(mit_suche) >= 2      # Summe der 30 Tage, Suchbegriffe
    for s in gestellt:
        assert "event = 'suchbegriff'" not in s.replace(hq.SUCHE, "").replace(
            hq.KEIN_ZWISCHENSTAND, ""), s
        # Die Aufstellung je Ereignis trägt `suchbegriff` als „Suchen" in die Mail.
        if s.startswith("SELECT event, count()"):
            assert hq.KEIN_ZWISCHENSTAND in s
