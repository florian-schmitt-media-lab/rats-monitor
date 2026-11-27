"""Uhrzeit und Ort einer Sitzung — Härtung im Index und Merge-Verhalten.

Die fünf RIS-Familien liefern beides in fünf Schreibweisen ("16:30 Uhr",
"2026-08-26T18:00:00", ein mehrzeiliges Adressfeld …). Gehärtet wird an EINER
Stelle — `s3sitzungen.to_index_record` —, damit Kalender-Lauf und Einmal-
Reparatur denselben Wert schreiben.
"""
from datetime import date

import pytest

import s3sitzungen
from fake_gcs import FakeBucket


@pytest.fixture(autouse=True)
def _heute_vor_den_fixtures(monkeypatch):
    """Die Fixtures unten tagen am 2026-08-20 — „heute" liegt davor, damit ihre
    Uhrzeit als Plan-Zeit gilt. Wer die Zeit weiterlaufen lässt, setzt `_heute`
    im Test selbst neu."""
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 8, 11))


def test_uhrzeit_aus_den_schreibweisen_der_quellen():
    n = s3sitzungen.norm_uhrzeit
    assert n("16:30 Uhr") == "16:30"          # Session (si0040/si0057)
    assert n("18:00 ") == "18:00"             # regisafe (.period-time)
    assert n("2026-08-26T18:00:00") == "18:00"          # ISO-Zeitstempel ohne Zone
    assert n("2026-10-28T19:30:00+01:00") == "19:30"    # OParl (Ortszeit)
    assert n("9:05") == "09:05"


def test_mitternacht_ist_keine_uhrzeit():
    """Musterstadts OParl schreibt für den gesamten Altbestand `T00:00:00` — der
    Platzhalter einer Quelle ohne gepflegte Uhrzeit, keine Sitzung um Mitternacht."""
    n = s3sitzungen.norm_uhrzeit
    assert n("2005-01-06T00:00:00+01:00") is None
    assert n("00:00 Uhr") is None
    assert n(None) is None
    assert n("") is None
    assert n("Ratssaal, Markt 22, 49324 Melle") is None


def test_ort_wird_einzeilig():
    """Manche Quellen liefern das Adressfeld MEHRZEILIG (Haus / PLZ Ort / Raum). Der Index
    hält eine Zeile — das Frontend setzt den Ort in eine Kopfzeile, kein Adressblock."""
    n = s3sitzungen.norm_ort
    assert n("Musterstr. 1\n00000 Musterdorf\nBesprechungsraum 1.OG") == \
        "Musterstr. 1, 00000 Musterdorf, Besprechungsraum 1.OG"
    assert n("  Ratssaal, Markt 22, 49324 Melle  ") == "Ratssaal, Markt 22, 49324 Melle"
    assert n("") is None
    assert n(None) is None


def test_ort_verwirft_das_leere_raum_label():
    """Ist an einer Sitzung KEIN Raum gepflegt, druckt die Quelle in die
    dritte Zeile das blanke Feldlabel „Raum". Das ist keine Ortsangabe."""
    assert s3sitzungen.norm_ort("Grundschule Lindenweg\n00000 Musterdorf\nRaum") == \
        "Grundschule Lindenweg, 00000 Musterdorf"


def _sitzung(**over):
    rec = {"slug": "melle", "stadt": "Melle", "source_id": "9404",
           "gremium": "Beirat für Menschen mit Behinderung",
           "sitzungsdatum": "2026-08-20", "detail_url": "https://x.invalid/si0057",
           "dokumente": []}
    rec.update(over)
    return rec


def test_index_record_haertet_uhrzeit_und_ort():
    ir = s3sitzungen.to_index_record(_sitzung(
        uhrzeit="16:30 Uhr", ort="Gemeindehaus St. Matthäus\n49324 Melle"))

    assert ir["uhrzeit"] == "16:30"
    assert ir["ort"] == "Gemeindehaus St. Matthäus, 49324 Melle"


def test_index_record_laesst_fehlende_angaben_weg():
    """Ein FEHLENDES Feld heisst „weiss ich nicht" — nur so kann der Merge die
    Angabe des Kalender-Laufs vor dem stündlichen Dokumenten-Lauf schuetzen."""
    ir = s3sitzungen.to_index_record(_sitzung())

    assert "uhrzeit" not in ir and "ort" not in ir


