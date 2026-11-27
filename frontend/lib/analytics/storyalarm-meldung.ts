// Ereignisse des Storyalarms (/storyalarm, /storyalarm/[fund], Abo-Dialog) fürs
// Zählwerk. Diese Datei besitzt alle Storyalarm-Ereignisse; der Abo-Dialog
// ruft `meldeStoryalarmAbo`, die Rückmeldung aus der Mail schreibt
// `storyalarm_rueckmeldung` serverseitig ins Journal
// (app/api/storyalarm/rueckmeldung/route.ts).
//
// Wie überall im Journal nur Enums, Slugs und Zahlen: Kategorie, Signal,
// Herkunft und Urteil sind Schlüssel aus dem Katalog bzw. dem Vertrag, nie der
// Titel eines Funds oder ein getippter Text (registry.ts, Regel zu `detail`).
// Gemeldet wird nach dem Erfolg.

import { trackFeature } from "./tracker";

export type FundWeg = "liste" | "mail" | "verweis" | "direkt" | VerweisWeg;

/** Die Seite, auf der ein Querverweis (StoryalarmHinweis) angeklickt wurde. */
export type VerweisWeg = "vorlage" | "person" | "gremium" | "sitzung" | "heute";

/** Woher kam der Aufruf der Fundseite? Aus der Mail sagt die Rückmelde-URL. */
export function fundWeg(o: { referrer: string; origin: string; mail: boolean }): FundWeg {
  if (o.mail) return "mail";
  if (!o.referrer) return "direkt";
  try {
    const u = new URL(o.referrer);
    if (u.origin !== o.origin) return "direkt";
    return u.pathname === "/storyalarm" ? "liste" : "verweis";
  } catch {
    return "direkt";
  }
}

// Der Klick auf einen Querverweis merkt sich seine Seite, das Öffnen der
// Fundseite meldet sie. So zählt ein Aufruf einmal, und erst nach dem Erfolg.
// Der Referrer taugt dafür nicht: bei einer Navigation innerhalb der App bleibt
// `document.referrer` der Einstieg in die App, nicht die vorige Seite.
const VERWEIS_GILT_MS = 30_000;
let vorgemerkt: { weg: VerweisWeg; fundId: string; am: number } | null = null;

/** Beim Klick auf einen Querverweis (app/storyalarm/components/StoryalarmHinweis). */
export function merkeStoryalarmVerweis(weg: VerweisWeg, fundId: string, jetzt: number = Date.now()): void {
  vorgemerkt = { weg, fundId, am: jetzt };
}

function fundIdAusPfad(): string | null {
  if (typeof window === "undefined") return null;
  return /^\/storyalarm\/(f-[0-9a-f]{12})(?:\/|$)/.exec(window.location.pathname)?.[1] ?? null;
}

/**
 * Fundseite geöffnet. Ging ein Klick auf einen Querverweis voraus (derselbe
 * Fund, höchstens 30 s her), gilt dessen Seite als Weg; sonst `weg`.
 */
export function meldeStoryalarmFundGeoeffnet(
  weg: FundWeg,
  kategorie: string,
  herkunft: string | undefined,
  o: { fundId?: string; jetzt?: number } = {},
): void {
  const v = vorgemerkt;
  vorgemerkt = null;
  const fundId = o.fundId ?? fundIdAusPfad();
  const passt = v && (o.jetzt ?? Date.now()) - v.am <= VERWEIS_GILT_MS && (!fundId || fundId === v.fundId);
  trackFeature("storyalarm_fund_geoeffnet", {
    weg: passt ? v.weg : weg,
    kategorie,
    herkunft: herkunft || "unbekannt",
  });
}

export type FilterArt = "kategorie" | "staerke" | "gemerkt" | "signal";

/** Ein Filter wurde gesetzt (mit Wert aus dem Katalog) oder alles zurückgesetzt. */
export function meldeStoryalarmFilter(filter: FilterArt | "zuruecksetzen", wert?: string): void {
  if (filter === "zuruecksetzen") {
    trackFeature("storyalarm_filter", { filter: "alle", aktion: "zuruecksetzen" });
    return;
  }
  trackFeature("storyalarm_filter", { filter, aktion: "setzen", ...(wert ? { wert } : {}) });
}

/** Urteil gesetzt (`trifft_zu`/`kein_fund`/`bekannt`) oder zurückgenommen (null). */
export function meldeStoryalarmRueckmeldung(urteil: string | null, weg: "ansicht" | "mail"): void {
  trackFeature("storyalarm_rueckmeldung", {
    urteil: urteil ?? "keins",
    weg,
    aktion: urteil ? "setzen" : "zuruecknehmen",
  });
}

export function meldeStoryalarmGemerkt(an: boolean, ort: "liste" | "fund"): void {
  trackFeature("storyalarm_gemerkt", { an, ort });
}

export function meldeStoryalarmKopiert(was: "link" | "frage" | "alle_fragen"): void {
  trackFeature("storyalarm_kopiert", { was });
}

export type StoryalarmAboMeldung = {
  aktion: "angelegt" | "geaendert" | "beendet";
  takt: "sofort" | "woche";
  nur_stark: boolean;
  gebiete_n: number;
  mit_wunsch: boolean;
};

/** Abo angelegt, geändert oder beendet; ruft der Abo-Dialog (StoryalarmAboKnopf). */
export function meldeStoryalarmAbo(m: StoryalarmAboMeldung): void {
  trackFeature("storyalarm_abo", { ...m });
}

/** „Sag Bescheid, wenn es den Storyalarm hier gibt“ aus der Leiste über der Liste. */
export function meldeStoryalarmWunsch(weg: "ein_klick" | "formular", gebiete_n: number, mit_text: boolean): void {
  trackFeature("storyalarm_wunsch", { weg, gebiete_n, mit_text });
}
