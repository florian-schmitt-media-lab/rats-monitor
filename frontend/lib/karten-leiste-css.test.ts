import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Vertrag zwischen VorlageCard und app/globals.css: Bei aufgeklapptem PDF klebt
 * nur die schmale Knopfleiste, nicht mehr der ganze Kartenkopf. Bis 2026-09-24
 * klebte der Kopf samt Kurzzusammenfassung und belegte über dem PDF rund ein
 * Drittel der Bildschirmhöhe (Mockup mockups/vorlage-pdf-platz-varianten.html,
 * Variante B).
 */
const CSS = readFileSync(join(process.cwd(), "app", "globals.css"), "utf8").replace(
  /\/\*[\s\S]*?\*\//g,
  ""
);

function regeln(selektor: string): string {
  const esc = selektor.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const re = new RegExp(`(?:^|\\n|\\}|,)\\s*${esc}\\s*(?:,[^{]*)?\\{([^}]*)\\}`, "g");
  return [...CSS.matchAll(re)].map((m) => m[1]).join("\n");
}

describe("klebende Knopfleiste der Vorlagen-Karte", () => {
  it("der Kartenkopf klebt nicht mehr", () => {
    expect(regeln(".card.is-expanded .card-head")).not.toMatch(/position\s*:\s*sticky/);
  });

  it("die Leiste klebt direkt unter der Kopfleiste und im Explorer unter der Filterleiste", () => {
    const r = regeln(".is-expanded > .card-leiste");
    expect(r).toMatch(/position\s*:\s*sticky/);
    // `--filter-hoehe` setzt nur der Explorer; überall sonst gilt der Fallback 0.
    expect(r).toMatch(/top\s*:\s*calc\(\s*var\(--kopf-hoehe\)\s*\+\s*var\(--filter-hoehe,\s*0px\)\s*\)/);
  });

  it("die klebende Leiste trägt eine zarte Markenfläche statt Weiß", () => {
    // Beim Kleben liegt die Leiste über dem weißen PDF und verschwamm damit;
    // Pastellblau (Rolle --accent-soft) hebt sie ab.
    // `leiste-angeheftet`, nicht `leiste-klebt`: Letztere hängt am offenen PDF,
    // die Leiste klebt aber auch, wenn nur Anlagen/Beratungsfolge offen sind.
    expect(regeln(".leiste-angeheftet > .card-leiste")).toMatch(/background\s*:\s*var\(--accent-soft\)/);
  });
});

/**
 * Vertrag für die Beratungsfolge als rechte Spalte der Vorlagen-Karte
 * (BeratungsSpalte, Entwurf mockups/src/explorer-rechte-spalte/variante-1.html).
 */
describe("Beratungsfolge rechts in der Vorlagen-Karte", () => {
  it("die Karte misst sich selbst, damit der Umbruch auch bei großer Textstufe stimmt", () => {
    expect(regeln(".vorlage-karte")).toMatch(/container\s*:\s*karte\s*\/\s*inline-size/);
    expect(CSS).toMatch(/@container\s+karte\s*\(\s*max-width\s*:\s*760px\s*\)/);
  });

  it("bei offenem PDF klebt die Spalte neben dem PDF unter Kopf- und Filterleiste", () => {
    const r = regeln(".karte-pdf-offen .bs-voll");
    expect(r).toMatch(/position\s*:\s*sticky/);
    expect(r).toMatch(/top\s*:\s*calc\(\s*var\(--kopf-hoehe\)\s*\+\s*var\(--filter-hoehe,\s*0px\)\s*\+\s*12px\s*\)/);
  });

  it("die klebende Leiste reicht nur über die linke Spalte", () => {
    expect(regeln(".karte-links.is-expanded > .card-leiste")).toMatch(/margin-right\s*:\s*0/);
  });

  it("ein offenes Panel liegt über der nächsten Karte", () => {
    // Die Container-Abfrage macht jede Karte zum eigenen Stapelkontext; ohne
    // Anheben läge ein über die Kartenunterkante ragendes Panel darunter.
    expect(regeln(".vorlage-karte:has(.ga-panel, .leiste-kurz-panel)")).toMatch(/z-index\s*:\s*[1-9]/);
  });

  it("eine einzelne Station bleibt in der schmalen Karte ganz sichtbar statt hinter einer Zeile", () => {
    // Sonst wären Gremium, Kalender und Abo dort unerreichbar: die Zeile hat
    // nichts zum Aufklappen und ist deshalb kein Knopf (Codex-Befund).
    expect(regeln(".bs-spalte.is-einzeln .bs-voll")).toMatch(/display\s*:\s*block/);
    expect(regeln(".bs-spalte.is-einzeln .bs-kurz")).toMatch(/display\s*:\s*none/);
  });
});
