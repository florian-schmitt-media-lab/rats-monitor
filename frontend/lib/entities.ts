// Reine Typen + Helfer rund um das Entitaeten-Register ("Themen",
// data/entities-index.json / entities/<id>.json / entities-bydoc.json).
// Bewusst OHNE Server-/SDK-Importe, damit sie isoliert (Vitest) testbar sind.
// Den Fetch/fs-Zugriff macht lib/entities-data.ts.

export type EntityTyp =
  | "person"
  | "bauprojekt"
  | "bplan"
  | "organisation"
  | "projekt"
  | "fraktion"
  | "ort";

// Deutsche Anzeigenamen der Entitaetstypen (Badges, Facetten-Chips). Die
// Reihenfolge der Keys ist zugleich die Anzeige-Reihenfolge der Typ-Facette.
export const TYP_LABELS: Record<EntityTyp, string> = {
  bauprojekt: "Bauprojekt",
  bplan: "Bebauungsplan",
  projekt: "Projekt",
  organisation: "Organisation",
  person: "Person",
  fraktion: "Fraktion",
  ort: "Ort",
};

// Ein Eintrag aus data/entities-index.json (kompakte Liste fuer die Uebersicht).
export type EntityIndexEntry = {
  id: string;
  typ: EntityTyp;
  name: string;
  staedte: string[];
  n_docs: number;
  person_id: string | null;
  letztes_datum: string | null;
};

// Ein Dokument-Verweis aus data/entities/<id>.json (docs[]): entweder eine
// Vorlage/Anlage (art "vorlage", betreff/vorlagennummer gesetzt) oder ein
// Sitzungsdokument (art "sitzung", gremium/sitzung_id gesetzt).
export type EntityDocRef = {
  pdf_key: string;
  pdf_url: string;
  slug: string;
  stadt: string | null;
  kommune: string | null;
  datum: string | null;
  betreff: string | null;
  label: string | null;
  rolle: string | null;
  art: "vorlage" | "sitzung";
  vorlage_id: string | null;
  vorlagennummer: string | null;
  sitzung_id: string | null;
  gremium: string | null;
  mentions: string[];
  person_rolle: string | null;
};

// Das volle Detail-Objekt einer Entitaet (data/entities/<id>.json).
export type EntityDetail = {
  id: string;
  typ: EntityTyp;
  name: string;
  aliase: string[];
  person_id: string | null;
  staedte: string[];
  docs: EntityDocRef[];
};

// Ein Eintrag aus data/entities-bydoc.json (docs[<pdf_key>]) — die Entitaeten
// EINES Dokuments, fuer Explorer-Chips und die PDF-Viewer-Highlights.
export type ByDocEntity = {
  id: string;
  typ: EntityTyp;
  name: string;
  mentions: string[];
  person_id: string | null;
};

// Schlanker Chip fuer die Explorer-Karten (nur id/typ/name — Payload klein
// halten, s. chipsForDoc).
export type EntityChip = { id: string; typ: EntityTyp; name: string };

// Gueltige Entity-Id (Schutz vor Path-Traversal / SSRF im Loader) — Format
// e-<12 hex>, s. entity_id im Merge-Pass (Muster: personen.isValidPersonId).
export function isValidEntityId(id: string): boolean {
  return /^e-[0-9a-f]{12}$/.test(id);
}

// Der Filterzustand der Themen-Uebersicht (/themen).
export type ThemenFilter = {
  q: string;
  typen: string[];
  stadt: string;
};

export const DEFAULT_THEMEN_FILTER: ThemenFilter = { q: "", typen: [], stadt: "" };

