// Abdeckungs-Scan: jede Oberfläche mit Interaktion meldet an PostHog oder sagt,
// warum nicht.
//
// Der Registry-Test (registry.test.ts) sieht nur Namen, die schon gemeldet
// werden. Eine neue Komponente mit Knopf und ohne Melder fällt dort durch:
// es gibt keinen Namen, der fehlen könnte. Dieser Test setzt eine Stufe früher
// an, beim Merkmal „hier kann jemand etwas tun" (onClick, onSubmit, onChange,
// Kopieren, Download, Kalender-Link). Eine solche Datei muss
//   1. einen Melder importieren (lib/analytics/tracker, call-sites, ladezeit,
//      *-meldung, oder `TrackeEreignis`) und jeden importierten auch aufrufen,
//   ODER
//   2. im Dateikopf einen Kommentar `// analytics: <Grund>` tragen (Grund
//      Pflicht), etwa
//      „nur Auf- und Zuklappen, Autocapture reicht" oder „generische Hülle,
//      die Aufrufer melden".
// Rezept: docs/analytics.md § „Ein neues Feature instrumentieren".
import { describe, it, expect } from "vitest";
import { readdirSync, readFileSync, statSync, existsSync } from "fs";
import { join, relative } from "path";

const WURZEL = join(__dirname, "..", "..");

/** Bewusst nicht gescannt, mit Grund. Präfix relativ zu frontend/. */
export const AUSNAHMEN: Record<string, string> = {
  "app/statistik/": "Admin-Statistik für den Betreiber, keine Redaktionsnutzung",
  "app/feedback/": "Feedback-Verwaltung für den Betreiber, keine Redaktionsnutzung",
  "app/api/": "Route-Handler ohne Oberfläche; Server-Ereignisse prüft registry.test.ts",
};

/** Merkmale einer Interaktion (nach dem Entfernen der Kommentare gesucht). */
export const MERKMAL =
  /\bon(?:Click|Submit|Change|Input|KeyDown|PointerDown|Toggle|ValueChange)=|navigator\.clipboard|\bdownload(?:=|\s*:)|\.download\s*=|calendar\.google\.com|\.ics\b/;

/** Module, deren Import als Instrumentierung zählt. */
const MELDER_MODUL =
  /from\s+["'](?:@\/lib\/analytics\/|\.{1,2}\/(?:\.\.\/)*(?:lib\/)?analytics\/|\.\/)(tracker|call-sites|ladezeit|[a-z-]+-meldung)["']/;

/** `// analytics: <Grund>` mit mindestens zehn Zeichen Grund, in den ersten
 *  fünf Zeilen der Datei (Dateikopf, ggf. nach "use client"). */
export const GRUND = /\/\/\s*analytics:\s*(\S[^\n]{9,})/;

function tsxDateien(ordner: string): string[] {
  const raus: string[] = [];
  for (const eintrag of readdirSync(ordner)) {
    if (eintrag === "node_modules" || eintrag.startsWith(".")) continue;
    const voll = join(ordner, eintrag);
    if (statSync(voll).isDirectory()) raus.push(...tsxDateien(voll));
    else if (eintrag.endsWith(".tsx") && !eintrag.includes(".test.")) raus.push(voll);
  }
  return raus;
}

function ohneKommentare(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`])\/\/.*$/gm, "$1");
}

/** Benannte Wert-Importe aus Melder-Modulen (ohne `import type`). */
function melderImporte(text: string): string[] {
  const namen: string[] = [];
  for (const t of text.matchAll(/import\s+(type\s+)?\{([^}]*)\}\s*from\s*["'][^"']+["']/g)) {
    if (t[1] || !MELDER_MODUL.test(t[0])) continue;
    for (const roh of t[2].split(",")) {
      const teil = roh.trim();
      if (!teil || teil.startsWith("type ")) continue;
      namen.push(teil.split(/\s+as\s+/).pop()!.trim());
    }
  }
  return namen;
}

export type Befund = { datei: string; problem: string };

/** Prüft eine Datei; `null` heißt in Ordnung. Exportiert für die Gegenprobe. */
export function pruefe(rel: string, text: string): Befund | null {
  const code = ohneKommentare(text);
  if (!MERKMAL.test(code)) return null;
  const grund = GRUND.test(text.split("\n").slice(0, 5).join("\n"));
  const importe = melderImporte(code);
  const trackeEreignis = /import\s+TrackeEreignis\b/.test(code) && /<TrackeEreignis\b/.test(code);
  if (!grund && !importe.length && !trackeEreignis) {
    return {
      datei: rel,
      problem:
        "hat Interaktionen, aber keinen Melder aus lib/analytics und keinen Kommentar " +
        "`// analytics: <Grund>`",
    };
  }
  const ohneImportZeilen = code.replace(/import[\s\S]*?from\s*["'][^"']+["'];?/g, "");
  const unbenutzt = importe.filter((n) => !new RegExp(`\\b${n}\\b`).test(ohneImportZeilen));
  if (unbenutzt.length) {
    return { datei: rel, problem: `importiert ${unbenutzt.join(", ")}, ruft es aber nirgends auf` };
  }
  return null;
}

