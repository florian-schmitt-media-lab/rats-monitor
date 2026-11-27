// Der Test, der in einem Jahr noch anschlägt (SPEC §10.2).
//
// Beide Prüfungen vergleichen die Registry gegen den TATSÄCHLICHEN
// Code-Bestand, nicht gegen eine zweite gepflegte Liste. Das ist die Mechanik,
// die trägt, wenn niemand mehr an sie denkt: wer eine Route anlegt oder ein
// Feature instrumentiert, bekommt einen roten Test mit Klartext-Anweisung.
//
// Beide Prüfungen sind bewusst KEINE Validierung: die Route nimmt unbekannte
// Namen an, sie zählen ab dem ersten Deploy als „unbekannt: X". Der Test
// erzwingt nur, dass das Label nachgezogen wird.
import { describe, it, expect } from "vitest";
import { readdirSync, readFileSync, statSync } from "fs";
import { join } from "path";
import { FEATURE_REGISTRY, SEITEN_REGISTRY, SEITEN_AUSGENOMMEN } from "./registry";

const APP = join(__dirname, "..", "..", "app");
const LIB = join(__dirname, "..");

function dateien(wurzel: string, passt: (name: string) => boolean): string[] {
  const raus: string[] = [];
  const lauf = (ordner: string) => {
    for (const eintrag of readdirSync(ordner)) {
      if (eintrag === "node_modules" || eintrag.startsWith(".")) continue;
      const voll = join(ordner, eintrag);
      if (statSync(voll).isDirectory()) lauf(voll);
      else if (passt(eintrag)) raus.push(voll);
    }
  };
  lauf(wurzel);
  return raus;
}

/** Das erste URL-Segment einer `app/**\/page.tsx` — oder null, wenn die Datei
 *  gar kein eigenes erstes Segment beisteuert.
 *
 *  Route-Groups `(...)` und Parallel-Slots `@modal` sind keine URL-Segmente und
 *  werden übersprungen; ein dynamisches Segment `[slug]` an erster Stelle wäre
 *  eine Catch-All-Route ohne festes Label. `app/page.tsx` ist der Explorer. */
export function erstesSegment(pfadRelativ: string): string | null {
  const teile = pfadRelativ.split("/").slice(0, -1); // page.tsx abschneiden
  for (const roh of teile) {
    if (!roh) continue;
    if (roh.startsWith("@")) continue; // Parallel-Slot, kein URL-Segment
    // Intercepting Route: `(.)person` liegt unter `/person`. Nur die Marke
    // abstreifen, nicht das Segment — sonst verschwände die Seite aus dem Test.
    const teil = roh.replace(/^\((?:\.{1,3})\)/, "");
    if (teil.startsWith("(") && teil.endsWith(")")) continue; // Route-Group
    if (teil.startsWith("[")) return null;
    return teil;
  }
  return "explorer"; // app/page.tsx
}

describe("Routen-Abgleich", () => {
  it("kennt jedes erste Pfad-Segment aus app/**/page.tsx", () => {
    const fehlend = new Set<string>();
    for (const datei of dateien(APP, (n) => n === "page.tsx")) {
      const rel = datei.slice(APP.length + 1);
      const seg = erstesSegment(rel);
      if (!seg) continue;
      if (seg in SEITEN_REGISTRY) continue;
      if (SEITEN_AUSGENOMMEN.includes(seg)) continue;
      fehlend.add(seg);
    }
    expect(
      [...fehlend],
      `Neue Route(n) ${[...fehlend].map((s) => `'/${s}'`).join(", ")}: ` +
        "Label in SEITEN_REGISTRY eintragen oder in SEITEN_AUSGENOMMEN aufnehmen " +
        "(lib/analytics/registry.ts). Gezählt werden sie ohnehin schon — " +
        "auf /statistik erscheinen sie bis dahin als 'unbekannt: <segment>'.",
    ).toEqual([]);
  });

  it("liest app/page.tsx als Explorer und überspringt Route-Groups und Slots", () => {
    expect(erstesSegment("page.tsx")).toBe("explorer");
    expect(erstesSegment("@modal/(.)person/[id]/page.tsx")).toBe("person");
    expect(erstesSegment("[slug]/page.tsx")).toBeNull();
    expect(erstesSegment("vorlage/[slug]/[sourceId]/page.tsx")).toBe("vorlage");
  });
});

