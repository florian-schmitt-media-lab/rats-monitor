// Ereignisse der Mandatsträger-Seite (/personen, seit 2026-10-07) fürs Zählwerk.
//
// Die Seite beantwortet „wer sitzt wo, wie erreiche ich sie, was hat sich
// geändert". Gezählt wird, welcher Weg dorthin trägt: Filterleiste oder
// Kacheln, Ratsansicht, eigene Ansichten, Kopieren und CSV. Wie überall im
// Journal nur Enums und Slugs, nie ein Wert: eine Fraktion, eine Kommune oder
// der getippte Name wären Rechercheinhalt (registry.ts, Regel zu `detail`).
//
// Eigene Datei, damit die Call-Sites in den Komponenten eine Zeile bleiben
// (Muster call-sites.ts, explorer-meldung.ts).

import { trackFeature } from "./tracker";

/** Nach so viel Ruhe im Suchfeld gilt eine Eingabe als fertig. */
export const SUCHE_RUHE_MS = 1500;

type FilterDetail = { filter: string; aktion: "setzen" | "zuruecksetzen"; weg: string };

// Anlass der Filterleiste (Filterleiste.tsx) → Filterart. Der Anlass ist ein
// Wort aus dem Code, nie eine Eingabe.
const FILTER_AUS_ANLASS: Record<string, string> = {
  suche: "suche",
  kommune: "kommune",
  "ganzes-gebiet": "kommune",
  fraktion: "fraktion",
  amt: "amt",
  gremium: "gremium",
  status: "status",
  merkmal: "merkmal",
};

// Wege von der Startseite (Start.tsx): sie setzen einen ganzen Filter.
const WEGE: Record<string, string> = { rat: "gremium", ansicht: "ansicht", vorschlag: "ansicht" };

export function mandFilterDetail(anlass: string): FilterDetail {
  if (anlass === "zuruecksetzen") return { filter: "alle", aktion: "zuruecksetzen", weg: "leiste" };
  if (anlass.endsWith("-zurueck")) {
    const art = anlass.slice(0, -"-zurueck".length);
    return { filter: FILTER_AUS_ANLASS[art] ?? "unbekannt", aktion: "zuruecksetzen", weg: "leiste" };
  }
  if (anlass.startsWith("erkannt-")) {
    const art = anlass.slice("erkannt-".length);
    return { filter: FILTER_AUS_ANLASS[art] ?? "unbekannt", aktion: "setzen", weg: "erkannt" };
  }
  if (anlass in WEGE) return { filter: WEGE[anlass], aktion: "setzen", weg: anlass };
  return { filter: FILTER_AUS_ANLASS[anlass] ?? "unbekannt", aktion: "setzen", weg: "leiste" };
}

let sucheTimer: ReturnType<typeof setTimeout> | null = null;

/** Ein Filter wurde gesetzt. Das Suchfeld meldet erst nach einer Pause, je
 *  Anlauf einmal: jeder Tastendruck wäre eine eigene „Filternutzung". */
export function meldeMandFilter(anlass: string): void {
  const detail = mandFilterDetail(anlass);
  if (anlass !== "suche") {
    trackFeature("mandatstraeger_filter", detail);
    return;
  }
  if (sucheTimer) clearTimeout(sucheTimer);
  sucheTimer = setTimeout(() => {
    sucheTimer = null;
    trackFeature("mandatstraeger_filter", detail);
  }, SUCHE_RUHE_MS);
}

/** Kachel gewählt oder die Startseite umgestellt. `anlass` ist das Objekt aus
 *  Start.tsx (`aktion`, `kachel`, `weg`), Muster `heute_spalte_geaendert`. */
export function meldeMandSeite(anlass: Record<string, string>): void {
  trackFeature("mandatstraeger_seite_geaendert", anlass);
}

/** Eigene Ansicht gespeichert oder entfernt. Zwei Namen, weil nur Speichern
 *  als Arbeit zählt (Registry `arbeit`). */
export function meldeMandAnsicht(aktion: string | undefined): void {
  if (aktion === "speichern") trackFeature("mandatstraeger_ansicht_gespeichert");
  else if (aktion === "entfernen") trackFeature("mandatstraeger_ansicht_entfernt");
}

/** Adressen oder Telefonnummern kopiert, CSV geladen: der Schritt vom Filter
 *  zum Kontakt, für den die Seite gebaut ist. Gemeldet nach dem Erfolg. */
export function meldeMandExport(art: "mails" | "telefon" | "csv"): void {
  trackFeature("mandatstraeger_export", { art });
}

/** Die Art-Pillen der Veränderungen-Kachel; `null` ist „Alle". */
export function meldeMandVeraenderungen(art: string | null): void {
  trackFeature("mandatstraeger_veraenderungen", { art: art ?? "alle" });
}

/** Der Rat einer Kommune in der Ratsansicht: amtierend oder neu gewählt. */
export function meldeRatsansichtStand(stand: "heute" | "kuenftig", kommune: string): void {
  trackFeature("ratsansicht_stand", { stand, kommune });
}
