// Reine Helfer der Themen-Abos: Übersicht (Kachel „Themen" auf `/abos`),
// Anlege-Bildschirm (`/themen-monitoring/neu`) und Bearbeiten.
//
// Beide Seiten sind Client-Komponenten, die den Abo-Dienst direkt rufen. Was
// zwischen ihnen hin und her reist, reist in der ADRESSE: der beschriebene Satz
// hin, der Titel des angelegten Themas zurück. Kein geteilter Zustand, kein
// Speicher — ein Neuladen oder ein geteilter Link führt zum selben Bild.

/**
 * Die Themen-Übersicht. Seit 2026-10 die Kachel „Themen" auf /abos; die alte
 * Adresse /themen-monitoring leitet dorthin um (next.config.ts), Anlegen und
 * Bearbeiten bleiben unter /themen-monitoring/….
 */
export const THEMEN_UEBERSICHT = "/abos?art=themen";

/** Adresse des Anlege-Bildschirms, mit dem beschriebenen Satz im Gepäck. */
export function neuHref(satz: string): string {
  const s = satz.trim();
  if (!s) return "/themen-monitoring/neu";
  return `/themen-monitoring/neu?${new URLSearchParams({ satz: s }).toString()}`;
}

/**
 * Der Satz aus `?satz=` — so, wie Next ihn an eine Seite reicht.
 *
 * Ein doppelter Parameter kommt als Array an; genommen wird der erste Wert.
 * Zwei Sätze zu verketten ergäbe einen Satz, den niemand geschrieben hat.
 */
export function satzAusParam(wert: string | string[] | undefined): string {
  const roh = Array.isArray(wert) ? wert[0] : wert;
  return typeof roh === "string" ? roh.trim() : "";
}

/** Adresse des Bearbeiten-Bildschirms eines bestehenden Themas. */
export function bearbeitenHref(id: string): string {
  return `/themen-monitoring/${encodeURIComponent(id.trim())}/bearbeiten`;
}

/**
 * Rückweg auf die Übersicht nach dem Speichern. Der Titel trägt die Meldung,
 * die Id markiert die geänderte Karte („gerade geändert"): Titel sind nicht
 * eindeutig, und der Bearbeiten-Bildschirm kann ihn gerade geändert haben.
 */
export function geaendertHref(titel: string, id: string): string {
  const t = titel.trim();
  if (!t) return THEMEN_UEBERSICHT;
  const q = new URLSearchParams({ geaendert: t });
  if (id.trim()) q.set("id", id.trim());
  return `${THEMEN_UEBERSICHT}&${q.toString()}`;
}

/**
 * Titel und Id aus `?geaendert=…&id=…`. Eigener Parameter neben `?neu=`, weil
 * die Bestätigung eine andere ist: „abonniert" verspricht künftige Mails,
 * „geändert" sagt, dass ab dem nächsten Lauf die neue Regel gilt. Alte Links
 * ohne `id` liefern eine leere Id, dann gibt es die Meldung ohne Markierung.
 */
export function geaendertAusSuche(suche: string): { titel: string; id: string } {
  const q = new URLSearchParams(suche);
  const titel = q.get("geaendert")?.trim() ?? "";
  return { titel, id: titel ? (q.get("id")?.trim() ?? "") : "" };
}

/** Rückweg auf die Übersicht, mit dem Titel des eben angelegten Themas. */
export function erfolgHref(titel: string): string {
  const t = titel.trim();
  if (!t) return THEMEN_UEBERSICHT;
  return `${THEMEN_UEBERSICHT}&${new URLSearchParams({ neu: t }).toString()}`;
}

/**
 * Der Titel aus `?neu=` einer Adress-Query.
 *
 * Bewusst als String-Parameter statt über `useSearchParams`: die Übersicht
 * liest ihn erst NACH dem Mount aus `window.location.search` und räumt ihn
 * gleich wieder weg. Ein Hook hier zwänge die Seite in eine Suspense-Grenze.
 */
export function titelAusSuche(suche: string): string {
  return new URLSearchParams(suche).get("neu")?.trim() ?? "";
}
