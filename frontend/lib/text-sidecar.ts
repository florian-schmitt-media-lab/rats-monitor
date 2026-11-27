// TS-Port der Sidecar-Key-Ableitung aus dem Pipeline-Repo
// (build_fulltext_db._sanitize/_docid_from_url/_text_key und
// build_summaries._vorlage_doc). Muss byte-genau dasselbe liefern wie die
// Python-Seite, die die Sidecars schreibt — jede Abweichung heißt 404 statt
// Volltext. Änderungen dort müssen hier nachgezogen werden (text-sidecar.test.ts
// spiegelt die Python-Testfälle).

// Relativer Import (nicht "@/lib/…"): der Alias ist nur fuer den Typecheck
// verdrahtet, Vitest loest ihn nicht auf (Konvention wie feedback-record.ts).
import { PUBLIC_BASE, type Dokument, type Vorlage } from "./explorer-data";

/** Port von build_fulltext_db._sanitize: key-sichere Normalisierung. */
export function sanitizeKey(name: string): string {
  let s = (name || "").trim().replace(/\//g, "_").replace(/\\/g, "_");
  s = s.replace(/\s+/g, "_");
  s = s.replace(/[^A-Za-z0-9._-]/g, "");
  return s || "vorlage";
}

/**
 * Das Hauptdokument einer Vorlage (Port von build_summaries._vorlage_doc):
 * bevorzugt rolle=='vorlage'; fehlt pdf_view_url in dokumente[], wird es als
 * synthetischer Vorlage-Eintrag vorangestellt; sonst das erste Dokument.
 */
export function mainDocument(v: Vorlage): Dokument | null {
  const docs = dokumenteMitHauptpdf(v);
  return docs.find((d) => d.rolle === "vorlage") ?? docs[0] ?? null;
}

/** Port von build_fulltext_db.dokumente_mit_hauptpdf: das Haupt-PDF vorn. */
function dokumenteMitHauptpdf(v: Vorlage): Dokument[] {
  const docs = [...(v.dokumente ?? [])];
  const pv = v.pdf_view_url;
  if (pv && !docs.some((d) => d.url === pv)) {
    docs.unshift({ rolle: "vorlage", label: "Vorlage", url: pv, reihenfolge: 0 });
  }
  return docs;
}

/** GCS-Key (nicht URL) des Text-Sidecars: <slug>/text/<docid>.txt */
function sidecarTextKey(v: Vorlage, doc: Dokument): string {
  return `${v.slug}/text/${docIdFromUrl(v, doc)}.txt`;
}

/** Öffentliche URL der OCR-Blank-Liste (`ocr_backfill.BLANK_KEYS_KEY`). */
export const OCR_BLANK_URL = `${PUBLIC_BASE}/data/ocr-blank.json`;

/**
 * Ab so vielen leeren OCR-Läufen gilt ein Key als gesichert textlos
 * (Zwilling von build_summaries.OCR_BLANK_BESTAETIGT = ocr_backfill.
 * BLANK_PERMANENT_AFTER). Darunter kann der tägliche Recheck noch Text finden,
 * und eine vorher aus den Anlagen gebaute Zusammenfassung wäre überholt.
 */
export const OCR_BLANK_BESTAETIGT = 2;

/**
 * Die Anlagen, deren Text statt eines Deckblatts in die Zusammenfassung geht —
 * oder [], wenn das Hauptdokument kein belegtes Deckblatt ist.
 *
 * Zwilling von build_summaries._anlagen_text. Beispielhof reicht Anträge als
 * einseitiges Deckblatt ein („Siehe beigefügte Anfrage“), der Inhalt ist die
 * Anlage. Gegriffen wird nur, wenn die OCR das Deckblatt als „blank“ bestätigt
 * hat, und zwar `OCR_BLANK_BESTAETIGT`-mal (`blankZaehler` = `keys` aus
 * data/ocr-blank.json): ein Scan, dessen OCR noch aussteht, hat ebenfalls ein
 * leeres Sidecar.
 */
export function anlagenFuerDeckblatt(
  v: Vorlage,
  blankZaehler: Map<string, number>,
): Dokument[] {
  const haupt = mainDocument(v);
  if (!haupt || (blankZaehler.get(sidecarTextKey(v, haupt)) ?? 0) < OCR_BLANK_BESTAETIGT) {
    return [];
  }
  const hauptKey = sidecarTextKey(v, haupt);
  return dokumenteMitHauptpdf(v).filter((d) => sidecarTextKey(v, d) !== hauptKey);
}

/**
 * Stabile Dokument-Identität für den text_key (Port von
 * build_fulltext_db._docid_from_url): Ordner-pro-Vorlage-URL wird zu
 * <stem>__<datei>; sonst Fallback aus id/vorlagennummer + reihenfolge/label.
 */
export function docIdFromUrl(v: Vorlage, doc: Dokument): string {
  const url = doc.url ?? "";
  const prefix = `${PUBLIC_BASE}/${v.slug ?? ""}/vorlagen/`;
  if (url.startsWith(prefix)) {
    const rest = url.slice(prefix.length).replace(/\.pdf$/i, "");
    return sanitizeKey(rest.replace(/\//g, "__"));
  }
  const rid = sanitizeKey(String(v.id || v.vorlagennummer || "vorlage"));
  const lab = sanitizeKey(String(doc.label || doc.rolle || "")).slice(0, 60);
  const suffix = Number.isInteger(doc.reihenfolge)
    ? String(doc.reihenfolge).padStart(2, "0")
    : "xx";
  return `${rid}__${suffix}_${lab}`.replace(/^_+|_+$/g, "");
}

/** Öffentliche GCS-URL des Text-Sidecars: <base>/<slug>/text/<docid>.txt */
export function sidecarTextUrl(v: Vorlage, doc: Dokument): string {
  return `${PUBLIC_BASE}/${v.slug}/text/${docIdFromUrl(v, doc)}.txt`;
}

/**
 * Öffentliche GCS-URL des Markup-Sidecars: <base>/<slug>/markup/<docid>.txt
 *
 * Dasselbe Dokument wie `sidecarTextUrl`, nur mit erhaltenen Fettungen und
 * Durchstreichungen ([fett]…[/fett], [gestrichen]…[/gestrichen]). Gebraucht für
 * die Zusammenfassung von Änderungsanträgen: ohne die Auszeichnung liest das
 * Modell den gestrichenen Ursprungstext als Forderung mit. Geschrieben von
 * build_markup.py; fehlt die Datei (Bild-Scan, Altbestand), gilt der Klartext.
 */
export function sidecarMarkupUrl(v: Vorlage, doc: Dokument): string {
  return `${PUBLIC_BASE}/${v.slug}/markup/${docIdFromUrl(v, doc)}.txt`;
}

/**
 * Text-Sidecar eines SITZUNGS-PDFs (Einladung, Protokoll) aus seiner
 * öffentlichen URL — Port von `build_sitzungs_summaries._sidecar`, das
 * seinerseits `build_fulltext_db._session_docid` + `_text_key` benutzt.
 *
 * Eigener Namensraum mit dem Präfix `sitzung__`: Sitzungs-PDFs liegen unter
 * `<slug>/sitzungen/…` und stehen nicht in `explorer.json`, ihre Identität darf
 * also nicht mit der einer Vorlage kollidieren.
 *
 * Gibt "" zurück, wenn die URL nicht unterhalb von `<slug>/sitzungen/` liegt —
 * lieber kein Sidecar als eines, das auf ein fremdes Dokument zeigt.
 */
export function sitzungsSidecarTextUrl(slug: string, pdfUrl: string): string {
  const marke = `/${slug}/`;
  const i = (pdfUrl || "").indexOf(marke);
  if (!slug || i < 0) return "";
  const rest = pdfUrl.slice(i + marke.length);
  const prefix = "sitzungen/";
  const kern = (rest.startsWith(prefix) ? rest.slice(prefix.length) : rest)
    .replace(/\.pdf$/i, "");
  const docid = sanitizeKey(`sitzung__${kern.replace(/\//g, "__")}`);
  return `${PUBLIC_BASE}/${slug}/text/${docid}.txt`;
}
