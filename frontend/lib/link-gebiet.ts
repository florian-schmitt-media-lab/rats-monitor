// Das Gebiet, auf das ein geteilter Link zeigt.
//
// Explorer und Mandatsträger laden nur das Gebiet des Nutzers (lib/regionen).
// Schickt eine Kollegin aus einem Gebiet einen gefilterten Link in ein anderes,
// fand der Filter dort nichts und die Seite meldete „0 Personen", obwohl es
// das Gremium gibt. Seit 2026-10-12 trägt jeder gefilterte Link sein Gebiet
// (`?gebiet=`), und die Seite zeigt es als Gastansicht, ohne das Profil
// anzufassen. Ältere Links ohne den Parameter verraten ihr Gebiet über ihren
// Inhalt: Kommunen-Facetten und der Slug vor dem Gremium-Schlüssel.

import { stadtFacetForName } from "./filter-sort";
import type { PortalNamen } from "./portal-namen";
import { gebietFuerFacette, gebietFuerFacetteBekannt, istGebietKey, type GebietKey } from "./regionen";

export const GEBIET_PARAM = "gebiet";

export type LinkSeite = "personen" | "explorer";

export type LinkGebiet = { gebiet: GebietKey; quelle: "parameter" | "abgeleitet" };

/** Slug eines Portals -> Gebiet (aus /api/portal-gebiete). */
export type SlugGebiete = Record<string, GebietKey>;

/**
 * Der Parameter, der auf der Seite die Kommunen trägt, als Top-Facetten
 * (lib/mandatstraeger-url bzw. lib/url-state). `gemeinde=` zählt bewusst
 * nicht: Mitgliedsgemeinden eines Amts stehen in keiner Gebietsliste und
 * fielen in `gebietFuerFacette` still nach Osnabrück.
 */
const KOMMUNEN_PARAM: Record<LinkSeite, string> = { personen: "kommune", explorer: "stadt" };

const liste = (v: string | null) => (v ?? "").split(",").map((x) => x.trim()).filter(Boolean);
const slugVon = (gremium: string) => gremium.split(":")[0] ?? "";

/**
 * Das Gebiet, das ein Link meint, oder `null`, wenn er keines erkennen lässt.
 *
 * `gebiet=` gewinnt. Sonst zählen bekannte Kommunen und der Slug des Gremiums,
 * und alle müssen in dasselbe Gebiet zeigen: bei Widerspruch kein Treffer statt eines
 * geratenen Gebiets (frontend/CLAUDE.md). Ein Slug, den die Tabelle nicht
 * kennt, sagt nichts.
 */
export function linkGebiet(
  params: URLSearchParams,
  seite: LinkSeite,
  slugGebiete?: SlugGebiete,
): LinkGebiet | null {
  const roh = params.get(GEBIET_PARAM);
  if (istGebietKey(roh)) return { gebiet: roh, quelle: "parameter" };

  const hinweise = new Set<GebietKey>();
  for (const k of liste(params.get(KOMMUNEN_PARAM[seite]))) {
    const g = k === "alle" ? null : gebietFuerFacetteBekannt(k);
    if (g) hinweise.add(g);
  }
  const gremium = params.get("gremium");
  const ausSlug = gremium ? slugGebiete?.[slugVon(gremium)] : undefined;
  if (ausSlug) hinweise.add(ausSlug);

  if (hinweise.size !== 1) return null;
  return { gebiet: [...hinweise][0], quelle: "abgeleitet" };
}

/**
 * Muss die Seite erst die Slug-Tabelle holen, um das Gebiet zu kennen? Nur bei
 * einem alten Link, der ein Gremium nennt; neue Links tragen `gebiet=`.
 */
export function brauchtSlugTabelle(params: URLSearchParams): boolean {
  return !istGebietKey(params.get(GEBIET_PARAM)) && !!params.get("gremium");
}

/**
 * Slug -> Gebiet aus der Namenstabelle der Portale. Namensraum-Falle: die
 * Tabelle führt Portal-Namen, das Gebiet hängt an der Top-Facette.
 */
export function portalGebiete(namen: PortalNamen): SlugGebiete {
  return Object.fromEntries(
    Object.entries(namen).map(([slug, name]) => [slug, gebietFuerFacette(stadtFacetForName(name))]),
  );
}

/**
 * Die Parameter einer Seite mit `gebiet=` nachgezogen. Ein gefilterter Link
 * trägt sein Gebiet immer, damit er beim Empfänger dasselbe zeigt; die
 * Gastansicht behält es auch ohne Filter, sonst endete sie still beim
 * Zurücksetzen. Ohne beides fällt der Parameter weg.
 */
export function mitLinkGebiet(
  params: URLSearchParams,
  gebiet: GebietKey,
  { gefiltert, gast }: { gefiltert: boolean; gast: boolean },
): URLSearchParams {
  const p = new URLSearchParams(params);
  if (gefiltert || gast) p.set(GEBIET_PARAM, gebiet);
  else p.delete(GEBIET_PARAM);
  return p;
}

/** Was nur im Gebiet des Links etwas bedeutet (Kommunen, Gremium, das offene Dossier). */
const GEBIETSGEBUNDEN: Record<LinkSeite, readonly string[]> = {
  personen: ["kommune", "gremium", "p"],
  explorer: ["stadt", "gemeinde", "gremium", "dst"],
};

/** Ziel von „Zu meinem Gebiet": ohne Gebiet und ohne gebietsgebundene Filter. */
export function zuEigenemGebiet(params: URLSearchParams, seite: LinkSeite): URLSearchParams {
  const p = new URLSearchParams(params);
  for (const k of [GEBIET_PARAM, ...GEBIETSGEBUNDEN[seite]]) p.delete(k);
  return p;
}
