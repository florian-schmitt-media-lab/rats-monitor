// Basis-URL des Such-Service (Cloud Run `ratsmonitor-search`).
//
// Liegt bewusst in einem eigenen Modul: sowohl der Suche-Client
// (`fulltext-worker.ts`) als auch der Highlight-Term-Client
// (`highlight-terms.ts`) sprechen denselben Dienst an — zwei Kopien der
// Konstante wuerden bei einem Umzug des Service garantiert auseinanderlaufen.
//
// NEXT_PUBLIC_ -> zur Build-Zeit ins Client-Bundle inlined (auf Vercel als
// Env-Var setzen); Fallback = die deployte Service-URL, damit Suche und
// Highlighting auch ohne gesetzte Env-Var funktionieren.
export const SEARCH_URL =
  process.env.NEXT_PUBLIC_SEARCH_URL ||
  "https://ratsmonitor-search-000000000000.europe-west3.run.app";
