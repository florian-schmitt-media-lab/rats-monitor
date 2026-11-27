import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Kopplungs-Test für die Variable-Font-Typografie in `app/globals.css`.
 *
 * Das Warum sieht man dem CSS nicht an: `font-variation-settings` ist eine
 * **vererbte** Low-Level-Eigenschaft und schlägt `font-weight`. Wer am `body`
 * die Achse `"wght"` festnagelt, vererbt sie an JEDES Kind — ab da ist jedes
 * `font-weight:600/650/700` im ganzen Frontend wirkungslos, auch das
 * `<strong>` in den Kurzzusammenfassungen. Genau dieser Fehler stand hier bis
 * 2026-08-18 (`font-variation-settings:"opsz" 9, "wght" 400`) und machte die
 * Hervorhebungen unsichtbar.
 *
 * Regel: Am `body` steht nur die Optical Size. Das Gewicht setzt immer
 * `font-weight`, und zwar nur auf die Schnitte 400/500/600/700/900. Für
 * Hervorhebungen im Fließtext gilt Regular → **Bold 700**; ein Zwischenwert
 * wie 650 ist nicht klar unterscheidbar.
 */
// Kommentare raus: sie erklaeren die Regel oft im Wortlaut ("wght") und
// dürfen den Test nicht auslösen.
const CSS = readFileSync(join(process.cwd(), "app", "globals.css"), "utf8").replace(
  /\/\*[\s\S]*?\*\//g,
  ""
);

function block(selektor: string): string {
  // Erster Regelblock zu genau diesem Selektor (Selektor am Zeilenanfang).
  const re = new RegExp(
    `(^|\\n)\\s*${selektor.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\s*\\{([^}]*)\\}`
  );
  const m = CSS.match(re);
  expect(m, `Regelblock \`${selektor}\` nicht gefunden`).toBeTruthy();
  return m![2];
}

describe("globals.css — Variable Font", () => {
  it("nagelt am body die Gewichtsachse nicht fest", () => {
    const body = block("body");
    expect(body).toContain("font-variation-settings");
    expect(body).toContain('"opsz" 9');
    // Ein "wght" hier vererbt sich und macht jedes font-weight im Frontend tot.
    expect(body).not.toContain('"wght"');
  });

  it("setzt kein font-variation-settings mit wght-Achse", () => {
    const treffer = [...CSS.matchAll(/font-variation-settings:[^;]*;/g)].map((m) => m[0]);
    expect(treffer.length).toBeGreaterThan(0);
    for (const t of treffer) expect(t).not.toContain('"wght"');
  });

  it("hebt <strong> in der Kurzzusammenfassung im Bold-Schnitt hervor", () => {
    expect(block(".sum-text strong")).toContain("font-weight:700");
  });

  it("nutzt nur freigegebene Schriftschnitte", () => {
    const erlaubt = new Set(["400", "500", "600", "700", "900", "inherit", "normal", "bold"]);
    const verstoesse = [...CSS.matchAll(/font-weight:\s*([a-z0-9]+)/g)]
      .map((m) => m[1])
      .filter((w) => !erlaubt.has(w));
    expect(verstoesse).toEqual([]);
  });
});
