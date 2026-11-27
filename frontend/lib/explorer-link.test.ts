import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { alteExplorerLinkUmleitungen } from "./explorer-link";
import { FILTER_PARAMS } from "./url-state";

// Der Explorer lag bis zum Umbau auf „/". Sein Filterzustand steckt in der
// Query und ist damit faktisch eine öffentliche Schnittstelle: In Feedback-
// Mails, Chat-Nachrichten und Lesezeichen der Redaktion liegen geteilte Links
// der Form /?q=Windpark&stadt=Melle. Die dürfen nicht auf einer Heute-Ansicht
// landen, die von q und stadt nichts weiß.
describe("alteExplorerLinkUmleitungen", () => {
  const regeln = alteExplorerLinkUmleitungen();

  it("leitet für JEDEN Filter-Parameter von / auf den Explorer um", () => {
    const schluessel = regeln.map((r) => r.has[0].key);
    expect(schluessel.sort()).toEqual([...FILTER_PARAMS].sort());
    for (const r of regeln) {
      expect(r.source).toBe("/");
      expect(r.destination).toBe("/explorer");
      // Die Query reist bei einem Redirect von selbst mit (redirects.md).
      expect(r.permanent).toBe(false);
    }
  });

  it("greift nur bei einem nicht-leeren Wert", () => {
    // `/?q=` ist kein geteilter Rechercheschritt; die Seite blieb dort bisher stehen.
    for (const r of regeln) expect(new RegExp(`^${r.has[0].value}$`).test("")).toBe(false);
  });
});

// Die Umleitung lag bis 2026-09-24 in der Seite selbst (`await searchParams`).
// Das machte „/" still zur dynamischen Route: jeder Aufruf ein Server-Render
// über ~50 MB Index, auf kalter Instanz 3,9 s bis zum ersten Byte, warm 1,2 s,
// und das auf der Seite, auf der jeder Besuch beginnt. Ohne searchParams ist
// sie ISR und kommt aus dem CDN.
describe("Die Startseite bleibt ISR", () => {
  const src = readFileSync(join(__dirname, "..", "app", "page.tsx"), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/^\s*\/\/.*$/gm, "");

  it("liest keine Anfrage-Daten", () => {
    expect(src).not.toMatch(/searchParams|cookies\(|headers\(/);
    expect(src).not.toMatch(/export const dynamic\b/);
    expect(src).toMatch(/export const revalidate = 300;/);
  });

  it("der Revalidate-Webhook bricht auch ihren Cache", () => {
    const route = readFileSync(join(__dirname, "..", "app", "api", "revalidate", "route.ts"), "utf8");
    expect(route).toMatch(/revalidatePath\("\/"\)/);
  });

  it("die Umleitungen stehen in next.config.ts", () => {
    const cfg = readFileSync(join(__dirname, "..", "next.config.ts"), "utf8");
    expect(cfg).toMatch(/\.\.\.alteExplorerLinkUmleitungen\(\)/);
  });
});
