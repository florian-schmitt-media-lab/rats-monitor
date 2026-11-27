// Die Filterleiste der Mandatsträger-Seite: welcher Zustand, welche Zeilen,
// welche Zähler. Rein und DOM-frei; die Zeilen kommen aus dem Teil des Gebiets
// (lib/mandatstraeger), das Gebiet des Nutzers aus lib/gebiet.
//
// Gezählt wird wie im Explorer: jede Rubrik unter allen ÜBRIGEN Filtern. So
// sagt die Zahl neben „SPD", wie viele Treffer der Klick bringt, auch wenn
// gerade „CDU" gewählt ist.

import { memberFacetForName, stadtFacetForName } from "./filter-sort";
import { istImGebietAuswahl, type Gebiet } from "./gebiet";
import type { MandatstraegerZeile, Status } from "./mandatstraeger";
import { tolerantIncludes } from "./personen";

export type Merkmal = "foto" | "kontakt" | "beobachtet";

export type FilterZustand = {
  q: string;
  /** Top-Facetten („Samtgemeinde Lindental"); leer heißt „Dein Gebiet". */
  kommunen: string[];
  /** Hebt die persönliche Kommunen-Auswahl auf, nie die Gebietsgrenze. */
  ganzesGebiet: boolean;
  fraktionen: string[];
  /** Amtsränge aus aemter.py (1 Spitze … 5 Ausschussvorsitz). */
  raenge: number[];
  /** Gremium als `slug:id`. */
  gremium: string | null;
  /** Leer heißt amtierend und gewählt (wie die Liste bisher). */
  status: Status[];
  merkmale: Merkmal[];
};

export const LEERER_FILTER: FilterZustand = {
  q: "",
  kommunen: [],
  ganzesGebiet: false,
  fraktionen: [],
  raenge: [],
  gremium: null,
  status: [],
  merkmale: [],
};

export type FilterKontext = {
  /** Die Kommunen-Auswahl des Nutzers (lib/gebiet); `null` = alle. */
  gebiet: Gebiet;
  beobachtet: ReadonlySet<string>;
};

export function istGefiltert(f: FilterZustand): boolean {
  return (
    f.q.trim() !== "" ||
    f.kommunen.length > 0 ||
    f.ganzesGebiet ||
    f.fraktionen.length > 0 ||
    f.raenge.length > 0 ||
    f.gremium !== null ||
    f.status.length > 0 ||
    f.merkmale.length > 0
  );
}

type Rubrik = "kommunen" | "fraktionen" | "raenge" | "gremium" | "status" | "merkmale";

/** Die Top-Facetten einer Zeile (Namensraum-Falle, s. lib/personen.personenListe). */
export function topFacetten(z: MandatstraegerZeile): string[] {
  return [...new Set(z.kommunen.map(stadtFacetForName))];
}

function imPersoenlichenGebiet(z: MandatstraegerZeile, gebiet: Gebiet): boolean {
  if (gebiet === null) return true;
  return (
    z.kommunen.some((k) => istImGebietAuswahl(stadtFacetForName(k), memberFacetForName(k), gebiet)) ||
    (z.gemeinden ?? []).some((g) => istImGebietAuswahl("", g, gebiet))
  );
}

function suchfelder(z: MandatstraegerZeile): string[] {
  return [
    z.anzeige,
    z.fraktion ?? "",
    ...z.fraktionen,
    ...z.kommunen,
    ...(z.gemeinden ?? []),
    z.amt?.amt ?? "",
  ];
}

export function trifftSuche(z: MandatstraegerZeile, q: string): boolean {
  const woerter = q.trim().split(/\s+/).filter(Boolean);
  if (!woerter.length) return true;
  const felder = suchfelder(z);
  return woerter.every((w) => felder.some((h) => h && tolerantIncludes(h, w)));
}

