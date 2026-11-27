// Der Filterzustand der Mandatsträger-Seite in der URL, damit eine gefilterte
// Liste teilbar ist und „Zurück" das Erwartete tut.
//
// Bewusst NICHT in lib/url-state.FILTER_PARAMS: die Liste dort speist die
// Umleitung alter Links von `/` auf `/explorer` (gleiche Begründung wie
// `?stand=` der Gremienseite und `?p=` dieser Seite).

import type { FilterZustand, Merkmal } from "./mandatstraeger-filter";
import type { Status } from "./mandatstraeger";

const STATUS: readonly Status[] = ["amtierend", "gewaehlt", "ehemalig"];
const MERKMALE: readonly Merkmal[] = ["foto", "kontakt", "beobachtet"];
const PARAMETER = ["q", "kommune", "fraktion", "amt", "gremium", "status", "merkmal"] as const;

/**
 * Ziel der Knöpfe „Person suchen" und „Person beobachten": die Seite öffnet mit
 * dem Cursor im Suchfeld. `fokus` gehört nicht zum Filter und verschwindet nach
 * dem Laden aus der URL, damit Neuladen oder Teilen nicht erneut springt.
 */
export const PERSON_SUCHEN_HREF = "/personen?fokus=suche";

// Komma als Trenner: Kommunen- und Fraktionsnamen enthalten keins, und die
// URL bleibt lesbar („fraktion=CDU,SPD").
const liste = (v: string | null) => (v ?? "").split(",").map((x) => x.trim()).filter(Boolean);

export function filterAusUrl(p: URLSearchParams): FilterZustand {
  const kommunen = liste(p.get("kommune"));
  const ganzesGebiet = kommunen.length === 1 && kommunen[0] === "alle";
  return {
    q: p.get("q") ?? "",
    kommunen: ganzesGebiet ? [] : kommunen,
    ganzesGebiet,
    fraktionen: liste(p.get("fraktion")),
    raenge: liste(p.get("amt"))
      .map(Number)
      .filter((n) => Number.isInteger(n) && n >= 1 && n <= 5),
    gremium: p.get("gremium") || null,
    status: liste(p.get("status")).filter((s): s is Status => (STATUS as string[]).includes(s)),
    merkmale: liste(p.get("merkmal")).filter((m): m is Merkmal => (MERKMALE as string[]).includes(m)),
  };
}

/** Schreibt den Filter in eine Kopie von `basis`; andere Parameter (`p`) bleiben. */
export function filterInUrl(f: FilterZustand, basis: URLSearchParams): URLSearchParams {
  const p = new URLSearchParams(basis);
  for (const k of PARAMETER) p.delete(k);
  const setze = (k: (typeof PARAMETER)[number], v: string) => {
    if (v) p.set(k, v);
  };
  setze("q", f.q.trim() ? f.q : "");
  setze("kommune", f.ganzesGebiet ? "alle" : f.kommunen.join(","));
  setze("fraktion", f.fraktionen.join(","));
  setze("amt", f.raenge.join(","));
  setze("gremium", f.gremium ?? "");
  setze("status", f.status.join(","));
  setze("merkmal", f.merkmale.join(","));
  return p;
}
