"""Tagesordnungen (`tops[]`) im Sitzungs-Index — Datenmodell und Merge-Regeln.

Der heikle Punkt ist der Merge: ZWEI Jobs fassen denselben Index an. Der
stündliche Dokumenten-Lauf kennt keine TOPs, der eigene Kalender-Lauf schreibt
sie. Ohne feld-erhaltenden Merge löschte der stündliche Lauf jede Nacht die
Tagesordnungen wieder weg.
"""
import s3sitzungen
from fake_gcs import FakeBucket
from tests import portal_cfgs as PC


def _sitzung(**over):
    rec = {
        "slug": "oparla",
        "stadt": "Musterstadt",
        "source_id": "9131100",
        "gremium": "Rat der Stadt Musterstadt",
        "sitzungsdatum": "2026-06-30",
        "oeffentlich": 1,
        "detail_url": "https://example.invalid/to010?SILFDNR=9131100",
        "dokumente": [],
    }
    rec.update(over)
    return rec


TOP = {
    "nummer": "Ö 4.2.1",
    "betreff": "Änderungsantrag zur Zukunftsinvestitionsplanung",
    "oeffentlich": True,
    "reihenfolge": 12,
    "vorlage_source_id": "9144672",
    "vorlagennummer": "VO/2026/8330",
    "vorlage_id": "oparla:9144672",
    "beschlussart": None,
    "bemerkung": "Tischvorlage",
}


def test_to_index_record_uebernimmt_tops_und_stand():
    rec = _sitzung(tops=[TOP], tops_stand="2026-06-28")
    ir = s3sitzungen.to_index_record(rec)
    assert ir["tops"] == [TOP]
    assert ir["tops_stand"] == "2026-06-28"


def test_to_index_record_ohne_tops_laesst_die_felder_weg():
    # Der stündliche Dokumenten-Lauf kennt keine TOPs. Ein leeres `tops: []` im
    # Record wäre eine Aussage („diese Sitzung hat keine Punkte") — ein
    # FEHLENDES Feld ist die richtige: „weiß ich nicht".
    ir = s3sitzungen.to_index_record(_sitzung())
    assert "tops" not in ir
    assert "tops_stand" not in ir


def test_to_index_record_haertet_die_top_felder():
    roh = {
        "nummer": "  1. ",
        "betreff": " Bericht ",
        "reihenfolge": "3",
        "unbekannt": "weg damit",
    }
    ir = s3sitzungen.to_index_record(_sitzung(tops=[roh]))
    assert ir["tops"] == [{
        "nummer": "1.",
        "betreff": "Bericht",
        "oeffentlich": None,
        "reihenfolge": 3,
        "vorlage_source_id": None,
        "vorlagennummer": None,
        "vorlage_id": None,
        "beschlussart": None,
        "bemerkung": None,
    }]


def test_to_index_record_sortiert_nach_reihenfolge():
    # Nummern-Strings sortieren nicht ("Ö 10" vor "Ö 2"); die Position im
    # Quell-Listing ist die einzige verlässliche Ordnung.
    tops = [{"betreff": "b", "reihenfolge": 2}, {"betreff": "a", "reihenfolge": 1}]
    ir = s3sitzungen.to_index_record(_sitzung(tops=tops))
    assert [t["betreff"] for t in ir["tops"]] == ["a", "b"]


def test_merge_ersetzt_tops_vollstaendig():
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung(tops=[TOP], tops_stand="2026-06-28")])
    neuer_top = {**TOP, "betreff": "Neu gefasst"}
    s3sitzungen.merge_new(fake, [_sitzung(tops=[neuer_top], tops_stand="2026-06-29")])

    index = s3sitzungen.load_index(fake)
    assert len(index) == 1
    # Ersetzen, nicht mergen — es gibt keine Versionshaltung.
    assert [t["betreff"] for t in index[0]["tops"]] == ["Neu gefasst"]
    assert index[0]["tops_stand"] == "2026-06-29"


