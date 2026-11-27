import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Kopplungs-Test für die Hervorhebung des „Anpassen"-Blocks in
 * `app/globals.css`.
 *
 * Das Warum sieht man dem CSS nicht an: Auf dem Anlege- und dem
 * Bearbeiten-Bildschirm ist „Anpassen" das Feld, wegen dessen man überhaupt
 * da ist — dort sagt man in eigenen Worten, was anders werden soll. Zwischen
 * vier gleich aussehenden weißen Blöcken ging es unter.
 *
 * Zwei Regeln, die nicht aus dem Code folgen:
 *
 * 1. **Pastell mit dunkler Akzentfarbe, nicht Rot.** Rot ist im Ratsmonitor
 *    ausschließlich Signalfarbe (ungelesen, „dein Thema"); ein roter Rahmen um
 *    ein Eingabefeld läse sich wie ein Fehler. Pastellgrund mit Schrift in
 *    der Akzentfarbe ist dagegen eine der Basis-Kombinationen der Marke
 *    (docs/marke-und-css.md).
 * 2. **Nur Rollen-Tokens, keine Markenwerte.** Im übrigen CSS kommen
 *    ausschließlich die Rollen vor (`--accent`, `--accent-soft`); ein
 *    hartkodierter Hexwert überlebt keinen Rebrand und bricht außerdem den
 *    Dunkelmodus, wo dieselbe Rolle einen anderen Wert trägt.
 */
const CSS = readFileSync(join(process.cwd(), "app", "globals.css"), "utf8").replace(
  /\/\*[\s\S]*?\*\//g,
  ""
);

function block(selektor: string): string {
  const start = CSS.indexOf(`\n${selektor}`);
  expect(start, `Selektor ${selektor} fehlt in globals.css`).toBeGreaterThan(-1);
  const auf = CSS.indexOf("{", start);
  const zu = CSS.indexOf("}", auf);
  return CSS.slice(auf + 1, zu);
}

describe("Hervorhebung des Anpassen-Blocks", () => {
  it("trägt einen Pastellgrund und eine Kante in der Akzentfarbe", () => {
    const regeln = block(".tm-anpassen-block");
    expect(regeln).toContain("var(--accent-soft)");
    expect(regeln).toContain("var(--accent)");
  });

  it("hebt auch die Überschrift auf die Akzentfarbe", () => {
    // Sonst bliebe sie im gedeckten Grauton der übrigen Blöcke stehen und der
    // hervorgehobene Kasten sähe aus wie ein Versehen.
    expect(block(".tm-anpassen-block .abo-h2")).toContain("var(--accent)");
  });

  it("benutzt NIE die Signalfarbe", () => {
    // Rot heißt in dieser App „Achtung" oder „für dich neu". Ein Eingabefeld,
    // das man benutzen SOLL, darf nicht wie ein Fehler aussehen.
    const regeln = block(".tm-anpassen-block") + block(".tm-anpassen-block .abo-h2");
    expect(regeln).not.toContain("--signal");
  });

  it("nennt keine Markenwerte direkt", () => {
    // Rollen statt Hexwerte: sonst bricht der Dunkelmodus, der dieselben
    // Rollen anders belegt.
    expect(block(".tm-anpassen-block")).not.toMatch(/#[0-9a-fA-F]{3,8}/);
  });
});
