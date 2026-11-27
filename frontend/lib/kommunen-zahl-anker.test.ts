import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Anker-Test: Eine Kommunen-Zahl entsteht nur in lib/kommunen-zahl.ts.
 *
 * Bis 2026-09-23 stand die Zahl an mehreren Stellen in mehreren Fassungen:
 * erst „14", „20" und zweimal ein hartkodiertes „18" (bis 2026-08-13), dann
 * „60" auf der Anmeldeseite (alle Gebiete) neben „20 Kommunen im Bestand" auf
 * Heute (nur das eigene Gebiet, aber nicht so beschriftet), und in der
 * Nutzungs-Statistik weiter „von 18". Jede Fassung für sich war einmal
 * richtig; auseinander liefen sie, weil jede Ansicht selbst gezählt hat.
 *
 * Dieser Test hält die Regel fest, statt sie nur zu beschreiben:
 *   1. `countKommunen` ruft nur lib/kommunen-zahl.ts auf; alle anderen gehen
 *      über dessen benannte Funktionen (gesamt, je Gebiet, Portale).
 *   2. Keine Zahl vor „Kommunen" im Quelltext: sie veraltet mit der nächsten
 *      erfassten Kommune, ohne dass es jemand merkt.
 *   3. Keine Konstante `KOMMUNEN… = <Zahl>` (so stand „18" in der Statistik).
 */
const WURZEL = process.cwd();
const ORDNER = ["app", "lib"];
const ERLAUBT_COUNT = new Set(["lib/kommunen-zahl.ts", "lib/filter-sort.ts"]);
// Der Changelog erzählt Geschichte („13 Kommunen kommen dazu"): Eine Zahl dort
// beschreibt einen Tag, nicht den Bestand, und darf deshalb stehen bleiben.
const ERLAUBT_ZAHL = new Set(["lib/changelog.ts"]);

function quellen(dir: string): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir)) {
    const pfad = join(dir, name);
    if (statSync(pfad).isDirectory()) out.push(...quellen(pfad));
    else if (/\.(ts|tsx)$/.test(name) && !/\.test\.tsx?$/.test(name)) out.push(pfad);
  }
  return out;
}

/** Quelltext ohne Kommentare: Die erklären die Regel oft mit Beispielzahlen. */
function ohneKommentare(code: string): string {
  return code
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:"'`])\/\/.*$/gm, "$1");
}

const DATEIEN = ORDNER.flatMap((o) => quellen(join(WURZEL, o))).map((pfad) => ({
  rel: relative(WURZEL, pfad),
  code: ohneKommentare(readFileSync(pfad, "utf8")),
}));

describe("Kommunen-Zahl: eine Quelle", () => {
  it("findet überhaupt Quelltext (sonst prüfte der Test nichts)", () => {
    expect(DATEIEN.length).toBeGreaterThan(50);
  });

  it("zählt Kommunen nur in lib/kommunen-zahl.ts", () => {
    const verstoesse = DATEIEN.filter(
      (d) => !ERLAUBT_COUNT.has(d.rel) && /\bcountKommunen\b/.test(d.code),
    ).map((d) => d.rel);
    expect(verstoesse, "statt countKommunen: lib/kommunen-zahl.ts").toEqual([]);
  });

  it("schreibt keine Kommunen-Zahl fest in den Quelltext", () => {
    const verstoesse = DATEIEN.filter((d) => !ERLAUBT_ZAHL.has(d.rel)).flatMap((d) =>
      [...d.code.matchAll(/\b\d+\s+(Kommunen|Portale)\b/g)].map((m) => `${d.rel}: „${m[0]}"`),
    );
    expect(verstoesse).toEqual([]);
  });

  it("führt keine Zahl-Konstante für Kommunen", () => {
    const verstoesse = DATEIEN.flatMap((d) =>
      [...d.code.matchAll(/\bKOMMUNEN\w*\s*=\s*\d/g)].map((m) => `${d.rel}: ${m[0]}`),
    );
    expect(verstoesse).toEqual([]);
  });
});
