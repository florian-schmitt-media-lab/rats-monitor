"""Tests für den Vollständigkeits-Verifizierer des Archiv-Backfills.

Die Frage, die kein anderes Werkzeug beantwortet: *ist wirklich jedes Dokument,
das die Quelle im Zeitfenster listet, auch im Bucket gelandet?* `build_s3_index
--check` vergleicht Sidecars gegen den Index (beides unsere eigene Ableitung),
`paritaet.py` misst Abdeckungsgrade — beide würden eine Vorlage, die der
Backfill nie angefasst hat, gar nicht vermissen.

Verglichen wird deshalb LISTING gegen BUCKET, nicht gegen `ratsmonitor.db`
(die füllt der Cloud-Lauf nicht — genau der Denkfehler des gelöschten
`verify_last3m.py`) und nicht gegen `explorer.json`
(der ist Ableitung, der Bucket ist die Wahrheit).

Reine Diff-Logik; die Listing- und Bucket-Shells bleiben ungetestet (Konvention).
"""
import fake_gcs
import verify_backfill as V


def _rec(nr, datum="2022-03-04"):
    return {"slug": "oparla", "vorlagennummer": nr, "freigabedatum": datum,
            "betreff": f"Betreff {nr}"}


# ---- Vorlagen ---------------------------------------------------------------
def test_alles_da_meldet_keine_luecke():
    d = V.vorlagen_diff([_rec("VO/2022/1"), _rec("VO/2022/2")],
                        {"VO_2022_1", "VO_2022_2"})
    assert d["gelistet"] == 2 and d["vorhanden"] == 2 and d["fehlt"] == []


def test_eine_nicht_geerntete_vorlage_faellt_auf():
    d = V.vorlagen_diff([_rec("VO/2022/1"), _rec("VO/2022/2")], {"VO_2022_1"})
    assert d["fehlt"] == ["VO/2022/2"]
    assert d["vorhanden"] == 1


def test_der_stem_wird_genauso_abgeleitet_wie_beim_ernten():
    """Wenn Verifizierer und Erntepfad den Key verschieden bilden, meldet der
    Verifizierer Phantom-Lücken (oder — schlimmer — übersieht echte)."""
    import s3util
    from scrape_vorlagen import sanitize
    rec = _rec("VO/2022/118-1")
    ernte_key = s3util.doc_key("oparla", sanitize(rec["vorlagennummer"]), 0, "vorlage")
    assert ernte_key == f"oparla/vorlagen/{V.vorlage_stem(rec)}/00_vorlage.pdf"


def test_vorlagen_ohne_nummer_zaehlen_nicht_mit():
    """Der Erntepfad verwirft sie selbst (scrape_incremental filtert auf
    `vorlagennummer`) — als Lücke gemeldet wären sie ein Dauer-Fehlalarm."""
    d = V.vorlagen_diff([_rec("VO/2022/1"), _rec(None)], {"VO_2022_1"})
    assert d["gelistet"] == 1 and d["fehlt"] == []


# ---- Sitzungsdokumente ------------------------------------------------------
def _sitzung(sid, *doks):
    return {"source_id": sid, "sitzungsdatum": "2022-05-05", "gremium": "Rat",
            "dokumente": [{"doktyp": dt, "quelle_doc_id": did} for dt, did in doks]}


def test_fehlendes_sitzungsdokument_faellt_auf():
    d = V.sitzungs_diff("oparla",
                        [_sitzung("777", ("protokoll", "a1"), ("protokollauszug", "a2"))],
                        {"oparla/sitzungen/777/protokoll_a1.pdf"})
    assert d["gelistet"] == 2 and d["vorhanden"] == 1
    assert d["fehlt"] == ["oparla/sitzungen/777/protokollauszug_a2.pdf"]


def test_ein_dokument_ohne_id_zaehlt_nicht_mit():
    d = V.sitzungs_diff("oparla", [_sitzung("777", ("protokoll", None))], set())
    assert d["gelistet"] == 0 and d["fehlt"] == []


# ---- Bucket-Shells gegen den Fake ------------------------------------------
def test_bucket_stems_sieht_beide_layouts():
    """Alt-Layout (<stem>.pdf) und Ordner-pro-Vorlage liegen im echten Bucket
    nebeneinander — ein Key-Vergleich meldete hier ~229 Fehlalarme."""
    b = fake_gcs.FakeBucket({
        "oparla/vorlagen/VO_2015_1.pdf": b"x",
        "oparla/vorlagen/VO_2022_2/00_vorlage.pdf": b"x",
        "oparla/vorlagen/VO_2022_2/01_anlage.pdf": b"x",
        "oparla/meta/VO_2022_2.json": b"{}",
    })
    assert V.bucket_stems(b, "oparla") == {"VO_2015_1", "VO_2022_2"}
