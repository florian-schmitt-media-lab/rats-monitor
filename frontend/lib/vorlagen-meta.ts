// Vorlagenart und Freigabedatum zu Treffern der Volltextsuche — die reine
// Logik hinter app/api/vorlagen-meta/route.ts.
//
// WARUM eine Route. Ein Treffer des Such-Service trägt für Vorlagen weder die
// Art noch ein Datum: die FTS-Tabelle hat diese Spalten nicht (docs: id,
// doc_id, slug, stadt, vorlagennummer, betreff, rolle, label, body,
// detail_url, pdf_view_url, gremium, sitzungsdatum, sitzung_id). Der Explorer
// braucht die Route nicht, er hat den Index ohnehin im Speicher; das
// Personen-Dossier hat ihn bewusst nicht (die großen Indexe bleiben auf dem
// Server) und fragt deshalb nach genau seinen Treffern. Muster: personen-stamm.
//
// WARUM die URL als Schlüssel und nicht vorlageKey(slug, vorlagennummer).
// build_fulltext_db._iter_docs baut die FTS-Zeilen aus exakt den URLs, die in
// explorer.json als `pdf_view_url` bzw. `dokumente[].url` stehen, und schreibt
// sie unverändert nach `pdf_view_url` (build_fulltext_db._row). Die URL ist
// damit byte-gleich auf beiden Seiten, je Dokument eindeutig und immun gegen
// Vorlagen ohne Vorlagennummer — in Probewalde (regisafe) trägt KEINE
// Vorlage eine Nummer, dort fielen unter vorlageKey alle auf „probewalde|"
// zusammen.

import type { HitZusatz } from "./treffer-gruppen";

/**
 * Obergrenze der Schlüssel je Anfrage. Das Dossier sucht mit LIMIT = 100 und
 * fragt höchstens für diese Treffer nach; der Puffer deckt Anlagen-Treffer mit
 * ab, die zur selben Vorlage gehören.
 */
export const MAX_URLS = 200;

/** Die Felder, die der Join aus dem Index braucht (schmal statt `Vorlage`). */
export type IndexVorlage = {
  vorlagenart: string | null;
  freigabedatum: string | null;
  pdf_view_url: string | null;
  dokumente?: { url: string | null }[];
};

export type MetaKarte = Record<string, HitZusatz>;

/**
 * Den Request-Body in eine saubere URL-Liste überführen.
 *
 * Zu viele URLs sind ein Fehler und werden zurückgewiesen, nicht still
 * gekürzt: der Client baut die Liste selbst, eine halbe Antwort ohne Hinweis
 * hieße für ihn „diese Treffer haben eben keine Art".
 */
export function urlsAusBody(body: unknown): { urls: string[] } | { fehler: string } {
  if (!body || typeof body !== "object" || Array.isArray(body)) {
    return { fehler: "urls: Liste von PDF-URLs erwartet" };
  }
  const roh = (body as { urls?: unknown }).urls;
  if (!Array.isArray(roh)) return { fehler: "urls: Liste von PDF-URLs erwartet" };

  const gesehen = new Set<string>();
  for (const u of roh) {
    if (typeof u !== "string") continue;
    const t = u.trim();
    if (t) gesehen.add(t);
  }
  if (gesehen.size > MAX_URLS) {
    return { fehler: `urls: höchstens ${MAX_URLS} je Anfrage` };
  }
  return { urls: [...gesehen] };
}

// Marker für „diese URL steht an mehr als einer Vorlage mit abweichenden
// Angaben". Bei Mehrdeutigkeit lieber kein Treffer als der falsche: eine
// falsche Zuordnung sieht richtig aus, eine fehlende sieht man.
const MEHRDEUTIG = Symbol("mehrdeutig");

function gleich(a: HitZusatz, b: HitZusatz): boolean {
  return a.vorlagenart === b.vorlagenart && a.freigabedatum === b.freigabedatum;
}

/**
 * URL → Vorlagenart + Freigabedatum, für die angefragten URLs.
 *
 * Eine Anlage erbt Art und Datum ihrer Vorlage — die Volltextsuche trifft auf
 * Dokumentebene, die Angabe hängt aber am Vorgang. Unbekannte URLs bleiben
 * WEG (der Client deutet Fehlen als „nicht ermittelt"); dass der Index keine
 * Art führt, kommt dagegen als `vorlagenart: null` zurück. Das sind zwei
 * verschiedene Aussagen.
 */
export function metaAusIndex(
  index: readonly IndexVorlage[],
  urls: readonly string[]
): MetaKarte {
  if (urls.length === 0) return {};
  const gesucht = new Set(urls);

  const treffer = new Map<string, HitZusatz | typeof MEHRDEUTIG>();
  const merke = (url: string | null | undefined, meta: HitZusatz) => {
    if (!url || !gesucht.has(url)) return;
    const bisher = treffer.get(url);
    if (bisher === undefined) treffer.set(url, meta);
    else if (bisher !== MEHRDEUTIG && !gleich(bisher, meta)) treffer.set(url, MEHRDEUTIG);
  };

  for (const v of index) {
    const meta: HitZusatz = {
      vorlagenart: v.vorlagenart,
      freigabedatum: v.freigabedatum,
    };
    merke(v.pdf_view_url, meta);
    for (const d of v.dokumente ?? []) merke(d.url, meta);
  }

  const out: MetaKarte = {};
  for (const [url, meta] of treffer) {
    if (meta !== MEHRDEUTIG) out[url] = meta;
  }
  return out;
}