def test_listing_zeit_vergangener_sitzung_wird_nicht_uebernommen(monkeypatch):
    """Nach der Sitzung ersetzen die RIS den geplanten Beginn durch den
    tatsächlichen aus dem Protokoll (OParl Musterstadt: 17:08 statt 17:00 laut
    Einladung). Diese Zahl ist keine Plan-Zeit — der Ort dagegen bleibt gültig."""
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 9, 23))
    ir = s3sitzungen.to_index_record(_sitzung(
        uhrzeit="2026-08-20T17:08:00+02:00", ort="Ratssaal\nMarkt 22"))

    assert "uhrzeit" not in ir
    assert ir["ort"] == "Ratssaal, Markt 22"


def test_sitzungstag_ueberschreibt_den_plan_nicht(monkeypatch):
    """Am Sitzungstag kann die Quelle abends schon die Ist-Zeit tragen; der
    Plan-Wert steht seit dem Vortag im Index und bleibt."""
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung(uhrzeit="17:00")])
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 8, 20))
    s3sitzungen.merge_new(fake, [_sitzung(uhrzeit="17:08")])
    s3sitzungen.patch_termin(fake, {"melle:9404": {"uhrzeit": "17:09"}})

    assert s3sitzungen.load_index(fake)[0]["uhrzeit"] == "17:00"


def test_sitzungstag_fuellt_eine_luecke(monkeypatch):
    """Eine kurzfristig angesetzte Sitzung, erstmals am Sitzungstag gelistet:
    genau heute braucht die Redaktion die Uhrzeit."""
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 8, 20))
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung(uhrzeit="11:00")])
    s3sitzungen.merge_new(fake, [_sitzung(source_id="9405")])
    s3sitzungen.patch_termin(fake, {"melle:9405": {"uhrzeit": "12:00"}})

    idx = {e["id"]: e.get("uhrzeit") for e in s3sitzungen.load_index(fake)}
    assert idx == {"melle:9404": "11:00", "melle:9405": "12:00"}


def test_stuendlicher_lauf_ersetzt_plan_nicht_durch_ist_zeit(monkeypatch):
    """DER Bug: der stündliche OParl-Lauf holt die Sitzung erneut, sobald das
    Protokoll kommt — und brachte dabei die Ist-Zeit mit, die den Plan überschrieb."""
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung(uhrzeit="17:00")])      # vor der Sitzung
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 9, 1))
    s3sitzungen.merge_new(fake, [_sitzung(uhrzeit="17:08")])      # Protokoll da

    assert s3sitzungen.load_index(fake)[0]["uhrzeit"] == "17:00"


def test_sitzung_ohne_datum_bekommt_keine_zeit():
    ir = s3sitzungen.to_index_record(_sitzung(sitzungsdatum=None, uhrzeit="17:00"))

    assert "uhrzeit" not in ir


def test_stuendlicher_lauf_raeumt_termin_und_ort_nicht_weg():
    """DER Punkt, an dem die zwei Jobs sich in die Quere kaemen: Uhrzeit und Ort
    stehen nur im Kalender-Listing. Der stündliche Dokumenten-Lauf schreibt
    dieselbe Sitzung erneut — ohne Schutz wäre die Angabe eine Stunde später weg."""
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung(uhrzeit="16:30", ort="Ratssaal, Markt 22")])
    s3sitzungen.merge_new(fake, [_sitzung(dokumente=[])])   # stündlicher Lauf

    eintrag = s3sitzungen.load_index(fake)[0]
    assert eintrag["uhrzeit"] == "16:30"
    assert eintrag["ort"] == "Ratssaal, Markt 22"


def test_verlegte_sitzung_bekommt_den_neuen_termin():
    """Der Schutz darf nicht einfrieren: meldet der Kalender einen neuen Wert,
    gewinnt er — Sitzungen werden verlegt."""
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung(uhrzeit="16:30", ort="Ratssaal")])
    s3sitzungen.merge_new(fake, [_sitzung(uhrzeit="18:00", ort="Forum Melle")])

    eintrag = s3sitzungen.load_index(fake)[0]
    assert eintrag["uhrzeit"] == "18:00"
    assert eintrag["ort"] == "Forum Melle"


def test_patch_termin_setzt_nur_die_zwei_felder():
    """Die Einmal-Reparatur fasst nichts anderes an: Dokumente und Tagesordnung
    des Bestands bleiben, wie sie sind."""
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung(tops=[{"betreff": "Eröffnung",
                                                 "reihenfolge": 0}])])

    getroffen = s3sitzungen.patch_termin(
        fake, {"melle:9404": {"uhrzeit": "16:30 Uhr", "ort": "Ratssaal\nMarkt 22"}})

    eintrag = s3sitzungen.load_index(fake)[0]
    assert getroffen == 1
    assert eintrag["uhrzeit"] == "16:30"
    assert eintrag["ort"] == "Ratssaal, Markt 22"
    assert [t["betreff"] for t in eintrag["tops"]] == ["Eröffnung"]


