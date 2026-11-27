import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Kopplungs-Test für das Akkordeon der Heute-Spalte in `app/globals.css`
 * (Entwurf mockups/heute-spalte-falz-varianten.html, Variante 1).
 *
 * Was man dem CSS nicht ansieht:
 *
 * 1. **Die Spalte klebt an ihrer Startlage.** Sie beginnt um das obere
 *    Polster von `.heute-grid` unter der Kopfleiste und klebt genau dort.
 *    Klebte sie höher, ragte sie ungescrollt unter die Falz und rückte beim
 *    ersten Scrollen nach. Deshalb führen beide dieselbe Variable.
 * 2. **Fensterhoch nur mit herausgerechnetem Zoom.** Die Seite läuft auf
 *    `zoom: var(--zoom)`, das auch `vh` skaliert (s. textgroesse-css.test).
 * 3. **Einspaltig ohne Höhenbindung.** Unter dem Feed klebt nichts, dort
 *    klappt jeder Kasten in voller Länge auf.
 */
const CSS = readFileSync(join(process.cwd(), "app", "globals.css"), "utf8").replace(
  /\/\*[\s\S]*?\*\//g,
  ""
);

function bloecke(selektor: string, quelle = CSS): string[] {
  const esc = selektor.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const re = new RegExp(`(?:^|\\n|\\}|\\{)\\s*${esc}\\s*\\{([^}]*)\\}`, "g");
  return [...quelle.matchAll(re)].map((m) => m[1]);
}

/** Inhalt aller @-Blöcke, deren Kopf `kopf` enthält (eine Verschachtelungsebene). */
function atBloecke(kopf: string): string[] {
  const out: string[] = [];
  const re = /@(media|supports)[^{]*\{/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(CSS))) {
    if (!m[0].includes(kopf)) continue;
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

function atBloeckeMitKopf(kopf: string): { kopf: string; inhalt: string }[] {
  const out: { kopf: string; inhalt: string }[] = [];
  const re = /@media[^{]*\{/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(CSS))) {
    if (!m[0].includes(kopf)) continue;
    let tiefe = 1;
    let i = m.index + m[0].length;
    const start = i;
    while (i < CSS.length && tiefe > 0) {
      if (CSS[i] === "{") tiefe++;
      else if (CSS[i] === "}") tiefe--;
      i++;
    }
    out.push({ kopf: m[0], inhalt: CSS.slice(start, i - 1) });
  }
  return out;
}

const SPALTE = "aside.aside-stack";

describe("Heute-Spalte als Akkordeon über der Falz", () => {
  it("klebt genau an ihrer Startlage: Polster und Klebekante teilen eine Variable", () => {
    expect(bloecke(".heute-grid").join("")).toMatch(/padding:\s*var\(--heute-oben\)/);
    expect(bloecke(SPALTE).join("")).toMatch(/top:\s*calc\(var\(--kopf-hoehe\)\s*\+\s*var\(--heute-oben\)\)/);
  });

  it("ist fensterhoch und rechnet dabei den Zoom heraus", () => {
    expect(bloecke(SPALTE).join("")).toMatch(/height:\s*calc\(100vh\s*-/);
    const mitZoom = atBloecke("zoom: 1").flatMap((b) => bloecke(SPALTE, b)).join("");
    expect(mitZoom).toMatch(/height:\s*calc\(100vh \/ var\(--zoom\)\s*-/);
  });

  it("scrollt selbst nie, nur der offene Kasten in sich", () => {
    expect(bloecke(SPALTE).join("")).toMatch(/overflow:\s*visible/);
    expect(bloecke(".hs-scroll").join("")).toMatch(/overflow-y:\s*auto/);
  });

  it("einspaltig ohne Höhenbindung", () => {
    const inhalt = atBloecke("max-width:1080px").flatMap((b) => bloecke(SPALTE, b)).join("");
    expect(inhalt).toMatch(/position:\s*static/);
    expect(inhalt).toMatch(/height:\s*auto/);
  });

  it("in niedrigen Fenstern ohne Höhenbindung, die Schwelle je Textgröße mit dem Zoom", () => {
    // Eine Media-Query misst das Fenster ohne Zoom: bei „Sehr groß" ist ein
    // 768 px hohes Fenster nur 530 Layout-Pixel hoch.
    const stufen: [string, number][] = [
      ['html[data-textgroesse="kleiner"] ', 1],
      ["html:not([data-textgroesse]) ", 1.1],
      ['html[data-textgroesse="gross"] ', 1.25],
      ['html[data-textgroesse="sehr-gross"] ', 1.45],
    ];
    const schwellen = stufen.map(([vor, zoom]) => {
      const treffer = atBloeckeMitKopf("max-height:").filter(({ inhalt }) => bloecke(vor + SPALTE, inhalt).length);
      expect(treffer.length, vor).toBe(1);
      expect(bloecke(vor + SPALTE, treffer[0].inhalt).join(""), vor).toMatch(/position:\s*static/);
      const px = Number(/max-height:\s*(\d+)px/.exec(treffer[0].kopf)?.[1]);
      return px / zoom;
    });
    for (const s of schwellen) expect(Math.abs(s - schwellen[0])).toBeLessThan(10);
  });

  it("Aufklappen bewegt sich nicht für Menschen, die weniger Bewegung wollen", () => {
    const inhalt = atBloecke("prefers-reduced-motion").join("");
    expect(inhalt).toMatch(/\.aside-stack[^{]*\.kachel[^{]*\{[^}]*transition:\s*none/);
  });

  it("Rot nur an der Zahl des Neuen", () => {
    expect(bloecke(".hs-neu").join("")).toMatch(/background:\s*var\(--signal\)/);
    expect(bloecke(".hs-kopf-knopf").join("")).not.toMatch(/--signal/);
  });
});