describe("Feature-Abgleich", () => {
  // GRENZE DER MECHANIK: der Regex sieht nur literal geschriebene Namen.
  // `trackFeature(variable)` fällt durch — im Betrieb landet so ein Ereignis im
  // "unbekannt"-Topf und fällt auf /statistik auf, nicht hier im CI. Das ist
  // der bewusst akzeptierte Rest.
  it("kennt jeden literal benutzten trackFeature-Namen", () => {
    const benutzt = gemeldeteNamen(false);
    const fehlend = [...benutzt].filter((n) => !(n in FEATURE_REGISTRY));
    expect(
      fehlend,
      `Neue(s) Feature-Ereignis(se) ${fehlend.map((n) => `'${n}'`).join(", ")}: ` +
        "Eintrag in FEATURE_REGISTRY ergänzen (Label, arbeit, erlaubte detail-Schlüssel).",
    ).toEqual([]);
    // Gegenprobe, damit der Test nicht still leerläuft, wenn der Regex bricht.
    expect(benutzt.size).toBeGreaterThan(0);
  });

  // Gegenrichtung: ein Registry-Eintrag, den niemand mehr meldet, ist entweder
  // Altlast oder eine verlorene Instrumentierung (Melder-Aufruf beim Umbau aus
  // dem Knopf gefallen). Beides soll rot werden, nicht erst auf dem Dashboard
  // als Nulllinie auffallen.
  it("jeder Registry-Eintrag hat eine Meldestelle", () => {
    const gemeldet = gemeldeteNamen(true);
    const ohne = Object.keys(FEATURE_REGISTRY).filter((n) => !gemeldet.has(n));
    expect(
      ohne,
      `Registry-Eintrag/Einträge ohne Meldestelle: ${ohne.map((n) => `'${n}'`).join(", ")}. ` +
        "Entweder den Melder wieder aufrufen (trackFeature, Melder aus lib/analytics, " +
        "<TrackeEreignis name=…>, Journal-Ereignis `name: \"…\"`) oder den Eintrag als " +
        "Altlast aus FEATURE_REGISTRY (und ggf. analytics_hogql.ARBEIT_FEATURES) entfernen.",
    ).toEqual([]);
  });

  it("jeder exportierte Melder wird in der App aufgerufen", () => {
    const melderDateien = readdirSync(__dirname)
      .filter((n) => n === "call-sites.ts" || n === "ladezeit.ts" || /-meldung\.ts$/.test(n))
      .map((n) => join(__dirname, n));
    const melder: string[] = [];
    for (const datei of melderDateien) {
      const text = readFileSync(datei, "utf8");
      for (const t of text.matchAll(/export\s+(?:async\s+)?(?:function\s+|const\s+)(melde\w+)/g)) {
        melder.push(t[1]);
      }
    }
    // Aufrufer: alles außerhalb von lib/analytics, ohne Tests. Ein Aufruf aus
    // einem anderen Melder zählt nicht, sonst hielte ein toter Melder den
    // nächsten am Leben.
    const aufrufer = appQuellen()
      .filter((d) => !d.startsWith(__dirname))
      .map((d) => ohneKommentare(readFileSync(d, "utf8")));
    const tot = melder.filter((m) => !aufrufer.some((t) => new RegExp(`\\b${m}\\b`).test(t)));
    expect(
      tot,
      `Melder ohne Aufruf in app/ oder lib/: ${tot.join(", ")}. Entweder an der ` +
        "Oberfläche wieder aufrufen (nach dem Erfolg der Aktion) oder samt Test und " +
        "Registry-Eintrag entfernen.",
    ).toEqual([]);
    expect(melder.length).toBeGreaterThan(5);
  });
});

/** Alle Quelldateien von app/ und lib/, ohne Tests. */
function appQuellen(): string[] {
  return [
    ...dateien(APP, (n) => /\.tsx?$/.test(n) && !n.includes(".test.")),
    ...dateien(LIB, (n) => /\.tsx?$/.test(n) && !n.includes(".test.")),
  ];
}

/** Zeilen- und Blockkommentare entfernen, damit ein auskommentierter Aufruf
 *  nicht als Meldestelle durchgeht. Grob (kennt keine Strings mit `//`), für
 *  Bezeichner-Suche reicht das. */
