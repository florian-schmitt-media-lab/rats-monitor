// Der Explorer-Bestand in Teilen: welcher Eintrag in welchen Teil, und wie
// die Teile im Browser wieder zu genau den Props werden, die `/explorer`
// frueher als Seite ausgeliefert hat.
//
// **Warum.** `/explorer` war ISR-vorgerendert und trug den ganzen Bestand im
// HTML (Vorlagen, Sitzungen, Gremien, Beschluss-Status). Vercel weist jede
// vorgerenderte Antwort ueber 19,07 MiB beim Deploy ab
// (`FALLBACK_BODY_TOO_LARGE`); am 2026-09-23 lag die Seite bei 18,52 MiB, und
// jede neue Kommune schob sie naeher an die Wand. Jetzt ist die Seite eine
// leere Huelle, und der Bestand kommt aus `/api/explorer-aktuell/[gebiet]/
// [teil]` — AKTUELL_TEILE statische Antworten je Gebiet, die der Browser
// parallel holt, und zwar nur fuer das Gebiet des Nutzers (s. gebietsTeil).
//
// **Die Wand ist damit die Summe eines Gebiets, nicht mehr eine einzelne
// Antwort und nicht mehr der ganze Bestand.** Die Groessenwache
// (`teil-antwort.ts`) meldet sich ab 12 MiB je Teil, lange bevor die Grenze
// greift.
//
// Rein & DOM-frei; Schwester von `explorer-archiv.ts`.

import type { Vorlage } from "./explorer-data";
import type { Sitzung } from "./sitzungen";
import type { GremienIndex } from "./gremien";
import type { StatusMap } from "./beschluss-status";
import type { SummarySegment } from "./summary-person-links";
import type { EntityChip } from "./entities";
import { mergeNachId, type ArchivInfo } from "./explorer-archiv";
import { teilVon } from "./teil-hash";
import { stadtFacet } from "./filter-sort";
import { GEBIETE, gebietFuerFacette, type GebietKey } from "./regionen";

export { teilVon };

// Teile JE GEBIET. Seit 2026-09-23 laedt jeder Besucher nur sein Gebiet
// (s. gebietsTeil); das größte wog da ~7 MB roh, vier Teile
// also je knapp 2 MB. Mehr Teile heissen mehr Anfragen je Besuch und mehr
// Funktionsaufrufe beim Revalidieren (jeder laedt die vollen GCS-Artefakte),
// weniger heissen groessere Einzelantworten — die Groessenwache
// (`teil-antwort.ts`) meldet sich ab 12 MiB je Teil. Die Zahl zu aendern ist
// sicher (der Client prueft die Teilezahl jeder Antwort), mischt aber alle
// Teile neu.
export const AKTUELL_TEILE = 4;

export type AktuellMeta = {
  schnitt: string | null;
  archiv: ArchivInfo[];
  beschlussArten: string[];
};

// Eine Antwort von `/api/explorer-aktuell/[gebiet]/[teil]`.
export type AktuellTeil = {
  v: 1;
  // Echo des Gebiets: ein Teil eines anderen Gebiets brächte Kommunen mit,
  // die dieses Gebiet nie zeigen soll (s. deuteTeil).
  gebiet: GebietKey;
  teil: number;
  // Echo der Teilezahl des Servers: ein Client mit anderer Zahl darf die
  // Antwort nicht verwenden (s. deuteTeil).
  teile: number;
  meta: AktuellMeta;
  vorlagen: Vorlage[];
  sitzungen: Sitzung[];
  summarySegments: Record<string, SummarySegment[]>;
  entityChips: Record<string, EntityChip[]>;
  beschlussStatus: StatusMap;
  gremien: GremienIndex;
  ocrUrls: string[];
};

