// Die „Ansicht" eines Nutzers: Farbschema und Textgröße als zwei Achsen
// derselben Sache. Beide werden
//   1. im Konto gespeichert (lib/preferences, Feld `theme` / `textgroesse`),
//   2. auf dem Gerät in localStorage gespiegelt — nur als Flacker-Schutz: das
//      Head-Script (`kopfScript`) setzt sie vor dem ersten Paint, lange bevor
//      /api/preferences geantwortet hat,
//   3. als Attribut auf <html> angewendet (`data-theme`, `data-textgroesse`);
//      was die Attribute optisch bedeuten, entscheidet allein app/globals.css.
//
// `null` heißt auf jeder Achse „nie gewählt". Erst beim Anwenden wird daraus
// der Standard — so bleibt unterscheidbar, ob ein leeres Konto die Gerätewahl
// übernehmen darf (s. gleicheDarstellungAb).

import {
  type ThemePref,
  THEME_OPTIONS,
  THEME_STORAGE_KEY,
  parseTheme,
  themeToAttr,
} from "./theme";
import {
  type Textgroesse,
  TEXTGROESSE_OPTIONS,
  TEXTGROESSE_STORAGE_KEY,
  istTextgroesse,
  textgroesseToAttr,
} from "./textgroesse";

export type Darstellung = { theme: ThemePref; textgroesse: Textgroesse };
/** Wie `Darstellung`, aber je Achse `null` = nie gewählt. */
export type DarstellungTeil = { theme: ThemePref | null; textgroesse: Textgroesse | null };
export type Achse = keyof Darstellung;

export const DARSTELLUNG_STANDARD: Darstellung = { theme: "auto", textgroesse: "normal" };
export const DARSTELLUNG_LEER: DarstellungTeil = { theme: null, textgroesse: null };

export function istThemePref(value: unknown): value is ThemePref {
  return THEME_OPTIONS.some((o) => o.value === value);
}

/** Je Achse: Storage-Schlüssel, Attribut und die Werte, die ein Attribut setzen. */
const ACHSEN = [
  {
    key: "theme",
    storageKey: THEME_STORAGE_KEY,
    attribut: "data-theme",
    attrWerte: THEME_OPTIONS.map((o) => themeToAttr(o.value)).filter(Boolean),
  },
  {
    key: "textgroesse",
    storageKey: TEXTGROESSE_STORAGE_KEY,
    attribut: "data-textgroesse",
    attrWerte: TEXTGROESSE_OPTIONS.map((o) => textgroesseToAttr(o.value)).filter(Boolean),
  },
] as const;

/**
 * Das Kein-Flacker-Script für den <head> (app/layout.tsx). Es läuft synchron
 * beim HTML-Parsen, vor dem ersten Paint und vor jedem Bundle — Muster:
 * node_modules/next/dist/docs/01-app/02-guides/preventing-flash-before-hydration.md.
 *
 * Aus derselben Achsenliste erzeugt, die auch `wendeDarstellungAn` benutzt,
 * damit Script und Laufzeit nicht zwei Listen erlaubter Werte führen. Nur
 * bekannte Werte landen im DOM.
 *
 * Das leere `catch` ist die eine bewusste Ausnahme der Reporting-Regel: das
 * Script läuft vor dem Fehler-Reporting, und ein gesperrter localStorage
 * (Privatmodus) heißt nur „Standardansicht", nicht Fehler.
 */
export function kopfScript(): string {
  const schritte = ACHSEN.map(
    (a) =>
      `v=localStorage.getItem(${JSON.stringify(a.storageKey)});` +
      `if(${JSON.stringify(a.attrWerte)}.indexOf(v)>=0)d.setAttribute(${JSON.stringify(a.attribut)},v);`
  ).join("");
  return `(function(){try{var d=document.documentElement,v;${schritte}}catch(e){}})()`;
}

