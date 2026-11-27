"""Document AI (Enterprise Document OCR) für textlose Bild-Scan-PDFs.

Wandelt ein Scan-PDF ohne Textebene in Text. Die reine Kernfunktion
`ocr_pdf(pdf_bytes, client, processor_name, ...)` ist client-injizierbar -> in
Tests mit einem Fake-Client ohne Netz prüfbar (gleiche Idee wie gate/pdftext).
`get_processor()` baut Client + Processor-Pfad aus der Umgebung (DOCAI_LOCATION,
DOCAI_PROCESSOR_ID, GCP_PROJECT + Service-Account aus GCP_SA_KEY via s3util).

Nur die ersten `max_pages` Seiten werden erkannt — deckungsgleich mit
pdftext.DEFAULT_MAXPAGES (60), damit ein Scan im Volltext genauso weit reicht wie
ein Text-PDF. Die synchrone Document-AI-API nimmt aber hart nur 15 Seiten pro
Aufruf, deshalb zerlegt `page_chunks` längere Scans in 15er-Blöcke, die `ocr_pdf`
nacheinander abarbeitet und in Seitenreihenfolge zusammenfügt.
"""
import io

MAX_PAGES = 60
# Hartes Limit der synchronen Document-AI-API: 15 Seiten pro Aufruf. Längere
# Scans werden in 15er-Blöcken nacheinander erkannt und zusammengefügt.
CHUNK_PAGES = 15

# Regionaler Endpoint (eu -> eu-documentai.googleapis.com). Aus DOCAI_LOCATION.
DEFAULT_LOCATION = "eu"


def page_count(pdf_bytes: bytes) -> int:
    """Seitenzahl eines PDFs. 0 bei leer/Fehler (wirft nie).

    Bevorzugt PyMuPDF (schnell, hängt nicht bei Riesen-PDFs); fehlt es, Fallback
    auf pdfminer.six (ohnehin Projekt-Dependency).
    """
    if not pdf_bytes:
        return 0
    try:
        import fitz
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            return doc.page_count
    except ImportError:
        pass  # kein PyMuPDF -> pdfminer-Fallback
    except Exception:  # noqa: BLE001 - kaputtes/verschlüsseltes PDF -> 0, nicht crashen
        return 0
    try:
        from pdfminer.pdfpage import PDFPage
        return sum(1 for _ in PDFPage.get_pages(io.BytesIO(pdf_bytes)))
    except Exception:  # noqa: BLE001
        return 0


def page_chunks(n_pages: int, max_pages: int = MAX_PAGES, chunk: int = CHUNK_PAGES) -> list:
    """Seitenbereiche für die Einzel-Calls: Listen 1-basierter Seitennummern.

    Deckelt auf `max_pages` und zerlegt in Blöcke à `chunk` (API-Limit der
    synchronen Document-AI-Schnittstelle). Rein und ohne Netz -> unit-getestet.
    """
    if not n_pages or n_pages <= 0:
        return []
    last = min(n_pages, max_pages)
    return [list(range(s, min(s + chunk, last + 1))) for s in range(1, last + 1, chunk)]


def ocr_pdf(pdf_bytes, client, processor_name, *, pages=None, max_pages=MAX_PAGES) -> str:
    """OCR-Text der ersten `max_pages` Seiten eines Scan-PDFs.

    client/processor_name sind injiziert (Testbarkeit). `pages` (vorbekannte
    Seitenzahl) spart ein zweites Parsen; fehlt sie, wird sie ermittelt.

    Kurze PDFs (bis CHUNK_PAGES Seiten) gehen in EINEM Aufruf ohne Page-Selector
    durch — der Regelfall. Längere werden in 15er-Blöcken erkannt (hartes Limit
    der synchronen API) und die Teiltexte in Seitenreihenfolge mit "\\n" verbunden;
    ein Block ohne Text fällt dabei weg, bricht den Rest aber nicht ab. Gibt den
    Rohtext zurück ("" bei leerem Input); Normalisierung übernimmt der Aufrufer
    (pdftext.normalize_text).
    """
    if not pdf_bytes:
        return ""
    from google.cloud import documentai
    from google.protobuf import field_mask_pb2

    n = pages if pages is not None else page_count(pdf_bytes)
    raw = documentai.RawDocument(content=pdf_bytes, mime_type="application/pdf")

    def _call(chunk=None):
        # Nur den Text anfordern: ohne Feldmaske kommen Seitenbilder und Layout
        # mit, und die großen Karten-Scans sprengten damit den Job (signal 9).
        kwargs = {"name": processor_name, "raw_document": raw,
                  "field_mask": field_mask_pb2.FieldMask(paths=["text"])}
        if chunk:
            selector = documentai.ProcessOptions.IndividualPageSelector(pages=chunk)
            kwargs["process_options"] = documentai.ProcessOptions(
                individual_page_selector=selector
            )
        result = client.process_document(request=documentai.ProcessRequest(**kwargs))
        return result.document.text or ""

    # Unbekannte Seitenzahl (0) oder kurzes PDF -> ein Aufruf, kein Selector.
    if not n or n <= min(CHUNK_PAGES, max_pages):
        return _call()
    parts = [_call(chunk) for chunk in page_chunks(n, max_pages)]
    return "\n".join(p for p in parts if p)


def get_processor(env=None):
    """(client, processor_name) aus der Umgebung.

    Nutzt die App-Service-Account-Credentials (GCP_SA_KEY via s3util._credentials;
    auf Cloud Run ohne Key -> ADC der Job-Identität) und den regionalen Endpoint.
    Wirft, wenn DOCAI_PROCESSOR_ID/GCP_PROJECT fehlen (OCR ist opt-in).
    """
    import s3util
    from google.cloud import documentai
    from google.api_core.client_options import ClientOptions

    e = env if env is not None else s3util._ENV
    location = e.get("DOCAI_LOCATION") or DEFAULT_LOCATION
    procid = e.get("DOCAI_PROCESSOR_ID")
    project = e.get("GCP_PROJECT") or e.get("GOOGLE_CLOUD_PROJECT")
    if not procid or not project:
        raise RuntimeError(
            "Document AI OCR: DOCAI_PROCESSOR_ID und GCP_PROJECT müssen gesetzt sein."
        )
    creds = s3util._credentials()  # None auf Cloud Run -> ADC
    opts = ClientOptions(api_endpoint=f"{location}-documentai.googleapis.com")
    client = documentai.DocumentProcessorServiceClient(
        credentials=creds, client_options=opts
    )
    name = client.processor_path(project, location, procid)
    return client, name
