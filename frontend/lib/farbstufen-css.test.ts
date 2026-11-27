import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Kopplungs-Test für die Farbstufen in `app/globals.css`.
 *
 * Im Hellmodus trennen Schatten und Rand die Ebenen (Systemgrau, weiße Karte,
 * weißes Feld); die Helligkeit allein liegt dort nur 1,12 : 1 auseinander. Im
 * Dunkelmodus fällt der Schatten weg — ein schwarzer Schatten auf fast Schwarz
 * ist unsichtbar. Dort muss die Helligkeit die Ebenen tragen. Bis 2026-09-23
 * lagen Fläche, Karte und Eingabefeld je nur 1,09 : 1 auseinander und die
 * Kopfleiste 1,03 : 1 über der Fläche: Rückmeldung aus der Redaktion, im
 * Dunkelmodus gebe es „kaum Hierarchie".
 *
 * Kontrast nach WCAG 2.1 (relative Luminanz).
 */
const CSS = readFileSync(join(process.cwd(), "app", "globals.css"), "utf8").replace(
  /\/\*[\s\S]*?\*\//g,
  ""
);

type Tokens = Record<string, string>;

function tokens(selektor: string): Tokens {
  const esc = selektor.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const re = new RegExp(`(?:^|\\n|\\{|\\})\\s*${esc}\\s*\\{([^}]*)\\}`, "g");
  // Der Block mit den Rollen-Tokens (es gibt je Selektor weitere Blöcke,
  // z.B. `:root:not([data-theme]) .city`, die aber anders heißen).
  const block = [...CSS.matchAll(re)].map((m) => m[1]).find((b) => /--bg\s*:/.test(b));
  expect(block, `kein Rollen-Block \`${selektor}\``).toBeTruthy();
  const out: Tokens = {};
  for (const m of block!.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) out[m[1]] = m[2].trim();
  return out;
}

const HELL = tokens(":root");
const DUNKEL_AUTO = tokens(":root:not([data-theme])");
const DUNKEL_MANUELL = tokens(':root[data-theme="dark"]');

function farbe(t: Tokens, name: string): string {
  let wert = t[name] ?? HELL[name];
  for (let i = 0; i < 5 && wert?.startsWith("var("); i++) {
    const ref = wert.match(/^var\((--[\w-]+)\)$/)![1];
    wert = t[ref] ?? HELL[ref];
  }
  if (/^#[0-9a-f]{3}$/i.test(wert)) wert = "#" + [...wert.slice(1)].map((c) => c + c).join("");
  expect(wert, `${name} nicht auflösbar`).toMatch(/^#[0-9a-f]{6}$/i);
  return wert.toUpperCase();
}

function luminanz(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const lin = (c: number) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}

function kontrast(a: string, b: string): number {
  const [hi, lo] = [luminanz(a), luminanz(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

describe("globals.css — Farbstufen im Dunkelmodus", () => {
  it("hält Auto- und manuellen Dunkel-Block deckungsgleich", () => {
    expect(DUNKEL_MANUELL).toEqual(DUNKEL_AUTO);
  });

  it("trennt Fläche, Karte und Eingabefeld sichtbar", () => {
    const bg = farbe(DUNKEL_AUTO, "--bg");
    const panel = farbe(DUNKEL_AUTO, "--panel");
    const feld = farbe(DUNKEL_AUTO, "--control-bg");
    expect(kontrast(panel, bg)).toBeGreaterThanOrEqual(1.2);
    expect(kontrast(feld, panel)).toBeGreaterThanOrEqual(1.2);
  });

  it("trägt die Kopfleiste in derselben Markenfarbe wie im Hellmodus", () => {
    expect(farbe(DUNKEL_AUTO, "--head-bg")).toBe(farbe(HELL, "--marke-dunkelblau"));
    expect(farbe(HELL, "--head-bg")).toBe(farbe(HELL, "--marke-dunkelblau"));
  });

  it("hält weiße Schrift auf der Kopfleiste bei WCAG AA", () => {
    expect(kontrast("#FFFFFF", farbe(HELL, "--head-bg"))).toBeGreaterThanOrEqual(4.5);
    expect(kontrast(farbe(HELL, "--traeger-hl"), farbe(HELL, "--traeger"))).toBeGreaterThanOrEqual(4.5);
  });

  it("setzt Überschrift und Fließtext klar voneinander ab", () => {
    const panel = farbe(DUNKEL_AUTO, "--panel");
    const titel = kontrast(farbe(DUNKEL_AUTO, "--ink"), panel);
    const fliess = kontrast(farbe(DUNKEL_AUTO, "--ink-soft"), panel);
    expect(titel - fliess).toBeGreaterThanOrEqual(5);
  });
});

describe("globals.css — Grautext bleibt lesbar", () => {
  it.each([
    ["hell", HELL],
    ["dunkel", DUNKEL_AUTO],
  ])("hält im Modus %s WCAG AA auf Karte und Eingabefeld", (_, t) => {
    const muted = farbe(t, "--muted");
    expect(kontrast(muted, farbe(t, "--panel"))).toBeGreaterThanOrEqual(4.5);
    expect(kontrast(muted, farbe(t, "--control-bg"))).toBeGreaterThanOrEqual(4.5);
  });
});
