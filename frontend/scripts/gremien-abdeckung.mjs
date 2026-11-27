// Wie viele Sitzungen finden ihr Gremium? Quote je Kommune.
//
// Die Mitglieder-Seitenspalte der Sitzungsseite haengt daran, dass der
// Gremiumsname aus `sitzungen.json` einen Eintrag in `gremien.json` trifft.
// Trifft er nicht, faellt die Kachel ohne Fehlermeldung weg — Probetal stand so
// bei 0 von 41 Sitzungen, ohne dass es jemandem auffiel. Diese Messung macht
// genau das sichtbar, und zwar JE KOMMUNE: der Gesamtschnitt verdeckt einen
// Totalausfall (80,4 % gesamt verbargen Probetal 0 %).
//
// Nutzt die echten Regeln aus lib/gremien.ts — kein zweiter Nachbau, der
// driften kann. Nach jedem Kommunen-Ausbau erneut fahren:
//
//   node --experimental-strip-types scripts/gremien-abdeckung.mjs
//
// Eine Kommune deutlich unter ihren Geschwistern ist nie Rauschen, sondern
// immer eine eigene Ursache: entweder schreibt die Sitzungsquelle den Namen
// anders (dann gehoert eine Regel in `gremiumKandidaten`), oder das Gremium
// fehlt im Index — so bei den Samtgemeinden, deren Kalender auch die Gremien
// der MITGLIEDSGEMEINDEN listet, waehrend `gremien.json` nur die
// Samtgemeinde-Ebene fuehrt.

import { buildGremiumLookup, matchGremium } from "../lib/gremien.ts";

const BASIS =
  process.env.GCS_PUBLIC_BASE ??
  `https://storage.googleapis.com/${process.env.GCS_BUCKET ?? "example-ratsmonitor-data"}`;

const hole = async (name) => {
  const res = await fetch(`${BASIS}/data/${name}`);
  if (!res.ok) throw new Error(`${name}: HTTP ${res.status}`);
  return res.json();
};

const [gremien, sitzungenRoh] = await Promise.all([hole("gremien.json"), hole("sitzungen.json")]);

const sitzungen = Array.isArray(sitzungenRoh)
  ? sitzungenRoh
  : Object.values(sitzungenRoh).flatMap((v) => (Array.isArray(v) ? v : []));

const lookups = new Map(
  Object.entries(gremien).map(([slug, liste]) => [slug, buildGremiumLookup(liste)]),
);

const gesamt = new Map();
const treffer = new Map();
const ungemappt = new Map();
for (const s of sitzungen) {
  const slug = s.slug ?? s.kommune ?? "?";
  gesamt.set(slug, (gesamt.get(slug) ?? 0) + 1);
  const lookup = lookups.get(slug);
  if (lookup && matchGremium(lookup, s.gremium, s.kommune)) {
    treffer.set(slug, (treffer.get(slug) ?? 0) + 1);
  } else if (s.gremium) {
    if (!ungemappt.has(slug)) ungemappt.set(slug, new Set());
    ungemappt.get(slug).add(s.gremium);
  }
}

const summe = (m) => [...m.values()].reduce((a, b) => a + b, 0);
const T = summe(gesamt);
const H = summe(treffer);
console.log(`\nGesamt ${H}/${T} = ${((100 * H) / T).toFixed(1)} %  (${gesamt.size} Kommunen)\n`);

const zeilen = [...gesamt.entries()]
  .map(([slug, n]) => ({ slug, n, h: treffer.get(slug) ?? 0 }))
  .map((z) => ({ ...z, quote: (100 * z.h) / z.n }))
  .sort((a, b) => a.quote - b.quote);

for (const z of zeilen) {
  const marke = z.quote === 100 ? "  " : z.quote < 60 ? "!!" : " ·";
  console.log(`${marke} ${z.slug.padEnd(22)} ${String(z.h).padStart(4)}/${String(z.n).padStart(4)} = ${z.quote.toFixed(1).padStart(5)} %`);
}

console.log("\nUngemappte Gremiumsnamen (je Kommune bis 5):");
for (const z of zeilen.filter((x) => x.quote < 100)) {
  const namen = [...(ungemappt.get(z.slug) ?? [])].slice(0, 5);
  if (namen.length) console.log(`  ${z.slug}: ${namen.map((n) => `„${n}"`).join(", ")}`);
}