// Die Explorer-Props, die frueher `page.tsx` gebaut hat (ohne die Uhrzeit-
// Startwerte, die der Browser selbst kennt).
export type AktuellDaten = {
  data: Vorlage[];
  sitzungen: Sitzung[];
  gremien: GremienIndex;
  ocrUrls: string[];
  entityChips: Record<string, EntityChip[]>;
  summarySegments: Record<string, SummarySegment[]>;
  beschlussStatus: StatusMap;
  beschlussArten: string[];
  schnitt: string | null;
  archivInfo: ArchivInfo[];
};

/** Die Eintraege einer Map, deren Schluessel in Teil `teil` faellt. */
export function teilVonRecord<T>(
  rec: Record<string, T>,
  teil: number,
  teile: number,
): Record<string, T> {
  const out: Record<string, T> = {};
  for (const [k, v] of Object.entries(rec ?? {})) {
    if (teilVon(k, teile) === teil) out[k] = v;
  }
  return out;
}

/** Der Rohbestand, den `/api/explorer-aktuell/[gebiet]/[teil]` zerlegt. */
export type Rohbestand<V, S> = {
  vorlagen: V[];
  sitzungen: S[];
  gremien: GremienIndex;
  beschlussStatus: StatusMap;
  ocrUrls: string[];
};

type MitKommune = { id: string; slug?: string | null; stadt?: string | null };

/**
 * Der Anteil eines Gebiets und Teils am Bestand.
 *
 * **Warum das Gebiet die Ladeeinheit ist.** Gebiete schließen einander aus
 * (lib/regionen.ts): wer in Osnabrück arbeitet, sieht Nordfriesland nie, auch
 * nicht über einen geteilten Link. Der Explorer schneidet deshalb als ERSTES
 * auf das Gebiet (`applyRegion`), und alles darunter — Facetten, Kopfzahlen,
 * Aufschlüsselung, Archiv-Merge, Volltext-Join — rechnet auf dem Schnitt.
 * Schneidet schon der Server, ändert sich für den Nutzer nichts, außer dass
 * er nur noch seinen Anteil lädt.
 *
 * Vorlagen und Sitzungen folgen derselben Regel wie `applyRegion`
 * (`gebietFuerFacette(stadtFacet(r))`, Kommunenloses zum Standard-Gebiet).
 * Gremien, Beschluss-Status und OCR-Adressen tragen keine Kommune, nur einen
 * Slug; sie gehen in das Gebiet, in dem die Einträge dieses Slugs liegen. Ein
 * Slug ohne Eintrag im Aktuell-Fenster (etwa nur im Archiv) oder mit Einträgen
 * in zwei Gebieten geht in JEDES Gebiet: das kostet ein paar Bytes, ein
 * falsches Gebiet ließe ihn still fehlen.
 */
export function gebietsTeil<V extends MitKommune, S extends MitKommune>(
  roh: Rohbestand<V, S>,
  gebiet: GebietKey,
  teil: number,
  teile: number,
  publicBase: string,
): Rohbestand<V, S> {
  const gebietVon = (r: MitKommune) => gebietFuerFacette(stadtFacet(r));
  // Slug -> Gebiet; `null` = mehrdeutig (Eintraege in zwei Gebieten).
  const gebietVonSlug = new Map<string, GebietKey | null>();
  for (const r of [...roh.vorlagen, ...roh.sitzungen]) {
    if (!r.slug) continue;
    const g = gebietVon(r);
    const bisher = gebietVonSlug.get(r.slug);
    if (bisher === undefined) gebietVonSlug.set(r.slug, g);
    else if (bisher !== g) gebietVonSlug.set(r.slug, null);
  }
  const slugImGebiet = (slug: string | null) => {
    const g = slug ? gebietVonSlug.get(slug) : undefined;
    return g === undefined || g === null || g === gebiet;
  };
  const imTeil = (schluessel: string) => teilVon(schluessel, teile) === teil;
  const auswahl = <T,>(rec: Record<string, T>, slugVon: (k: string) => string | null) => {
    const out: Record<string, T> = {};
    for (const [k, v] of Object.entries(rec ?? {})) {
      if (imTeil(k) && slugImGebiet(slugVon(k))) out[k] = v;
    }
    return out;
  };
  const praefix = `${publicBase}/`;
  return {
    vorlagen: roh.vorlagen.filter((v) => imTeil(v.id) && gebietVon(v) === gebiet),
    sitzungen: roh.sitzungen.filter((s) => imTeil(s.id) && gebietVon(s) === gebiet),
    gremien: auswahl(roh.gremien, (slug) => slug),
    beschlussStatus: auswahl(roh.beschlussStatus, (id) => id.split(":")[0] || null),
    ocrUrls: roh.ocrUrls.filter(
      (u) =>
        imTeil(u) &&
        slugImGebiet(u.startsWith(praefix) ? u.slice(praefix.length).split("/")[0] : null),
    ),
  };
}