/**
 * Wer gewinnt, wenn das Konto und dieses Gerät verschiedene Ansichten kennen?
 * Je Achse unabhängig:
 *
 * - In DIESER Sitzung schon gewählt (`beruehrt`): die Sitzungswahl bleibt. Die
 *   Kontoantwort kommt erst nach dem Mount — ein früher Klick auf „Sehr groß"
 *   darf danach nicht auf den alten Kontowert zurückspringen. Gespeichert wird
 *   er ohnehin schon.
 * - Konto hat einen Wert: das Konto gewinnt. Es ist die geräteübergreifende
 *   Wahrheit, jede Wahl geht sofort dorthin; ein abweichender Gerätewert ist
 *   also älter (vor dem Feature oder abgemeldet gesetzt).
 * - Konto leer, Gerät gewählt: die Gerätewahl gilt und wird hochgeladen. So
 *   wandert das bisher nur lokal gespeicherte Farbschema einmalig ins Konto.
 *   Additiv: es füllt ein leeres Feld und ersetzt nichts.
 * - Beide leer: bleibt leer, nichts wird geschrieben.
 */
export function gleicheDarstellungAb(
  konto: DarstellungTeil,
  lokal: DarstellungTeil,
  beruehrt: Record<Achse, boolean>
): { wirksam: DarstellungTeil; hochladen: boolean } {
  let hochladen = false;
  const achse = <K extends Achse>(k: K): DarstellungTeil[K] => {
    if (beruehrt[k]) return lokal[k];
    if (konto[k] !== null) return konto[k];
    if (lokal[k] !== null) hochladen = true;
    return lokal[k];
  };
  return { wirksam: { theme: achse("theme"), textgroesse: achse("textgroesse") }, hochladen };
}

/** „Nie gewählt" wird hier zum Standard — erst beim Anwenden, nie beim Speichern. */
export function wirksameDarstellung(teil: DarstellungTeil): Darstellung {
  return {
    theme: teil.theme ?? DARSTELLUNG_STANDARD.theme,
    textgroesse: teil.textgroesse ?? DARSTELLUNG_STANDARD.textgroesse,
  };
}

// ---- DOM (nur Client) ---------------------------------------------------------

/** Liest den Geräte-Spiegel; fehlend oder ungültig heißt je Achse `null`. */
export function liesLokaleDarstellung(): DarstellungTeil {
  if (typeof window === "undefined") return DARSTELLUNG_LEER;
  try {
    const theme = window.localStorage.getItem(THEME_STORAGE_KEY);
    const textgroesse = window.localStorage.getItem(TEXTGROESSE_STORAGE_KEY);
    return {
      theme: istThemePref(theme) ? parseTheme(theme) : null,
      textgroesse: istTextgroesse(textgroesse) ? textgroesse : null,
    };
  } catch {
    // localStorage gesperrt (Privatmodus): kein Gerätewert, das Konto entscheidet.
    return DARSTELLUNG_LEER;
  }
}

/**
 * Setzt die Attribute auf <html> (dieselbe Wirkung wie das Head-Script, nur zur
 * Laufzeit) und spiegelt gewählte Achsen in localStorage. Eine nie gewählte
 * Achse bekommt den Standard, schreibt aber keinen Spiegel.
 */
export function wendeDarstellungAn(teil: DarstellungTeil): void {
  const w = wirksameDarstellung(teil);
  const html = document.documentElement;
  const attrs: Record<Achse, string | null> = {
    theme: themeToAttr(w.theme),
    textgroesse: textgroesseToAttr(w.textgroesse),
  };
  for (const a of ACHSEN) {
    const wert = attrs[a.key];
    if (wert) html.setAttribute(a.attribut, wert);
    else html.removeAttribute(a.attribut);
    const gewaehlt = teil[a.key];
    if (gewaehlt === null) continue;
    try {
      window.localStorage.setItem(a.storageKey, gewaehlt);
    } catch {
      // Spiegel best-effort: das Attribut wirkt für diese Seite trotzdem, und
      // das Konto hält die Wahl geräteübergreifend.
    }
  }
}

/**
 * Der gerade wirksame Seiten-Zoom (`--zoom` auf <html>). Für Code, der
 * Viewport-Pixel in Layout-Pixel umrechnen muss (Scroll-Lock im Popover).
 * Liest den Wert aus dem CSS statt eine zweite Faktorliste zu führen.
 */
export function aktuellerZoom(): number {
  if (typeof document === "undefined") return 1;
  const wert = parseFloat(
    getComputedStyle(document.documentElement).getPropertyValue("--zoom")
  );
  return Number.isFinite(wert) && wert > 0 ? wert : 1;
}