function ohneKommentare(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`])\/\/.*$/gm, "$1");
}

const REPO = join(__dirname, "..", "..", "..");

/** Alle Ereignisnamen, die irgendwo gemeldet werden:
 *  - `trackFeature("name"` und `trackFeature(an ? "a" : "b"` (Browser),
 *  - `<TrackeEreignis name="name"` (Server-Komponente),
 *  und mit `server`:
 *  - `name: "name"` neben `art: "feature"` in Journal-Ereignissen der
 *    API-Routen (Login, Mail-Klick),
 *  - `"art": "feature", "name": "name"` bzw. `"art": "name"` in den
 *    Python-Diensten und -Läufen (Suchdienst, Versand).
 *  Registry, Kennzahlen und Tests lesen Namen nur und zählen nicht. */
function gemeldeteNamen(server: boolean): Set<string> {
  const namen = new Set<string>();
  const lesen = /[\\/]lib[\\/]analytics[\\/](registry|kennzahlen|types|charts|stats)\.ts$/;
  for (const datei of appQuellen()) {
    if (lesen.test(datei)) continue;
    const text = ohneKommentare(readFileSync(datei, "utf8"));
    for (const t of text.matchAll(/trackFeature\(\s*([^,)]*)/g)) {
      for (const s of t[1].matchAll(/["'`]([a-z0-9_]+)["'`]/g)) namen.add(s[1]);
    }
    for (const t of text.matchAll(/<TrackeEreignis[^>]*?\bname=["']([a-z0-9_]+)["']/g)) namen.add(t[1]);
    if (!server) continue;
    for (const t of text.matchAll(/art:\s*["']feature["'][^}]*?\bname:\s*["']([a-z0-9_]+)["']/g)) {
      namen.add(t[1]);
    }
  }
  if (!server) return namen;
  for (const eintrag of readdirSync(REPO)) {
    if (!eintrag.endsWith(".py") || eintrag.startsWith("test_")) continue;
    const text = readFileSync(join(REPO, eintrag), "utf8");
    for (const t of text.matchAll(/["']art["']:\s*["']feature["'],\s*["']name["']:\s*["']([a-z0-9_]+)["']/g)) {
      namen.add(t[1]);
    }
    if (!text.includes("sicher_schreibe(")) continue;
    for (const t of text.matchAll(/["']art["']:\s*["']([a-z0-9_]+)["']/g)) namen.add(t[1]);
  }
  return namen;
}

// Der Funnel-Schritt „gearbeitet" lebt zweimal: hier als `arbeit: true`, für
// PostHog als `analytics_hogql.ARBEIT_FEATURES`. Den Python-Paritätstest
// (`test_analytics_hogql.py`) startet die CI nur bei `*.py`-Änderungen; ein
// reiner Frontend-Diff mit neuem `arbeit: true` liefe dort ungeprüft durch.
// Dieser Spiegel läuft in jedem `pnpm build`, also auch auf Vercel.
describe("Parität mit analytics_hogql.ARBEIT_FEATURES", () => {
  it("arbeit: true deckt sich mit dem Python-Spiegel", () => {
    const py = readFileSync(join(REPO, "analytics_hogql.py"), "utf8");
    const block = py.split("ARBEIT_FEATURES = frozenset({")[1].split("})")[0];
    const python = new Set([...block.matchAll(/"([a-z0-9_]+)"/g)].map((m) => m[1]));
    const ts = new Set(Object.entries(FEATURE_REGISTRY).filter(([, e]) => e.arbeit).map(([n]) => n));
    const nurTs = [...ts].filter((n) => !python.has(n));
    const nurPy = [...python].filter((n) => !ts.has(n));
    expect(
      { nurInRegistry: nurTs, nurInPython: nurPy },
      "FEATURE_REGISTRY (arbeit: true) und analytics_hogql.ARBEIT_FEATURES laufen auseinander. " +
        "Den Namen in beiden Listen nachziehen, sonst zählt das PostHog-Dashboard " +
        "„gearbeitet“ anders als die Registry.",
    ).toEqual({ nurInRegistry: [], nurInPython: [] });
    expect(python.size).toBeGreaterThan(5);
  });
});
