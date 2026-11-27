import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Kopplungs-Test: Die GCS-Loader dürfen KEIN explizites `cache: "no-store"`
 * mehr tragen.
 *
 * Das Warum steht nicht im Code, sondern in Nexts Quelle
 * (`node_modules/next/dist/server/lib/patch-fetch.js`):
 *
 *  - Nur ein **explizites** `cache: "no-store"` markiert die Route als
 *    dynamisch (Zeile ~807: `if (cache === 'no-store')` →
 *    `markCurrentScopeAsDynamic`). Ein nacktes `fetch(url)` tut das nicht —
 *    Zeile ~504 sagt ausdrücklich: „we don't consider autoNoCache to switch to
 *    dynamic for ISR".
 *  - Das 2-MB-Limit, wegen dem das `no-store` einst da stand, sitzt allein im
 *    Fetch-/Data-Cache (`incremental-cache/index.js:472`, Bedingung
 *    `ctx.fetchCache`). Beim Build-Prerender wird es ohnehin übersprungen
 *    (`isImplicitBuildTimeCache`), zur Laufzeit schreibt ein nacktes fetch gar
 *    nicht erst in den Data Cache (`isCacheableRevalidate === false`).
 *
 * Folge: Wer hier wieder ein `cache: "no-store"` einbaut, macht `/explorer`
 * still wieder dynamisch. Die Seite funktioniert weiter, nur eben ohne ISR —
 * ein Fehler, den man ohne diesen Test erst an der Ladezeit merkt.
 */
const LOADER = [
  "explorer-data.ts",
  "sitzungen-data.ts",
  "gremien-data.ts",
  "ocr-data.ts",
  "summaries-data.ts",
  "sitzungs-summaries-data.ts",
  "personen-data.ts",
  "entities-data.ts",
  "beschluss-status-data.ts",
  "gremien-historie-data.ts",
  // Die zeit-geteilten Ableitungen (s. explorer-archiv.ts) speisen /explorer
  // seit dem Split — ein cache-Argument hier naehme der Seite genauso still
  // das Vorrendern wie in explorer-data.ts.
  "explorer-split-data.ts",
  // raete.json und personen-journal.json speisen /api/mandatstraeger (ISR).
  "mandatstraeger-data.ts",
];

/**
 * Der Quelltext OHNE Kommentare. Die Begründung in `explorer-data.ts` zitiert
 * das verbotene `cache:"no-store"` wörtlich — ohne diesen Schritt schlüge der
 * Test an der eigenen Doku an.
 */
function quelle(datei: string): string {
  return readFileSync(join(__dirname, datei), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/^\s*\/\/.*$/gm, "");
}

describe("GCS-Loader bleiben ISR-tauglich", () => {
  it.each(LOADER)("%s nutzt kein explizites cache:'no-store'", (datei) => {
    expect(quelle(datei)).not.toMatch(/cache:\s*["']no-store["']/);
  });

  it.each(LOADER)("%s ruft fetch ohne cache-Option auf", (datei) => {
    // Jeder fetch-Aufruf in einem Loader muss die nackte Ein-Argument-Form
    // haben. Ein zweites Argument könnte erneut eine Cache-Option einschmuggeln.
    const aufrufe = quelle(datei).match(/\bfetch\([^)]*\)/g) ?? [];
    for (const aufruf of aufrufe) {
      expect(aufruf).not.toMatch(/,/);
    }
  });
});