function passt(
  z: MandatstraegerZeile,
  f: FilterZustand,
  ctx: FilterKontext,
  ohne: Rubrik | null,
): boolean {
  if (ohne !== "status") {
    const erlaubt = f.status.length ? f.status : (["amtierend", "gewaehlt"] as Status[]);
    if (!erlaubt.includes(z.status)) return false;
  }
  if (ohne !== "kommunen") {
    if (f.kommunen.length) {
      if (!topFacetten(z).some((t) => f.kommunen.includes(t))) return false;
    } else if (!f.ganzesGebiet && !imPersoenlichenGebiet(z, ctx.gebiet)) return false;
  }
  if (ohne !== "fraktionen" && f.fraktionen.length && !z.fraktionen.some((x) => f.fraktionen.includes(x)))
    return false;
  if (ohne !== "raenge" && f.raenge.length && !z.raenge.some((r) => f.raenge.includes(r))) return false;
  if (ohne !== "gremium" && f.gremium && !z.gremien.includes(f.gremium)) return false;
  if (ohne !== "merkmale") {
    for (const m of f.merkmale) {
      if (m === "foto" && !z.foto) return false;
      if (m === "kontakt" && !z.email && !z.telefon) return false;
      if (m === "beobachtet" && !ctx.beobachtet.has(z.id)) return false;
    }
  }
  return trifftSuche(z, f.q);
}

// Sortiert wird nach dem Nachnamen, wie bisher (lib/personen.personenListe).
function nachname(name: string): string {
  const teile = name.trim().split(/\s+/);
  return teile.length > 1 ? `${teile[teile.length - 1]} ${name}` : name;
}

export function nachNachname(a: MandatstraegerZeile, b: MandatstraegerZeile): number {
  return nachname(a.name).localeCompare(nachname(b.name), "de");
}

export function filtere(
  zeilen: readonly MandatstraegerZeile[],
  f: FilterZustand,
  ctx: FilterKontext,
): MandatstraegerZeile[] {
  return zeilen.filter((z) => passt(z, f, ctx, null)).sort(nachNachname);
}

export type Zaehler<T> = { wert: T; anzahl: number }[];

export type Facetten = {
  kommunen: Zaehler<string>;
  fraktionen: Zaehler<string>;
  raenge: Zaehler<number>;
  gremien: Zaehler<string>;
  status: Zaehler<Status>;
  merkmale: Zaehler<Merkmal>;
};

function zaehle<T extends string | number>(
  zeilen: readonly MandatstraegerZeile[],
  werte: (z: MandatstraegerZeile) => readonly T[],
): Zaehler<T> {
  const n = new Map<T, number>();
  for (const z of zeilen) for (const w of new Set(werte(z))) n.set(w, (n.get(w) ?? 0) + 1);
  return [...n]
    .map(([wert, anzahl]) => ({ wert, anzahl }))
    .sort((a, b) =>
      b.anzahl - a.anzahl ||
      (typeof a.wert === "number"
        ? (a.wert as number) - (b.wert as number)
        : String(a.wert).localeCompare(String(b.wert), "de")),
    );
}

export function facetten(
  zeilen: readonly MandatstraegerZeile[],
  f: FilterZustand,
  ctx: FilterKontext,
): Facetten {
  const ohne = (r: Rubrik) => zeilen.filter((z) => passt(z, f, ctx, r));
  return {
    kommunen: zaehle(ohne("kommunen"), topFacetten),
    fraktionen: zaehle(ohne("fraktionen"), (z) => z.fraktionen),
    raenge: zaehle(ohne("raenge"), (z) => z.raenge),
    gremien: zaehle(ohne("gremium"), (z) => z.gremien),
    status: zaehle(ohne("status"), (z) => [z.status]),
    merkmale: zaehle(ohne("merkmale"), (z) => [
      ...(z.foto ? (["foto"] as Merkmal[]) : []),
      ...(z.email || z.telefon ? (["kontakt"] as Merkmal[]) : []),
      ...(ctx.beobachtet.has(z.id) ? (["beobachtet"] as Merkmal[]) : []),
    ]),
  };
}
