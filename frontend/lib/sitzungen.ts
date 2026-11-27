// Reine, mit Vitest getestete Helfer fuer den Sitzungs-Index (data/sitzungen.json,
// geschrieben von s3sitzungen.py im Pipeline-Repo). Kein React, kein fetch —
// das Laden macht lib/sitzungen-data.ts (Schwester-Muster zu gremien/gremien-data).

import type { Hit } from "./fulltext-search";

// Ein Dokument einer Sitzung, wie es im Index liegt (Roh-Schema aus
// s3sitzungen._docs_for_index: doktyp/label/status/freigabedatum/url).
export type SitzungsDokumentRaw = {
  doktyp: string | null;
  label: string | null;
  status: string | null;
  freigabedatum: string | null;
  url: string | null;
};

/**
 * Ein Tagesordnungspunkt (s3sitzungen._top_for_index).
 *
 * `reihenfolge` ist die 0-basierte Position im Quell-Listing und die einzige
 * verlässliche Sortierung — Nummern-Strings sortieren nicht. `oeffentlich` ist
 * `null`, wo die Quelle nichts hergibt (regisafe kennzeichnet gar nicht).
 * `vorlage_id` setzt der Verknüpfer im Kalender-Job, sonst `null`.
 */
export type SitzungsTop = {
  nummer: string | null;
  betreff: string | null;
  oeffentlich: boolean | null;
  reihenfolge: number;
  vorlage_source_id: string | null;
  vorlagennummer: string | null;
  vorlage_id: string | null;
  beschlussart: string | null;
  bemerkung: string | null;
};

// Eine Sitzung, wie sie im aggregierten Index (data/sitzungen.json) liegt
// (s3sitzungen.to_index_record). kommune/source_id/dokumente optional, damit
// Alt-Daten ohne diese Felder nicht am Typ scheitern.
export type Sitzung = {
  id: string;
  slug: string | null;
  stadt: string | null;
  kommune?: string | null;
  source_id?: string | number | null;
  gremium: string | null;
  sitzungsdatum: string | null;
  /**
   * Anfangszeit als "HH:MM" (24 h) — oder gar nicht da.
   *
   * Beides kommt aus dem Kalender-LISTING der Quelle und ist deshalb optional:
   * eine Sitzung, die nur ueber den stuendlichen Dokumenten-Lauf in den Index
   * kam, hat keins von beidem. `s3sitzungen.norm_uhrzeit` verwirft dabei
   * "00:00" — der Platzhalter von Quellen ohne gepflegte Anfangszeit.
   */
  uhrzeit?: string | null;
  /** Sitzungsort, einzeilig ("Ratssaal, Markt 22, 49324 Melle"). */
  ort?: string | null;
  oeffentlich: number | null;
  detail_url: string | null;
  dokumente?: SitzungsDokumentRaw[];
  /**
   * Die Tagesordnung. FEHLT, wenn nie nachgesehen wurde (vergangene Sitzung,
   * nur Dokumente erfasst); LEER, wenn nachgesehen und nichts gefunden. Beides
   * führt auf der Sitzungsseite zum ehrlichen Leerzustand, aber der Unterschied
   * steuert den feld-erhaltenden Merge in s3sitzungen.
   */
  tops?: SitzungsTop[];
  /** ISO-Datum des Laufs, der `tops` zuletzt ersetzt hat. */
  tops_stand?: string | null;
};

// Ein Sitzungs-Dokument, flach ausgerollt (ein Eintrag je Dokument) fuer die
// Browse-Ansicht. slug/stadt/kommune machen den Typ strukturell kompatibel zu
// FacetInput aus lib/filter-sort.ts -> stadtFacet/memberFacet direkt anwendbar.
export type SitzungsDokFlat = {
  key: string;
  sitzungId: string;
  slug: string | null;
  stadt: string | null;
  kommune: string | null;
  gremium: string | null;
  sitzungsdatum: string | null;
  /**
   * Freigabedatum DES DOKUMENTS, nicht der Sitzung — bei spät veröffentlichten
   * Protokollen liegen die Wochen auseinander. Nicht jede RIS-Familie liefert
   * es (ALLRIS classic und regisafe kennen kein Freigabedatum an Sitzungs-
   * dokumenten, s. ../CLAUDE.md), deshalb oft null.
   */
  freigabedatum: string | null;
  detailUrl: string | null;
  doktyp: string | null;
  bucket: string;
  label: string | null;
  url: string;
};

// Feste Anzeige-Reihenfolge der Doktyp-Filter-Pillen.
export const DOKTYP_BUCKETS = [
  "protokoll",
  "protokollauszug",
  "beschlussuebersicht",
  "tagesordnung",
  "einladung",
  "sonstige",
] as const;

// Die EINE kanonische Doktyp-Label-Map (ersetzt die lokale Kopie in
// explorer-client.tsx). Deckt alle DOKTYP_BUCKETS ab.
export const DOKTYP_LABEL: Record<string, string> = {
  protokoll: "Protokoll",
  protokollauszug: "Protokollauszug",
  beschlussuebersicht: "Beschlussübersicht",
  tagesordnung: "Tagesordnung",
  einladung: "Einladung",
  sonstige: "Sonstige",
};