// Leitet aus einer oeffentlichen GCS-PDF-URL (dokumente[].url / pdf_view_url)
// den UNQUOTED Objekt-Key ab — exakt der Key, unter dem entities-bydoc.json
// das Dokument fuehrt. Fremder Host, leere Werte oder kaputtes Percent-Encoding
// -> null (bewusst: dann gibt es fuer das Dokument einfach keine Chips).
export function pdfKeyFromUrl(
  url: string | null | undefined,
  base: string
): string | null {
  if (!url) return null;
  const prefix = base.replace(/\/+$/, "") + "/";
  if (!url.startsWith(prefix)) return null;
  const raw = url.slice(prefix.length);
  if (!raw) return null;
  try {
    return decodeURIComponent(raw);
  } catch {
    // Kein stiller Fehler-Schluck: ungueltiges Encoding ist ein erwarteter
    // Eingabefall dieser reinen Funktion, der Vertrag ist "null bei Muell".
    return null;
  }
}

// URL-Serialisierung des Themen-Filters (Muster lib/url-state.ts: kurze
// Param-Namen, Defaults weggelassen, robust gegen Muell). Gelesen/geschrieben
// wird die echte URL in der Client-Component (nach Mount + replaceState).
export function encodeThemenFilter(f: ThemenFilter): string {
  const params = new URLSearchParams();
  const q = f.q.trim();
  if (q) params.set("q", q);
  if (f.typen.length) params.set("typ", f.typen.join(","));
  if (f.stadt) params.set("stadt", f.stadt);
  return params.toString();
}

export function parseThemenFilter(search: string): ThemenFilter {
  const params = new URLSearchParams(
    search.startsWith("?") ? search.slice(1) : search
  );
  const typen = (params.get("typ") ?? "")
    .split(",")
    .map((s) => s.trim())
    .filter((t): t is EntityTyp => Object.hasOwn(TYP_LABELS, t));
  return {
    q: (params.get("q") ?? "").trim(),
    typen,
    stadt: params.get("stadt") ?? "",
  };
}

// Sortierung der Themen-Liste: relevanteste (meistgenannte) zuerst, bei
// Gleichstand alphabetisch (deutsche Kollation).
function compareEntities(a: EntityIndexEntry, b: EntityIndexEntry): number {
  return b.n_docs - a.n_docs || a.name.localeCompare(b.name, "de");
}

// Faltet Diakritika + Kleinschreibung fuer die Suche (ä->a, é->e, ß->ss) —
// gleiche Faltung wie lib/pdf-highlight, damit sich Suche und Volltext-Index
// gleich anfuehlen.
function fold(s: string): string {
  return s
    .toLowerCase()
    .split("ß")
    .join("ss")
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "");
}

// Matcht die Freitext-Suche gegen den NAMEN eines Index-Eintrags (der Index
// traegt keine Aliase; die stehen nur im Detail-Objekt). Diakritik-insensitiv.
function matchesQuery(e: EntityIndexEntry, q: string): boolean {
  return fold(e.name).includes(fold(q));
}

// Kontextuelle Facetten-Zahlen (Standard-Faceted-Search wie im Explorer,
// s. filter-sort.facetCounts): jede Facette zaehlt gegen alle anderen aktiven
// Filter, klammert aber ihre EIGENE Auswahl aus, damit ihre uebrigen Optionen
// anwaehlbar bleiben.
export function typFacetCounts(
  index: EntityIndexEntry[],
  f: ThemenFilter
): Map<EntityTyp, number> {
  const q = f.q.trim();
  const out = new Map<EntityTyp, number>();
  for (const e of index) {
    if (f.stadt && !e.staedte.includes(f.stadt)) continue;
    if (q && !matchesQuery(e, q)) continue;
    out.set(e.typ, (out.get(e.typ) || 0) + 1);
  }
  return out;
}

export function stadtFacetCounts(
  index: EntityIndexEntry[],
  f: ThemenFilter
): Map<string, number> {
  const q = f.q.trim();
  const out = new Map<string, number>();
  for (const e of index) {
    if (f.typen.length && !f.typen.includes(e.typ)) continue;
    if (q && !matchesQuery(e, q)) continue;
    // Eine Entitaet zaehlt in JEDER ihrer Staedte einmal (globale Typen wie
    // person/organisation koennen mehrere tragen).
    for (const s of e.staedte) out.set(s, (out.get(s) || 0) + 1);
  }
  return out;
}

