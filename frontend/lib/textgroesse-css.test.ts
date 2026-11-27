import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { TEXTGROESSE_OPTIONS, textgroesseToAttr } from "./textgroesse";

/**
 * Kopplungs-Test zwischen der Textgröße (lib/textgroesse.ts) und app/globals.css.
 *
 * Die Stufen sind in TS nur Namen; welcher Zoom-Faktor zu einer Stufe gehört,
 * steht allein im CSS (`html[data-textgroesse=…] { --zoom: … }`). Dieser Test
 * hält die beiden Hälften zusammen und pinnt die Regeln, die man dem CSS nicht
 * ansieht:
 *
 * - Die Kopfleiste schrumpft über CONTAINER-Queries, nicht über Media-Queries.
 *   `zoom` ändert die Fensterbreite nicht, die eine Media-Query sieht — bei
 *   „Sehr groß" griffen ihre Schwellen viel zu spät und die Leiste würde
 *   abgeschnitten. Container-Queries messen die Leiste in ihren eigenen
 *   Layout-Pixeln (CSSWG-Beschluss zu csswg-drafts#10268, 2024-06) und gelten
 *   deshalb bei jeder Stufe.
 * - Der „Ansicht"-Knopf wird nie versteckt: wer „Sehr groß" wählt, muss den
 *   Weg zurück immer sehen.
 * - Die PDF-Seiten rechnen den Zoom heraus und bleiben quellentreu 1:1.
 */
const CSS = readFileSync(join(process.cwd(), "app", "globals.css"), "utf8").replace(
  /\/\*[\s\S]*?\*\//g,
  ""
);

function bloecke(selektor: string): string[] {
  const esc = selektor.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const re = new RegExp(`(?:^|\\n|\\})\\s*${esc}\\s*\\{([^}]*)\\}`, "g");
  return [...CSS.matchAll(re)].map((m) => m[1]);
}

function zoomVon(selektor: string): number {
  const treffer = bloecke(selektor)
    .map((b) => b.match(/--zoom:\s*([\d.]+)/))
    .filter(Boolean);
  expect(treffer.length, `kein --zoom in \`${selektor}\``).toBe(1);
  return parseFloat(treffer[0]![1]);
}

/** Inhalt aller @media-Blöcke mit max-width (eine Verschachtelungsebene). */
function mediaMaxWidthInhalte(): string[] {
  const out: string[] = [];
  const re = /@media[^{]*max-width[^{]*\{/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(CSS))) {
    let tiefe = 1;
    let i = m.index + m[0].length;
    const start = i;
    while (i < CSS.length && tiefe > 0) {
      if (CSS[i] === "{") tiefe++;
      else if (CSS[i] === "}") tiefe--;
      i++;
    }
    out.push(CSS.slice(start, i - 1));
  }
  return out;
}

describe("globals.css — Textgröße", () => {
  it("skaliert die Seite über --zoom, Mittel ist der Basis-Zoom", () => {
    const html = bloecke("html").join("");
    expect(html).toMatch(/zoom:\s*var\(--zoom\)/);
    expect(zoomVon("html")).toBe(1.1);
  });

  it("hat für jede Stufe außer Mittel einen eigenen Zoom, streng steigend", () => {
    const faktoren = TEXTGROESSE_OPTIONS.map((o) => {
      const attr = textgroesseToAttr(o.value);
      return attr ? zoomVon(`html[data-textgroesse="${attr}"]`) : zoomVon("html");
    });
    for (let i = 1; i < faktoren.length; i++) {
      expect(faktoren[i], TEXTGROESSE_OPTIONS[i].label).toBeGreaterThan(faktoren[i - 1]);
    }
  });

  it("lässt die PDF-Seiten in Originalgröße", () => {
    expect(bloecke(".pdf-pages").join("")).toMatch(/zoom:\s*calc\(1 \/ var\(--zoom\)\)/);
  });

  it("misst die Kopfleiste als Container statt am Fenster", () => {
    expect(bloecke(".app-head").join("")).toMatch(/container:\s*kopf\s*\/\s*inline-size/);
    for (const inhalt of mediaMaxWidthInhalte()) {
      expect(inhalt).not.toMatch(/\.(app-head|head-|nav\b|nav |brand|ansicht)/);
    }
  });

  it("versteckt den Ansicht-Knopf nie", () => {
    const re = /([^{}]*\.ansicht[^{}]*)\{([^}]*)\}/g;
    for (const m of CSS.matchAll(re)) {
      if (/\.ansicht-knopf\b/.test(m[1])) expect(m[2]).not.toMatch(/display:\s*none/);
    }
  });

  it("hat den alten Farbschema-Umschalter vollständig entfernt", () => {
    expect(CSS).not.toContain(".themeswitch");
  });
});