// Die fuenf journalistisch relevanten Doktypen; alles andere (anlage, unbekannt,
// fehlend) faellt in den Sammel-Bucket "sonstige". Der Protokollauszug steht
// bewusst NEBEN dem Protokoll und nicht darin: er deckt EINEN Tagesordnungs-
// punkt ab und erscheint Wochen vor der Niederschrift — in einen Topf geworfen
// liesse sich nicht mehr filtern, welche Sitzung schon protokolliert ist.
const KNOWN_DOKTYPEN = new Set([
  "protokoll",
  "protokollauszug",
  "beschlussuebersicht",
  "tagesordnung",
  "einladung",
]);

// Doktyp -> Anzeige-Bucket (Filter-Pille).
export function doktypBucket(doktyp: string | null | undefined): string {
  return doktyp && KNOWN_DOKTYPEN.has(doktyp) ? doktyp : "sonstige";
}

// Was ein Protokollauszug ZUSAETZLICH zum Gremium sagen muss.
//
// Im Browse-Modus des Explorers steht jedes Sitzungsdokument als eigene Karte,
// und der Titel ist das Gremium. Bei Protokollauszuegen stehen dadurch fuenf
// bis siebzig Karten derselben Sitzung untereinander, alle mit demselben Titel
// und demselben Doktyp-Badge. Erst der TOP macht sie unterscheidbar — und der
// steht im Label ("Auszug Protokoll TOP 5.2.1", "TOP 2.1 · Kinderbibliothek").
// Fuer die anderen Doktypen ist das Label redundant (das Badge sagt schon
// "Niederschrift"), deshalb gibt es hier nur fuer den Auszug etwas zurueck.
export function auszugZusatz(
  rolle: string | null | undefined,
  label: string | null | undefined,
): string | null {
  return rolle === "protokollauszug" && label ? label : null;
}

// Rollt die Sitzungen zu einer flachen Dokument-Liste aus (ein Eintrag je
// Dokument). Dokumente ohne url werden uebersprungen (nichts zu verlinken).
// key = url; listet das RIS dasselbe PDF doppelt (URL-Dublette innerhalb der
// Sitzung), greift der Fallback-Key `${sitzungId}__${bucket}__${index}` (Index
// in der dokumente-Liste), damit die Keys eindeutig bleiben (React-Keys etc.).
export function flattenSitzungsDokumente(sitzungen: Sitzung[]): SitzungsDokFlat[] {
  const out: SitzungsDokFlat[] = [];
  for (const s of sitzungen) {
    const seen = new Set<string>();
    for (const [index, d] of (s.dokumente ?? []).entries()) {
      if (!d.url) continue;
      const bucket = doktypBucket(d.doktyp);
      const key = seen.has(d.url) ? `${s.id}__${bucket}__${index}` : d.url;
      seen.add(d.url);
      out.push({
        key,
        sitzungId: s.id,
        slug: s.slug ?? null,
        stadt: s.stadt ?? null,
        // s3sitzungen.py schreibt kommune eh mit stadt-Fallback; hier nochmal
        // robust gegen Alt-Daten, in denen das Feld noch fehlt.
        kommune: s.kommune ?? s.stadt ?? null,
        gremium: s.gremium ?? null,
        sitzungsdatum: s.sitzungsdatum ?? null,
        freigabedatum: d.freigabedatum ?? null,
        detailUrl: s.detail_url ?? null,
        doktyp: d.doktyp ?? null,
        bucket,
        label: d.label ?? null,
        url: d.url,
      });
    }
  }
  return out;
}

// Stabiler 32-Bit-Hash (FNV-1a) eines Strings -> nicht-negative Ganzzahl.
// Nur fuer Hit.id im Browse-Modus (s. sitzungsDokToHit): deterministisch und
// praktisch kollisionsfrei fuer die paar tausend Dokument-URLs des Index.
function hash32(s: string): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return h >>> 0;
}

// Adapter Browse-Dokument -> Hit (lib/fulltext-search.ts), damit die bestehende
// SitzungCard (explorer-client.tsx) die Sitzungs-Dokumente auch OHNE Suche
// rendern kann. Felder ohne Browse-Gegenstueck bekommen neutrale Werte:
//   - id: Hit.id ist eine Zahl (FTS-rowid-Erbe) -> deterministischer Hash des
//     Keys (eindeutig genug fuer React-Keys/Gruppierung); der String-Key selbst
//     wandert nach doc_id.
//   - vorlagennummer: null — Sitzungsdokumente haben keine Eltern-Vorlage
//     (haelt zugleich isSitzungHit/bestHitsBySitzung-Routing konsistent).
//   - snip: "" — Browse-Modus, kein Such-Snippet; rank: 0 — keine Relevanz.
export function sitzungsDokToHit(doc: SitzungsDokFlat): Hit {
  return {
    id: hash32(doc.key),
    doc_id: doc.key,
    slug: doc.slug,
    stadt: doc.stadt,
    vorlagennummer: null,
    rolle: doc.doktyp,
    label: doc.label,
    detail_url: doc.detailUrl,
    pdf_view_url: doc.url,
    gremium: doc.gremium,
    sitzungsdatum: doc.sitzungsdatum,
    sitzung_id: doc.sitzungId,
    snip: "",
    rank: 0,
  };
}