// Leitet die Themen-Chips einer Vorlagen-Karte aus den Entitaeten ihres
// Haupt-PDFs ab: max. `max` Chips, konkrete Vorhaben (bauprojekt/bplan/projekt)
// vor organisation/person/ort; fraktion nie (steht in fast jedem Protokoll und
// traegt als Karten-Chip nichts zur Recherche bei). Innerhalb einer Gruppe
// bleibt die Eingabereihenfolge stabil.
const CHIP_PRIO: Record<string, number> = {
  bauprojekt: 0,
  bplan: 0,
  projekt: 0,
  organisation: 1,
  person: 1,
  ort: 1,
};

/**
 * Kommt diese Entity-Id in DIESEM Dokument vor? `isValidEntityId` prueft nur das
 * Format — ein geratenes `&entity=e-000000000000` wuerde die Themen-Highlights
 * sonst fuer jeden freischalten (s. app/pdf/page.tsx).
 */
export function entityInDoc(entities: ByDocEntity[], id: string | undefined): boolean {
  if (!id) return false;
  return entities.some((e) => e.id === id);
}

export function chipsForDoc(entities: ByDocEntity[], max = 3): EntityChip[] {
  return entities
    .filter((e) => e.typ !== "fraktion")
    .map((e, i) => ({ e, i }))
    .sort((a, b) => CHIP_PRIO[a.e.typ] - CHIP_PRIO[b.e.typ] || a.i - b.i)
    .slice(0, max)
    .map(({ e }) => ({ id: e.id, typ: e.typ, name: e.name }));
}

// Dokumentliste der Detailseite: chronologisch absteigend (neueste zuerst),
// Dokumente ohne Datum ans Ende. Mutiert die Eingabe nicht (kopiert vor dem
// Sortieren, Muster personen.sortBehandelt).
export function sortEntityDocs(docs: EntityDocRef[]): EntityDocRef[] {
  return [...docs].sort((a, b) => {
    if (a.datum === b.datum) return 0;
    if (!a.datum) return 1; // null ans Ende
    if (!b.datum) return -1;
    return a.datum < b.datum ? 1 : -1; // absteigend
  });
}

// Baut server-seitig die schlanke Map Vorlage-Id -> Karten-Chips (max 3) aus
// entities-bydoc.json. Nur das Haupt-PDF (pdf_view_url) zaehlt; Vorlagen ohne
// Chips fehlen in der Map (Payload klein halten — die Map geht 1:1 an die
// Client-Component des Explorers).
export function buildEntityChipsMap(
  vorlagen: Array<{ id: string; pdf_view_url: string | null }>,
  bydoc: Record<string, ByDocEntity[]>,
  base: string
): Record<string, EntityChip[]> {
  const out: Record<string, EntityChip[]> = {};
  for (const v of vorlagen) {
    const key = pdfKeyFromUrl(v.pdf_view_url, base);
    if (!key) continue;
    const entities = bydoc[key];
    if (!entities?.length) continue;
    const chips = chipsForDoc(entities);
    if (chips.length) out[v.id] = chips;
  }
  return out;
}

// Filtert + sortiert den Themen-Index fuer die Uebersicht.
export function filterEntities(
  index: EntityIndexEntry[],
  f: ThemenFilter
): EntityIndexEntry[] {
  const q = f.q.trim();
  return index
    .filter(
      (e) =>
        (!f.typen.length || f.typen.includes(e.typ)) &&
        (!f.stadt || e.staedte.includes(f.stadt)) &&
        (!q || matchesQuery(e, q))
    )
    .sort(compareEntities);
}

// Chip-Liste einer Facette (/themen): die abgeleiteten Werte plus alle AKTIVEN
// Werte, die darin fehlen (z.B. Fantasie-Stadt aus einem geteilten Link oder
// ein Typ, den der Index gerade nicht traegt). Sonst filterte ein unsichtbarer
// Wert dauerhaft auf "0 Themen", ohne dass etwas zum Abwaehlen sichtbar ist.
// Fehlende aktive Werte werden hinten angehaengt (deterministisch).
export function chipListWithActive<T extends string>(
  derived: readonly T[],
  active: readonly T[]
): T[] {
  const out = [...derived];
  for (const a of active) {
    if (a && !out.includes(a)) out.push(a);
  }
  return out;
}