def test_merge_ohne_tops_erhaelt_vorhandene():
    # DER Punkt, an dem die zwei Jobs sich in die Quere kommen könnten.
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung(tops=[TOP], tops_stand="2026-06-28")])
    s3sitzungen.merge_new(fake, [_sitzung(dokumente=[])])  # stündlicher Lauf

    index = s3sitzungen.load_index(fake)
    assert index[0]["tops"] == [TOP]
    assert index[0]["tops_stand"] == "2026-06-28"


def test_merge_leere_top_liste_loescht_bewusst():
    # Ein Kalenderlauf, der ausdrücklich `tops: []` meldet, hat nachgesehen und
    # nichts gefunden (Tagesordnung zurückgezogen) — das muss durchkommen.
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [_sitzung(tops=[TOP], tops_stand="2026-06-28")])
    s3sitzungen.merge_new(fake, [_sitzung(tops=[], tops_stand="2026-06-30")])

    index = s3sitzungen.load_index(fake)
    assert index[0]["tops"] == []
    assert index[0]["tops_stand"] == "2026-06-30"


def test_merge_erhaelt_dokumente_bei_reinem_kalenderlauf():
    # Spiegelbild: der Kalenderlauf kennt die Dokumente nicht und darf sie
    # ebenso wenig wegräumen wie der Dokumenten-Lauf die TOPs.
    fake = FakeBucket()
    doc = {"doktyp": "protokoll", "label": "Niederschrift", "status": None,
           "freigabedatum": "2026-07-01", "pdf_url": "https://example.invalid/p.pdf"}
    s3sitzungen.merge_new(fake, [_sitzung(dokumente=[doc])])
    s3sitzungen.merge_new(fake, [_sitzung(dokumente=None, tops=[TOP],
                                          tops_stand="2026-06-28")])

    index = s3sitzungen.load_index(fake)
    assert len(index[0]["dokumente"]) == 1
    assert index[0]["tops"] == [TOP]


# --- Kalender ohne Unterlagen ---------------------------------------------

def test_kuenftige_sitzung_kommt_ohne_dokumente_in_den_index():
    import scrape_incremental as SI
    from datetime import date, timedelta
    morgen = (date.today() + timedelta(days=1)).isoformat()
    gestern = (date.today() - timedelta(days=1)).isoformat()
    heute = date.today().isoformat()

    # Ein Sitzungskalender, der Termine erst mit Unterlagen zeigt, ist kein
    # Kalender. Vergangene Sitzungen behalten die Bedingung — sie schuetzt vor
    # leeren Alt-Einträgen aus abgebrochenen Laeufen.
    assert SI._kuenftig(morgen) is True
    assert SI._kuenftig(heute) is True
    assert SI._kuenftig(gestern) is False
    assert SI._kuenftig(None) is False
    assert SI._kuenftig("") is False


def test_patch_verknuepfung_holt_spaet_erschienene_vorlage_nach(monkeypatch):
    PC.betreff_bruecke_wie(monkeypatch, "oparla")
    # Der Punkt kam ohne Link in den Index (die Vorlage fehlte beim
    # Kalenderlauf). Der Bestandslauf setzt ihn, sobald der Index sie kennt.
    import top_verknuepfung as TV
    fake = FakeBucket()
    ohne = {**TOP, "vorlage_source_id": None, "vorlagennummer": None, "vorlage_id": None,
            "betreff": "Wirtschaftsplan"}
    s3sitzungen.merge_new(fake, [_sitzung(tops=[ohne], tops_stand="2026-06-28")])
    idx = TV.baue_index([{"id": "oparla:9", "slug": "oparla",
                          "betreff": "Wirtschaftsplan", "freigabedatum": "2026-06-01"}])
    assert s3sitzungen.patch_verknuepfung(fake, idx) == 1
    assert s3sitzungen.load_index(fake)[0]["tops"][0]["vorlage_id"] == "oparla:9"
    # Zweiter Lauf: nichts zu tun, kein Write.
    assert s3sitzungen.patch_verknuepfung(fake, idx) == 0
