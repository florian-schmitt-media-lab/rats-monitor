"""Tests für den Document-AI-OCR-Wrapper (docai_ocr.py).

Verhalten, nicht Implementierung: die reine Kernfunktion `ocr_pdf` wird mit einem
Fake-Client (kein Netz, kein echtes Document AI) über ihre öffentliche
Schnittstelle geprüft — Textrückgabe, RawDocument-Aufbau, Seitenbegrenzung bei
langen PDFs, Leerinput. `page_count` wird auf sein "wirft nie"-Verhalten geprüft.
"""
import docai_ocr


# --- Fake-Client (ersetzt DocumentProcessorServiceClient) ------------------

class _FakeDoc:
    def __init__(self, text):
        self.text = text


class _FakeResult:
    def __init__(self, text):
        self.document = _FakeDoc(text)


class FakeClient:
    """Fake-Client mit Antwort pro Aufruf.

    `text` = eine Antwort für alle Aufrufe; `texts` = eine Antwort je Aufruf
    (für die 15er-Chunks langer Scans, Reihenfolge prüfbar über `requests`).
    """

    def __init__(self, text="Erkannter Text", texts=None):
        self.text = text
        self.texts = texts
        self.last_request = None
        self.requests = []
        self.calls = 0

    def process_document(self, request):
        idx = self.calls
        self.calls += 1
        self.last_request = request
        self.requests.append(request)
        if self.texts is not None:
            return _FakeResult(self.texts[idx])
        return _FakeResult(self.text)


def _selector_pages(request):
    """Seitenliste des IndividualPageSelector eines Requests (leer = kein Selector)."""
    return list(request.process_options.individual_page_selector.pages)


# --- ocr_pdf ---------------------------------------------------------------

def test_ocr_pdf_gibt_erkannten_text_zurueck():
    client = FakeClient("Hallo Welt aus dem Scan")
    out = docai_ocr.ocr_pdf(b"%PDF-1.4 fake", client, "proc/name", pages=1)
    assert out == "Hallo Welt aus dem Scan"
    assert client.calls == 1


def test_ocr_pdf_sendet_pdf_als_raw_document():
    client = FakeClient()
    pdf = b"%PDF-1.4 bytes here"
    docai_ocr.ocr_pdf(pdf, client, "proc/name", pages=1)
    req = client.last_request
    assert req.name == "proc/name"
    assert req.raw_document.content == pdf
    assert req.raw_document.mime_type == "application/pdf"


def test_ocr_pdf_fordert_nur_den_text_an():
    """Ohne Feldmaske schickt Document AI Seitenbilder und Layout mit. Bei den
    großen Karten und Lageplänen sprengte das mit mehreren Workern den
    2-GiB-Job (signal 9). Gebraucht wird nur der Text."""
    client = FakeClient()
    docai_ocr.ocr_pdf(b"%PDF-1.4", client, "proc/name", pages=1)
    assert list(client.last_request.field_mask.paths) == ["text"]
    lang = FakeClient(texts=["a", "b"])
    docai_ocr.ocr_pdf(b"%PDF-1.4", lang, "proc/name", pages=20)
    assert all(list(r.field_mask.paths) == ["text"] for r in lang.requests)


def test_ocr_pdf_leerer_input_ruft_nicht_auf():
    client = FakeClient()
    assert docai_ocr.ocr_pdf(b"", client, "proc/name") == ""
    assert client.calls == 0


def test_ocr_pdf_begrenzt_seiten_bei_langem_pdf():
    # Deckel max_pages=15 -> genau ein Chunk über die ersten 15 Seiten, Rest
    # des 40-Seiters wird nicht erkannt.
    client = FakeClient()
    docai_ocr.ocr_pdf(b"%PDF long", client, "proc/name", pages=40, max_pages=15)
    assert client.calls == 1
    assert _selector_pages(client.last_request) == list(range(1, 16))


def test_ocr_pdf_deckelt_riesen_pdf_auf_max_pages():
    # 200 Seiten, Default-Deckel 60 -> genau 4 Chunks à 15, nichts darüber.
    client = FakeClient()
    docai_ocr.ocr_pdf(b"%PDF riesig", client, "proc/name", pages=200)
    assert client.calls == 4
    seiten = [p for r in client.requests for p in _selector_pages(r)]
    assert seiten == list(range(1, 61))


def test_ocr_pdf_ohne_seitenbegrenzung_bei_kurzem_pdf():
    client = FakeClient()
    docai_ocr.ocr_pdf(b"%PDF short", client, "proc/name", pages=3, max_pages=15)
    # Kein Page-Selector gesetzt -> Default-ProcessOptions mit leerer Seitenliste.
    assert client.calls == 1
    assert _selector_pages(client.last_request) == []


