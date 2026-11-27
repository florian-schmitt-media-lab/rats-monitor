// Die Suche der Mandatsträger-Seite erkennt im Getippten Kommune, Fraktion und
// Amt und bietet sie als Filter an („cdu bram vorsitz"). Sie setzt nichts von
// selbst: ein Name kann wie eine Kommune klingen. Das ist Namensabgleich, keine
// Fachregel; welche Fraktionen und Kommunen es gibt, kommt aus dem Teil.

import { foldAccents, foldUmlaut } from "./personen";

export type Vorschlag =
  | { rubrik: "kommune"; wort: string; label: string; wert: string }
  | { rubrik: "fraktion"; wort: string; label: string; wert: string }
  | { rubrik: "amt"; wort: string; label: string; raenge: number[] };

export type Angebot = { kommunen: readonly string[]; fraktionen: readonly string[] };

const falten = (s: string) => [foldUmlaut(s), foldAccents(s)];

function faengtAn(h: string, w: string): boolean {
  const [hu, ha] = falten(h);
  const [wu, wa] = falten(w);
  return hu.startsWith(wu) || ha.startsWith(wa);
}

function gleich(h: string, w: string): boolean {
  const [hu, ha] = falten(h);
  const [wu, wa] = falten(w);
  return hu === wu || ha === wa;
}

// Ämter nach Wortanfang, das Genauere zuerst. Ränge aus aemter.py.
const AEMTER: { muster: RegExp; label: string; raenge: number[] }[] = [
  { muster: /^fraktionsvorsitz/, label: "Fraktionsvorsitz", raenge: [4] },
  { muster: /^ausschussvorsitz/, label: "Ausschussvorsitz", raenge: [5] },
  {
    muster: /^(ratsvorsitz|buergervorsteher|kreispraesident|kreistagsvorsitz)/,
    label: "Ratsvorsitz",
    raenge: [3],
  },
  { muster: /^(stellv|stv\b)/, label: "Stellvertretung", raenge: [2] },
  {
    muster: /^(oberbuergermeist|buergermeist|ortsbuergermeist|landrat|landraetin|ortsvorsteh|amtsvorsteh|amtsdirektor)/,
    label: "Bürgermeister, Landrat",
    raenge: [1],
  },
  { muster: /^vorsitz/, label: "Vorsitz (Rat, Fraktion, Ausschuss)", raenge: [3, 4, 5] },
];

// „Samtgemeinde Lindental" soll auch auf „lindental" antworten.
function namensWoerter(kommune: string): string[] {
  return [kommune, ...kommune.split(/\s+/).slice(1)];
}

export function erkenne(q: string, angebot: Angebot): Vorschlag[] {
  const out: Vorschlag[] = [];
  for (const wort of q.trim().split(/\s+/).filter(Boolean)) {
    const fraktion = angebot.fraktionen.find(
      (f) => gleich(f, wort) || (wort.length >= 4 && faengtAn(f, wort)),
    );
    if (fraktion) {
      out.push({ rubrik: "fraktion", wort, label: fraktion, wert: fraktion });
      continue;
    }
    const amt = AEMTER.find((a) => a.muster.test(foldUmlaut(wort)));
    if (amt) {
      out.push({ rubrik: "amt", wort, label: amt.label, raenge: amt.raenge });
      continue;
    }
    if (wort.length < 3) continue;
    for (const k of angebot.kommunen) {
      if (namensWoerter(k).some((n) => faengtAn(n, wort))) {
        out.push({ rubrik: "kommune", wort, label: k, wert: k });
      }
    }
  }
  return out;
}