// --- Persoenliches Gebiet auch in der Themen-Liste -------------------------
// Das Gebiet fuehrt Top-Stadt-Facetten (z.B. "Samtgemeinde Lindental").
// Entitaets-Staedte sind dagegen Portal-/Mitgliedsnamen (z.B. "Stadt Eichendorf")
// -> jeder Name laeuft erst durch die Abbildung in lib/filter-sort.ts. Sie
// liegt dort, weil sie nicht nur das Themen-Register betrifft (Personen-Index
// genauso). Re-Export, damit vorhandene Aufrufer unveraendert bleiben.
export { stadtFacetForName } from "./filter-sort";
import { memberFacetForName, stadtFacetForName } from "./filter-sort";
import { istImGebietAuswahl, type Gebiet } from "./gebiet";
import { gebietFuerFacette, type GebietKey } from "./regionen";

// Cleanup analog explorer-client: eine aktiv GEWAEHLTE Stadt, deren Kommune
// per Auge-Symbol ausgeblendet wurde, faellt aus dem Filter (sonst filterte
// sie unsichtbar weiter — der Chip verschwindet ja mit der Kommune — und die
// Liste bliebe dauerhaft bei "0 Themen"). `hidden` enthaelt Top-Stadt-Facetten,
// daher dasselbe Mapping wie applyHiddenStaedteToIndex.
export function stadtFilterAfterHidden(
  stadt: string,
  gebiet: Gebiet,
  region?: GebietKey
): string {
  if (!stadt) return stadt;
  // Das aktive Gebiet des Umschalters wirkt unabhaengig von der Auswahl: eine
  // Stadt aus einem fremden Gebiet gibt es in dieser Ansicht ueberhaupt nicht.
  if (region !== undefined && gebietFuerFacette(stadtFacetForName(stadt)) !== region) {
    return "";
  }
  if (gebiet === null) return stadt;
  return istImGebietAuswahl(stadtFacetForName(stadt), memberFacetForName(stadt), gebiet)
    ? stadt
    : "";
}

/**
 * Entfernt ausgeblendete Kommunen aus dem Themen-Index: Entitaeten, deren
 * Staedte ALLE ausgeblendet sind, fliegen raus; bei gemischten Entitaeten
 * werden nur die ausgeblendeten Staedte aus staedte[] entfernt (n_docs bleibt
 * bewusst unveraendert — eine clientseitige Neuzaehlung ist ohne Detail-Daten
 * nicht moeglich). Leere Ausblend-Menge -> identische Referenz (useMemo-Deps).
 */
export function applyHiddenStaedteToIndex(
  index: EntityIndexEntry[],
  gebiet: Gebiet,
  region?: GebietKey
): EntityIndexEntry[] {
  if (gebiet === null && region === undefined) return index;
  const out: EntityIndexEntry[] = [];
  for (const e of index) {
    const sichtbar = e.staedte.filter(
      (s) =>
        (region === undefined ||
          gebietFuerFacette(stadtFacetForName(s)) === region) &&
        (gebiet === null ||
          istImGebietAuswahl(stadtFacetForName(s), memberFacetForName(s), gebiet))
    );
    if (sichtbar.length === 0) continue;
    out.push(sichtbar.length === e.staedte.length ? e : { ...e, staedte: sichtbar });
  }
  return out;
}

// Das Feature-Flag der Themen-UI liegt bewusst NICHT hier, sondern in
// lib/themen-flag.ts (reine Regeln) + lib/themen-access.ts (Env/Cookie-Glue).
// Dieses Modul ist das Entitaeten-Datenmodell und wird von Client-Components
// importiert — Zugangslogik hat darin nichts zu suchen.