def test_patch_termin_ohne_treffer_schreibt_nicht():
    """Kein Write heisst: der Index behält seine Generation und das Frontend
    seinen Cache (gleiche Regel wie s3index.patch_beratungen)."""
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung()])
    vorher = fake.objects[s3sitzungen.INDEX_KEY]

    assert s3sitzungen.patch_termin(fake, {"melle:0815": {"uhrzeit": "18:00"}}) == 0
    assert fake.objects[s3sitzungen.INDEX_KEY] is vorher


def test_patch_termin_schreibt_keine_ist_zeit(monkeypatch):
    """Die Einmal-Reparatur vom 2026-08-24 las das Listing 400 Tage zurück und
    schrieb so die Protokoll-Ist-Zeiten in den Bestand. Der Ort bleibt erlaubt."""
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung(uhrzeit="17:00")])
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 9, 23))

    getroffen = s3sitzungen.patch_termin(
        fake, {"melle:9404": {"uhrzeit": "17:08", "ort": "Forum Melle"}})

    eintrag = s3sitzungen.load_index(fake)[0]
    assert getroffen == 1
    assert eintrag["uhrzeit"] == "17:00"
    assert eintrag["ort"] == "Forum Melle"


def test_patch_planzeit_setzt_und_entfernt_nur_gezielt(monkeypatch):
    """Der Einladungs-Pfad darf die Ist-Zeit einer VERGANGENEN Sitzung ersetzen
    (das kann das Listing nicht mehr), und die Einmal-Reparatur darf eine
    unbelegte Ist-Zeit entfernen. Alles andere am Eintrag bleibt."""
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [
        _sitzung(uhrzeit="17:00", ort="Ratssaal"),
        _sitzung(source_id="9405", uhrzeit="18:00"),
        _sitzung(source_id="9406", uhrzeit="19:00")])
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 9, 23))

    ergebnis = s3sitzungen.patch_planzeit(
        fake, {"melle:9404": "16:00"}, entfernen={"melle:9405"})

    idx = {e["id"]: e for e in s3sitzungen.load_index(fake)}
    assert ergebnis == {"gesetzt": 1, "entfernt": {"melle:9405": "18:00"}}
    assert idx["melle:9404"]["uhrzeit"] == "16:00"
    assert idx["melle:9404"]["ort"] == "Ratssaal"
    assert "uhrzeit" not in idx["melle:9405"]
    assert idx["melle:9406"]["uhrzeit"] == "19:00"


def test_patch_planzeit_ohne_aenderung_schreibt_nicht():
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung(uhrzeit="17:00")])
    vorher = fake.objects[s3sitzungen.INDEX_KEY]

    ergebnis = s3sitzungen.patch_planzeit(
        fake, {"melle:9404": "17:00", "melle:0815": "18:00"}, entfernen={"melle:0816"})

    assert ergebnis == {"gesetzt": 0, "entfernt": {}}
    assert fake.objects[s3sitzungen.INDEX_KEY] is vorher


def test_patch_planzeit_ueberschreibt_keinen_zwischenzeitlichen_wert():
    """Der Einladungs-Pass entscheidet auf dem GELESENEN Stand; schreibt der
    Kalender dazwischen (Lücke gefüllt, Sitzung verlegt), gewinnt dessen Wert.
    `erwartet` ist der Stand, auf dem die Entscheidung fiel."""
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung(),
                                 _sitzung(source_id="9405", uhrzeit="17:08")])
    s3sitzungen.merge_new(fake, [_sitzung(uhrzeit="18:00"),       # Kalender dazwischen
                                 _sitzung(source_id="9405", uhrzeit="18:30")])

    ergebnis = s3sitzungen.patch_planzeit(
        fake, {"melle:9404": "17:00"}, entfernen={"melle:9405"},
        erwartet={"melle:9404": None, "melle:9405": "17:08"})

    idx = {e["id"]: e.get("uhrzeit") for e in s3sitzungen.load_index(fake)}
    assert idx == {"melle:9404": "18:00", "melle:9405": "18:30"}
    assert ergebnis == {"gesetzt": 0, "entfernt": {}}


# --- Plan-Zeit vergangener Sitzungen aus einer markierten Quelle ---
# Die Quelle markiert ihre Uhrzeit per `uhrzeit_quelle`; nur dann gilt sie an
# einer VERGANGENEN Sitzung, und nur auf der Viertelstunde (s. `_uhrzeit_aus_quelle`).
VIERTEL = s3sitzungen.UHRZEIT_PLAN_VIERTEL


