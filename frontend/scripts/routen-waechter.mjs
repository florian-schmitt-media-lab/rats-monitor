// Routen-Wächter: letzter Schritt von `pnpm build` (package.json). Liest die
// Build-Manifeste und bricht ab, wenn eine Seite still dynamisch geworden ist.
// Logik und Begründung: lib/routen-waechter.ts; Erwartung: lib/routen-erwartung.ts.
//
//   node --experimental-strip-types scripts/routen-waechter.mjs

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { DETAILSEITEN } from "../lib/detailseiten.ts";
import { ERLAUBT_DYNAMISCH, ERWARTET_ISR } from "../lib/routen-erwartung.ts";
import { klassifiziere, pruefe } from "../lib/routen-waechter.ts";

const NEXT = join(import.meta.dirname, "..", ".next");
const lies = (name) => JSON.parse(readFileSync(join(NEXT, name), "utf8"));

const klassen = klassifiziere(lies("app-path-routes-manifest.json"), lies("prerender-manifest.json"));
const { verstoesse, zeilen } = pruefe(klassen, {
  erwartetIsr: [...ERWARTET_ISR, ...DETAILSEITEN],
  erlaubtDynamisch: ERLAUBT_DYNAMISCH,
});

console.log(`Routen-Wächter: ${klassen.size} Routen (○ statisch, ● ISR, ƒ dynamisch)`);
for (const z of zeilen) console.log(`  ${z}`);
if (verstoesse.length) {
  console.error(`\nRouten-Wächter: ${verstoesse.length} Verstoß/Verstöße, Build abgebrochen:`);
  for (const v of verstoesse) console.error(`  ✗ ${v}`);
  process.exit(1);
}
console.log("Routen-Wächter: ok");
