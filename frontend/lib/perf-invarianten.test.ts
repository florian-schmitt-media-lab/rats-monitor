import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Die Ursachen der Ladezeit-Gewinne vom 2026-09-24 als Invarianten. Jede davon
 * war einmal eine stille Regression: die Seite lief weiter, nur mehrere Sekunden
 * langsamer, und niemand merkte es. Gemessen wird die Wirkung täglich vom
 * Kalttest (kalttest.py, Budgets in perf-budgets.json); hier stehen die Ursachen,
 * damit sie gar nicht erst live gehen (`pnpm build` führt Vitest aus).
 */
const FRONTEND = join(__dirname, "..");
const lies = (...pfad: string[]) => readFileSync(join(FRONTEND, ...pfad), "utf8");
const ohneKommentare = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");

/**
 * Loader, die bewusst ohne `modul-cache` laden. Alle drei sind klein und werden
 * nur von den Regenerier-Routen gelesen ("Erneut erstellen", force-dynamic),
 * nie beim Seitenaufbau, und ein frisch publiziertes Artefakt soll dort sofort
 * greifen.
 */
const OHNE_MODUL_CACHE: Record<string, string> = {
  "summary-prompt-data.ts": "nur /api/regenerate-summary",
  "sitzungs-prompt-data.ts": "nur /api/regenerate-sitzungs-summary",
  "summary-kontext-data.ts": "nur /api/regenerate-summary",
};

describe("Ladezeit-Invarianten", () => {
  it("Vercel-Funktionen laufen in fra1, neben GCS europe-west3 (7df2061)", () => {
    expect(JSON.parse(lies("vercel.json")).regions).toEqual(["fra1"]);
  });

  it.each(
    readdirSync(join(FRONTEND, "lib")).filter(
      (f) => f.endsWith("-data.ts") && !(f in OHNE_MODUL_CACHE),
    ),
  )("%s lädt über modul-cache: abgelaufener Stand blockiert nicht (3708a0c)", (datei) => {
    expect(ohneKommentare(lies("lib", datei))).toMatch(/from "\.\/modul-cache"/);
  });

  it.each(Object.keys(OHNE_MODUL_CACHE))("Ausnahme %s gibt es noch", (datei) => {
    expect(() => lies("lib", datei)).not.toThrow();
  });

  it("das Layout weckt den Such-Dienst schon beim HTML-Parsen (0409308)", () => {
    expect(ohneKommentare(lies("app", "layout.tsx"))).toContain("<ExplorerVorladen />");
  });

  it("pnpm build führt Tests, Next-Build und Routen-Wächter aus, in dieser Reihenfolge", () => {
    const build: string = JSON.parse(lies("package.json")).scripts.build;
    const teile = ["vitest run", "next build", "scripts/routen-waechter.mjs"].map((t) => build.indexOf(t));
    expect(teile.every((i) => i >= 0)).toBe(true);
    expect([...teile].sort((a, b) => a - b)).toEqual(teile);
  });

  it("perf-budgets.json ist vollständig und nennt dieselbe Region wie vercel.json", () => {
    const b = JSON.parse(lies("perf-budgets.json"));
    expect(b.region).toBe(JSON.parse(lies("vercel.json")).regions[0]);
    expect(Object.keys(b.budgets).length).toBeGreaterThan(0);
    for (const [name, eintrag] of Object.entries<{ budget_s: number; referenz: string }>(b.budgets)) {
      expect(eintrag.budget_s, name).toBeGreaterThan(0);
      expect(eintrag.referenz, name).toBeTruthy();
    }
  });

  it("die Gremium-Seite lädt ihre Indexe gleichzeitig, nicht nacheinander (Kalttest 2026-10-02)", () => {
    // Nacheinander addierten sich gremien.json, die Historie und explorer.json
    // (29 MB) auf der kalten Instanz zu 2,5 s; gleichzeitig zählt nur der größte.
    const seite = ohneKommentare(lies("app", "gremium", "[slug]", "[sourceId]", "page.tsx"));
    const gleichzeitig = seite.match(/Promise\.all\(\[[\s\S]*?\]\)/g) ?? [];
    const loader = ["getGremienData(", "getGremienHistorie(", "getPersonIndex(", "getExplorerData("];
    expect(gleichzeitig.some((block) => loader.every((l) => block.includes(l)))).toBe(true);
  });
});