def test_markierte_quelle_liefert_plan_zeit_auf_der_viertelstunde(monkeypatch):
    """Eine markierte Quelle trägt an vergangenen Sitzungen fast immer genau die
    Plan-Zeit; die Abweichler liegen neben der Viertelstunde."""
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 10, 6))
    ir = s3sitzungen.to_index_record(_sitzung(
        uhrzeit="2026-08-20T19:00:00", uhrzeit_quelle=VIERTEL))

    assert ir["uhrzeit"] == "19:00"


def test_markierte_quelle_neben_der_viertelstunde_ist_ist_zeit(monkeypatch):
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 10, 6))
    ir = s3sitzungen.to_index_record(_sitzung(
        uhrzeit="2026-08-20T19:08:00", uhrzeit_quelle=VIERTEL))

    assert "uhrzeit" not in ir


def test_ohne_markierung_bleibt_die_alte_regel(monkeypatch):
    """Ohne Markierung gilt die strenge Regel, auch auf der Viertelstunde."""
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 10, 6))
    ir = s3sitzungen.to_index_record(_sitzung(uhrzeit="2026-08-20T19:00:00"))

    assert "uhrzeit" not in ir


def test_markierung_landet_nicht_im_index(monkeypatch):
    """Der Index geht an jeden Besucher; die Markierung braucht dort niemand."""
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 10, 6))
    ir = s3sitzungen.to_index_record(_sitzung(uhrzeit="19:00", uhrzeit_quelle=VIERTEL))

    assert "uhrzeit_quelle" not in ir


def test_markierte_quelle_ohne_datum_bekommt_keine_zeit(monkeypatch):
    ir = s3sitzungen.to_index_record(_sitzung(
        sitzungsdatum=None, uhrzeit="19:00", uhrzeit_quelle=VIERTEL))

    assert "uhrzeit" not in ir


def test_markierte_quelle_kuenftig_unveraendert():
    """Vor der Sitzung gilt jede Quellen-Uhrzeit als Plan, auch 17:01."""
    ir = s3sitzungen.to_index_record(_sitzung(uhrzeit="17:01", uhrzeit_quelle=VIERTEL))

    assert ir["uhrzeit"] == "17:01"


def test_merge_fuellt_mit_markierter_quelle_nur_die_luecke(monkeypatch):
    """Streng additiv: eine vorhandene Uhrzeit bleibt, auch wenn das JSON an der
    vergangenen Sitzung eine andere Viertelstunde nennt (der eine Fall der Probe:
    Plan 18:30, JSON 19:00)."""
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung(uhrzeit="18:30"), _sitzung(source_id="9405")])
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 10, 6))
    s3sitzungen.merge_new(fake, [
        _sitzung(uhrzeit="2026-08-20T19:00:00", uhrzeit_quelle=VIERTEL),
        _sitzung(source_id="9405", uhrzeit="2026-08-20T19:00:00", uhrzeit_quelle=VIERTEL)])

    idx = {e["id"]: e.get("uhrzeit") for e in s3sitzungen.load_index(fake)}
    assert idx == {"melle:9404": "18:30", "melle:9405": "19:00"}


def test_patch_termin_mit_markierter_quelle(monkeypatch):
    """Die Einmal-Reparatur füllt Lücken auf der Viertelstunde, verwirft die
    Ist-Zeit und überschreibt nie einen Bestand."""
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung(uhrzeit="18:30"),
                                 _sitzung(source_id="9405"),
                                 _sitzung(source_id="9406")])
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 10, 6))

    getroffen = s3sitzungen.patch_termin(fake, {
        "melle:9404": {"uhrzeit": "2026-08-20T19:00:00", "uhrzeit_quelle": VIERTEL},
        "melle:9405": {"uhrzeit": "2026-08-20T19:00:00", "uhrzeit_quelle": VIERTEL},
        "melle:9406": {"uhrzeit": "2026-08-20T19:52:00", "uhrzeit_quelle": VIERTEL},
    })

    idx = {e["id"]: e.get("uhrzeit") for e in s3sitzungen.load_index(fake)}
    assert getroffen == 1
    assert idx == {"melle:9404": "18:30", "melle:9405": "19:00", "melle:9406": None}


def test_patch_termin_ohne_markierung_fuellt_keine_vergangene_luecke(monkeypatch):
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung()])
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 10, 6))

    assert s3sitzungen.patch_termin(fake, {"melle:9404": {"uhrzeit": "19:00"}}) == 0
