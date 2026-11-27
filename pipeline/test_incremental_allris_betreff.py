"""Test: der Betreff der HTML-RIS-Vorlagen kommt aus dem Detail, nicht aus der Liste.

Hintergrund (06.08.2026): Im Explorer stand bei zwei Landkreis-Vorlagen
"(nichtöffentlich)" als Titel, bei 15 weiteren generische Dokumentlabels wie
"Vorlage der Verwaltung". Ursache: `adapter_allris.list_vorlagen` liest lazy nur
die Tagesordnungszeile (`to010_r`), und dort maskiert ALLRIS den TOP-Text jedes
nichtöffentlichen Tagesordnungspunktes bzw. nennt nur das Dokumentlabel. Der
echte Betreff steht erst auf `vo020_r` (#vobetreff) und kommt im fetch-Ergebnis
zurück — der Merge in `html_vorlagen_incremental` zog ihn aber nicht nach
(vorlagennummer/vorlagenart/dienststelle schon). Beispiel: VO/2026/149-1,
öffentliche Vorlage, die am 17.06.2026 unter TOP "N 10.1" nichtöffentlich
beraten wurde.
"""
import scrape_incremental as SI


class _FakeAdapter:
    """Adapter-Stub in der Form von adapter_allris (Listing lazy, Detail im fetch)."""
    WORKERS = 1

    def __init__(self, listing, detail):
        self._listing, self._detail = listing, detail

    def list_vorlagen(self, session, cfg, start):
        return {"lkos:3983": dict(self._listing)}

    def fetch(self, session, s3, cfg, rec, save_local=False):
        return {"ok": True, "skipped": False, "error": None,
                "pdf_dateiname": "3983/00_vorlage.pdf", "pdf_url": "https://ris/pdf",
                "pdf_doc_id": "165956", "dokument_label": "Vorlage",
                "s3_key": "lkos/vorlagen/3983/00_vorlage.pdf", "s3_url": "gs://b/k",
                "dokumente": [], "beratungen": [], **self._detail}


CFG = {"slug": "lkos", "stadt": "Landkreis Osnabrück"}

LISTING = {                                    # so sieht die to010-Zeile aus
    "slug": "lkos", "stadt": "Landkreis Osnabrück", "source_id": "3983",
    "vorlagennummer": "VO/2026/149-1", "betreff": "(nichtöffentlich)",
    "dienststelle": "Ausschuss für Finanzen und Wirtschaft",
    "vorlagenart": "Sonstige", "_art_raw": "", "freigabedatum": "2026-06-17",
    "detail_url": "https://kis.lkos.de/bi/vo020_r.asp?VOLFDNR=3983",
}


def _run(monkeypatch, detail):
    """Pass ohne Netz/GCS -> (Record im Index, Record im Sidecar)."""
    sidecars = []
    monkeypatch.setattr(SI, "make_session", lambda *a, **k: object())
    monkeypatch.setattr(SI.s3util, "get_client", lambda: object())
    monkeypatch.setattr(SI.s3util, "object_exists", lambda s3, key: None)
    monkeypatch.setattr(SI, "_meta_json", lambda s3, slug, rid, rec: sidecars.append(rec))
    _, _, records = SI.html_vorlagen_incremental(
        CFG, object(), None, "2026-06-01", _FakeAdapter(LISTING, detail))
    assert len(records) == 1 and len(sidecars) == 1
    return records[0], sidecars[0]


def test_betreff_kommt_aus_dem_vorlagendetail(monkeypatch):
    """Kern: der maskierte TOP-Text wird vom echten #vobetreff überschrieben."""
    echt = "Änderungsantrag der SPD/UWG-Gruppe: Rückenwind für das DIL"
    record, sidecar = _run(monkeypatch, {
        "vorlagennummer": "VO/2026/149-1", "betreff": echt,
        "vorlagenart": "Antrag", "_art_raw": "Fraktionsantrag",
        "dienststelle": "Referat A - Assistenz und Kommunikation"})

    assert record["betreff"] == echt
    assert sidecar["betreff"] == echt          # Sidecar ist die Wahrheit für den Index


def test_ohne_detail_betreff_bleibt_der_listing_wert(monkeypatch):
    """Fallback: liefert vo020_r keinen Betreff, ist die Zeileninfo besser als nichts."""
    record, _ = _run(monkeypatch, {"vorlagennummer": "VO/2026/149-1", "betreff": None,
                                   "vorlagenart": None, "dienststelle": None})

    assert record["betreff"] == "(nichtöffentlich)"
    assert record["dienststelle"] == "Ausschuss für Finanzen und Wirtschaft"
