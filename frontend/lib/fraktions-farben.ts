// Farbe einer Fraktion in Sitzbalken und Halbrund. Schlüssel sind die
// normalisierten Fraktionen aus Python (`fraktionen_norm`, `fraktion_key`);
// die Werte stehen als Tokens `--frak-*` in globals.css (hell und dunkel).
// Neben der Farbe steht immer der Name: die Farbe allein trägt keine Aussage.
//
// Welche Parteien eine Gruppe nennt (`parteien`) und welcher Partei ein
// Mitglied angehört (`partei`, ggf. `partei_erschlossen`), entscheidet Python
// (`fraktion_norm.parteien_in`, `raete._parteien_erschliessen`); hier wird
// daraus nur die Farbe.

import type { RatFraktion, RatMitglied } from "./mandatstraeger";

const FARBE: Record<string, string> = {
  CDU: "cdu",
  CSU: "cdu",
  SPD: "spd",
  Grüne: "gruene",
  FDP: "fdp",
  Linke: "linke",
  AfD: "afd",
  Volt: "volt",
  SSW: "ssw",
  BSW: "bsw",
  "Freie Wähler": "fw",
};

/** Farbe einer Fraktion; eine Gruppe trägt die der ersten Partei ihres Namens, die eine hat. */
export function fraktionsFarbe(key: string | null | undefined, parteien?: readonly string[]): string {
  const name = (key && FARBE[key]) || parteien?.map((p) => FARBE[p]).find(Boolean);
  return `var(--frak-${name || "andere"})`;
}

type Fraktion = Pick<RatFraktion, "key" | "sitze" | "parteien">;
type Mitglied = Pick<RatMitglied, "fraktion_key" | "fraktion" | "partei" | "partei_erschlossen">;

const blockVon = (m: Mitglied) => m.fraktion_key ?? m.fraktion ?? "";

function mitgliederNachPartei(f: Fraktion, mitglieder: readonly Mitglied[]): Mitglied[] {
  // Die Parteien des Namens in ihrer Reihenfolge, dann andere (etwa
  // „parteilos"), Mitglieder ohne Angabe zuletzt; gleiche Partei bleibt beisammen.
  const genannt = f.parteien ?? [];
  const rang = (m: Mitglied) => {
    if (!m.partei) return genannt.length + 1;
    const i = genannt.indexOf(m.partei);
    return i < 0 ? genannt.length : i;
  };
  return mitglieder
    .filter((m) => blockVon(m) === f.key)
    .sort((a, b) => rang(a) - rang(b) || (a.partei ?? "").localeCompare(b.partei ?? "", "de"));
}

/**
 * Die Sitzfarben des Halbrunds in Blockreihenfolge: jeder Sitz in der Partei
 * seines Mitglieds, ohne Angabe in der Farbe seiner Fraktion. Fehlen einem
 * Block Mitglieder (Sitze ohne Zeile), füllt die Fraktionsfarbe auf.
 */
export function sitzFarben(fraktionen: readonly Fraktion[], mitglieder: readonly Mitglied[]): string[] {
  return fraktionen.flatMap((f) => {
    const block = fraktionsFarbe(f.key, f.parteien);
    const sortiert = mitgliederNachPartei(f, mitglieder);
    // Kennt eine Gruppe die Partei einiger Mitglieder, ist die der übrigen
    // offen: neutral statt in der ersten Partei des Namens (die Sitzzahl
    // wäre sonst geraten). Ohne jede Angabe trägt die Gruppe ihre Farbe.
    const ohne = (f.parteien?.length ?? 0) >= 2 && sortiert.some((m) => m.partei) ? OHNE_ANGABE : block;
    const je = sortiert.map((m) => (m.partei ? fraktionsFarbe(m.partei) : ohne));
    return Array.from({ length: f.sitze }, (_, i) => je[i] ?? block);
  });
}

/** Sitze einer Gruppe, deren Partei offen ist, obwohl andere Mitglieder eine tragen. */
export const OHNE_ANGABE = "var(--frak-andere)";

export type ParteiAnteil = { partei: string | null; sitze: number; erschlossen: boolean };

/**
 * Wie sich eine Gruppe auf Parteien verteilt, für die Legende. Leer, wenn der
 * Block keine Gruppe ist oder keines seiner Mitglieder eine Partei trägt;
 * Mitglieder ohne Angabe stehen am Ende als `partei: null`.
 */
export function parteienDerGruppe(f: Fraktion, mitglieder: readonly Mitglied[]): ParteiAnteil[] {
  if ((f.parteien?.length ?? 0) < 2) return [];
  const block = mitgliederNachPartei(f, mitglieder);
  if (!block.some((m) => m.partei)) return [];
  const out: ParteiAnteil[] = [];
  for (const m of block) {
    const partei = m.partei ?? null;
    const letzte = out.at(-1);
    if (letzte && letzte.partei === partei) {
      letzte.sitze++;
      letzte.erschlossen ||= !!m.partei_erschlossen;
    } else out.push({ partei, sitze: 1, erschlossen: !!m.partei_erschlossen });
  }
  return out;
}