describe("Abdeckungs-Scan der Oberfläche", () => {
  it("jede Datei mit Interaktion meldet an PostHog oder begründet, warum nicht", () => {
    const befunde: Befund[] = [];
    let geprueft = 0;
    for (const ordner of ["app", "lib"]) {
      for (const datei of tsxDateien(join(WURZEL, ordner))) {
        const rel = relative(WURZEL, datei).split("\\").join("/");
        if (Object.keys(AUSNAHMEN).some((p) => rel.startsWith(p))) continue;
        const text = readFileSync(datei, "utf8");
        if (MERKMAL.test(ohneKommentare(text))) geprueft++;
        const befund = pruefe(rel, text);
        if (befund) befunde.push(befund);
      }
    }
    expect(
      befunde.map((b) => `${b.datei}: ${b.problem}`),
      "Oberfläche ohne Nutzungsanalyse. Je Datei entweder einen Melder einbauen " +
        "(lib/analytics/*-meldung.ts oder call-sites.ts, Eintrag in FEATURE_REGISTRY, " +
        "bei arbeit: true auch analytics_hogql.ARBEIT_FEATURES) oder oben in die Datei " +
        "`// analytics: <Grund>` schreiben. Rezept: docs/analytics.md.",
    ).toEqual([]);
    // Gegenprobe gegen einen still kaputten Scan.
    expect(geprueft).toBeGreaterThan(30);
  });

  it("jede Ausnahme zeigt auf einen existierenden Ordner und nennt einen Grund", () => {
    for (const [pfad, grund] of Object.entries(AUSNAHMEN)) {
      expect(existsSync(join(WURZEL, pfad)), pfad).toBe(true);
      expect(grund.length, pfad).toBeGreaterThan(10);
    }
  });

  it("erkennt die drei Fälle", () => {
    const knopf = 'export const K = () => <button onClick={() => tu()}>x</button>;';
    expect(pruefe("a.tsx", knopf)?.problem).toMatch(/keinen Melder/);
    expect(pruefe("a.tsx", `// analytics: nur Auf- und Zuklappen, Autocapture reicht\n${knopf}`)).toBeNull();
    expect(pruefe("a.tsx", `// analytics: ok\n${knopf}`)?.problem).toMatch(/keinen Melder/);
    const mitMelder = `import { meldeX } from "@/lib/analytics/call-sites";\n${knopf}`;
    expect(pruefe("a.tsx", mitMelder)?.problem).toMatch(/meldeX.*nirgends/);
    expect(pruefe("a.tsx", mitMelder.replace("tu()", "meldeX()"))).toBeNull();
    // Ein Grund entbindet nicht vom Aufruf eines importierten Melders, und er
    // zählt nur im Dateikopf.
    expect(pruefe("a.tsx", `// analytics: Hülle, die Aufrufer melden\n${mitMelder}`)?.problem).toMatch(/nirgends/);
    expect(pruefe("a.tsx", `${"\n".repeat(6)}// analytics: Hülle, die Aufrufer melden\n${knopf}`)?.problem).toMatch(
      /keinen Melder/,
    );
    expect(pruefe("a.tsx", "export const A = () => <p>nur Text</p>;")).toBeNull();
  });
});