/** Alle (Gebiet, Teil)-Paare, die als statische Antworten existieren. */
export function gebietsTeilParameter(teile: number): { gebiet: GebietKey; teil: string }[] {
  return GEBIETE.flatMap((gebiet) =>
    Array.from({ length: teile }, (_, i) => ({ gebiet, teil: String(i) })),
  );
}

const istObjekt = (x: unknown): x is Record<string, unknown> =>
  !!x && typeof x === "object" && !Array.isArray(x);

/**
 * Rohantwort -> Teil, oder `null`, wenn sie unbrauchbar ist. `null` fuehrt im
 * Lader zum sichtbaren Fehler, nie zu einem still unvollstaendigen Bestand.
 */
export function deuteTeil(
  roh: unknown,
  erwarteteTeile: number,
  gebiet: GebietKey,
): AktuellTeil | null {
  if (!istObjekt(roh)) return null;
  if (roh.teile !== erwarteteTeile || typeof roh.teil !== "number") return null;
  if (roh.gebiet !== gebiet) return null;
  if (!istObjekt(roh.meta)) return null;
  if (!Array.isArray(roh.vorlagen) || !Array.isArray(roh.sitzungen)) return null;
  if (!Array.isArray(roh.ocrUrls)) return null;
  for (const k of ["summarySegments", "entityChips", "beschlussStatus", "gremien"]) {
    if (!istObjekt(roh[k])) return null;
  }
  return roh as unknown as AktuellTeil;
}

/**
 * Alle Teile -> Explorer-Props. Listen neueste zuerst (die Ordnung, in der
 * die Pipeline den Index schreibt), Doppelte per Id entfernt; Maps sind je
 * Schluessel in genau einem Teil. Die Metadaten kommen aus dem niedrigsten
 * Teil, damit das Ergebnis nicht von der Ankunftsreihenfolge abhaengt.
 */
export function teileZusammen(teile: AktuellTeil[]): AktuellDaten {
  const sortiert = [...teile].sort((a, b) => a.teil - b.teil);
  const meta = sortiert[0]?.meta ?? { schnitt: null, archiv: [], beschlussArten: [] };
  return {
    data: mergeNachId([], sortiert.flatMap((t) => t.vorlagen), (r) => r.freigabedatum),
    sitzungen: mergeNachId([], sortiert.flatMap((t) => t.sitzungen), (r) => r.sitzungsdatum),
    gremien: Object.assign({}, ...sortiert.map((t) => t.gremien)),
    ocrUrls: sortiert.flatMap((t) => t.ocrUrls),
    entityChips: Object.assign({}, ...sortiert.map((t) => t.entityChips)),
    summarySegments: Object.assign({}, ...sortiert.map((t) => t.summarySegments)),
    beschlussStatus: Object.assign({}, ...sortiert.map((t) => t.beschlussStatus)),
    beschlussArten: meta.beschlussArten ?? [],
    schnitt: meta.schnitt ?? null,
    archivInfo: meta.archiv ?? [],
  };
}