def test_ocr_pdf_15_seiten_bleibt_ein_call_ohne_selector():
    # Häufigster Fall: alles, was in einen API-Aufruf passt, geht unverändert durch.
    client = FakeClient()
    docai_ocr.ocr_pdf(b"%PDF 15", client, "proc/name", pages=15)
    assert client.calls == 1
    assert _selector_pages(client.last_request) == []


def test_ocr_pdf_unbekannte_seitenzahl_bleibt_ein_call_ohne_selector():
    # page_count == 0 (kaputtes/verschlüsseltes PDF) -> ein Versuch, kein Selector.
    client = FakeClient()
    docai_ocr.ocr_pdf(b"%PDF ohne seitenzahl", client, "proc/name", pages=0)
    assert client.calls == 1
    assert _selector_pages(client.last_request) == []


def test_ocr_pdf_leerer_chunk_bricht_den_rest_nicht_ab():
    # Mittlerer Block liefert nichts (z.B. reine Bildseite) -> die anderen Blöcke
    # landen trotzdem im Text, ohne Doppel-Trenner.
    client = FakeClient(texts=["Anfang", "", "Ende", "Schluss"])
    out = docai_ocr.ocr_pdf(b"%PDF 54", client, "proc/name", pages=54)
    assert client.calls == 4
    assert out == "Anfang\nEnde\nSchluss"


def test_ocr_pdf_54_seiten_ergeben_vier_calls_in_reihenfolge():
    # Größter real gemessener Scan: 54 Seiten -> 15/15/15/9.
    client = FakeClient(texts=["a", "b", "c", "d"])
    out = docai_ocr.ocr_pdf(b"%PDF 54", client, "proc/name", pages=54)
    assert [len(_selector_pages(r)) for r in client.requests] == [15, 15, 15, 9]
    assert out == "a\nb\nc\nd"


def test_ocr_pdf_langes_pdf_wird_in_15er_chunks_erkannt_und_zusammengefuegt():
    # 30 Seiten -> zwei Calls (Seiten 1-15 / 16-30), Texte in Reihenfolge verbunden.
    client = FakeClient(texts=["Teil eins", "Teil zwei"])
    out = docai_ocr.ocr_pdf(b"%PDF long", client, "proc/name", pages=30)
    assert client.calls == 2
    assert _selector_pages(client.requests[0]) == list(range(1, 16))
    assert _selector_pages(client.requests[1]) == list(range(16, 31))
    assert out == "Teil eins\nTeil zwei"


def test_ocr_pdf_none_text_wird_leerer_string():
    client = FakeClient(text=None)
    assert docai_ocr.ocr_pdf(b"%PDF", client, "proc/name", pages=1) == ""


# --- page_chunks -----------------------------------------------------------
# Die synchrone Document-AI-API nimmt max. 15 Seiten pro Aufruf. Für längere
# Scans zerlegt page_chunks den Seitenbereich in 15er-Blöcke, gedeckelt auf
# max_pages.

def test_page_chunks_zerlegt_16_seiten_in_zwei_bloecke():
    assert docai_ocr.page_chunks(16) == [list(range(1, 16)), [16]]


def test_page_chunks_genau_15_seiten_ist_ein_block():
    assert docai_ocr.page_chunks(15) == [list(range(1, 16))]


def test_page_chunks_30_seiten_sind_zwei_volle_bloecke():
    assert docai_ocr.page_chunks(30) == [list(range(1, 16)), list(range(16, 31))]


def test_page_chunks_54_seiten_letzter_block_ist_teilblock():
    chunks = docai_ocr.page_chunks(54)
    assert [len(c) for c in chunks] == [15, 15, 15, 9]
    assert chunks[-1] == list(range(46, 55))


def test_page_chunks_60_seiten_sind_vier_volle_bloecke():
    chunks = docai_ocr.page_chunks(60)
    assert [len(c) for c in chunks] == [15, 15, 15, 15]
    assert chunks[-1][-1] == 60


def test_page_chunks_deckelt_bei_max_pages():
    # 61 und 200 Seiten liefern beide genau die ersten 60 Seiten in 4 Blöcken.
    for n in (61, 200):
        chunks = docai_ocr.page_chunks(n)
        assert [len(c) for c in chunks] == [15, 15, 15, 15]
        assert chunks[-1][-1] == 60


def test_page_chunks_luecken_und_ueberschneidungen_gibt_es_nicht():
    flat = [p for c in docai_ocr.page_chunks(54) for p in c]
    assert flat == list(range(1, 55))


def test_page_chunks_ohne_seiten_ist_leer():
    assert docai_ocr.page_chunks(0) == []
    assert docai_ocr.page_chunks(None) == []


# --- page_count (wirft nie) ------------------------------------------------

def test_page_count_leer_ist_null():
    assert docai_ocr.page_count(b"") == 0
    assert docai_ocr.page_count(None) == 0


def test_page_count_muell_wirft_nicht():
    assert docai_ocr.page_count(b"kein pdf, nur muell") == 0
