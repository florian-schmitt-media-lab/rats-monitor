"""Ist die Vorlage nur ein Deckblatt, steht der Inhalt in der Anlage.

Manche Portale reichen Anträge und Anfragen als einseitiges Deckblatt ein
(„Anfragetext. Siehe beigefügte Anfrage."); der eigentliche Antrag ist die
Anlage. Das Deckblatt hat unter 200 Zeichen, gilt damit als unbrauchbar, geht
durch die OCR und kommt als „blank" zurück (`data/ocr-blank.json`). Ohne
Rückfall bliebe eine solche Vorlage für immer ohne Zusammenfassung.

Der Rückfall auf die Anlagen greift NUR mit diesem OCR-Beleg. Ein echter
Bild-Scan, dessen OCR noch aussteht, bleibt übersprungen: aus Plänen und
Gutachten der Anlagen entstünde sonst eine falsche Zusammenfassung, die nach
der OCR nie mehr erneuert würde.
"""
import json

import build_summaries as bs
from test_build_summaries import _FakeS3

BASE = "https://storage.googleapis.com/example-ratsmonitor-data/probeheim/vorlagen/4711/"


def _rec():
    return {"id": "probeheim:4711", "slug": "probeheim", "vorlagenart": "Antrag",
            "betreff": "Antrag zur Wohnungsbaugesellschaft",
            "freigabedatum": "2026-08-20", "pdf_view_url": BASE + "00_vorlage.pdf",
            "dokumente": [
                {"rolle": "vorlage", "label": "Vorlage", "url": BASE + "00_vorlage.pdf",
                 "reihenfolge": 0},
                {"rolle": "anlage", "label": "Anfrage", "url": BASE + "01_Anfrage.pdf",
                 "reihenfolge": 1},
                {"rolle": "anlage", "label": "Antwort der Verwaltung",
                 "url": BASE + "02_Antwort_der_Verwaltung.pdf", "reihenfolge": 2},
            ]}


def _run(objects):
    s3 = _FakeS3(objects)
    calls = []

    def generate(text, prompt=None, kontext=None, **_):
        calls.append(text)
        return "Die Mehrheitsgruppe fordert Auskunft zur **Wohnungsbaugesellschaft**."

    stats = bs.run(s3=s3, records=[_rec()], sitzungen=[], generate=generate,
                   now="2026-09-23T10:00:00+00:00", log=lambda *a, **k: None)
    return stats, calls


BLANK = {"data/ocr-blank.json": json.dumps(
    {"keys": {"probeheim/text/4711__00_vorlage.txt": 2}, "last_recheck": None})}
SIDECARS = {
    "probeheim/text/4711__00_vorlage.txt": b"",
    "probeheim/text/4711__01_Anfrage.txt": "Wie steht es um die Gesellschaft?".encode(),
    "probeheim/text/4711__02_Antwort_der_Verwaltung.txt": "Die Verwaltung antwortet.".encode(),
}


def test_ein_von_der_ocr_bestaetigtes_deckblatt_nimmt_den_text_der_anlagen():
    stats, calls = _run({**SIDECARS, **BLANK})
    assert stats["generated"] == 1
    assert "Wie steht es um die Gesellschaft?" in calls[0]
    assert "Die Verwaltung antwortet." in calls[0]
    # Reihenfolge der Anlagen bleibt erhalten.
    assert calls[0].index("Wie steht") < calls[0].index("Die Verwaltung")


def test_ohne_ocr_beleg_wartet_die_vorlage_weiter():
    # Leeres Sidecar ohne Eintrag in ocr-blank.json = Bild-Scan, OCR steht aus.
    stats, calls = _run(dict(SIDECARS))
    assert stats["skipped_no_text"] == 1
    assert calls == []


def test_ein_voller_haupttext_bleibt_der_input():
    objects = {**SIDECARS, **BLANK,
               "probeheim/text/4711__00_vorlage.txt": "Der ganze Antragstext.".encode()}
    stats, calls = _run(objects)
    assert calls == ["Der ganze Antragstext."]


def test_ein_erst_einmal_leerer_ocr_befund_reicht_nicht():
    # Die Blank-Liste heilt sich selbst: ein Key gilt erst nach
    # BLANK_PERMANENT_AFTER leeren Läufen als gesichert, davor kann der tägliche
    # Recheck doch noch Text finden. Eine vorher aus den Anlagen gebaute
    # Zusammenfassung würde danach nie erneuert.
    einmal = {"data/ocr-blank.json": json.dumps(
        {"keys": {"probeheim/text/4711__00_vorlage.txt": 1}, "last_recheck": None})}
    stats, calls = _run({**SIDECARS, **einmal})
    assert stats["skipped_no_text"] == 1
    assert calls == []


def test_die_schwelle_ist_die_der_ocr():
    import ocr_backfill
    assert bs.OCR_BLANK_BESTAETIGT == ocr_backfill.BLANK_PERMANENT_AFTER


def test_der_eintrag_nennt_die_anlagen_als_quelle():
    s3 = _FakeS3({**SIDECARS, **BLANK})
    bs.run(s3=s3, records=[_rec()], sitzungen=[],
           generate=lambda *a, **k: "Die Gruppe fragt nach der **Gesellschaft**.",
           now="2026-09-23T10:00:00+00:00", log=lambda *a, **k: None)
    eintrag = json.loads(s3.objects["data/summaries.json"].decode())["probeheim:4711"]
    assert eintrag["text_quelle"] == "anlagen"
