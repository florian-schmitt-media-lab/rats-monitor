// Einordnung einer Themen-Vorschau: Überschrift, Hinweis bei zu breitem oder zu
// engem Thema und ein Weg in die Explorer-Suche.
//
// Anlass (PostHog, 2026-09): Von acht Redakteuren mit Vorschau legten nur fünf
// ein Abo an. Die Abbrüche lagen an zwei Enden. Oben stand viermal „20 Treffer“,
// und das war der Deckel der Vorschau, keine Zahl: die Regel fand dort 300 bis
// 400 Dokumente. Unten standen 0 bis 2 Treffer, ohne dass die Seite sagte, was
// man tun kann. Beides soll die Vorschau jetzt selbst sagen.
//
// Nur Anzeige über den Zahlen, die der Abo-Dienst liefert (`kandidaten`,
// `gefiltert`, `geprueft`); was ein Treffer ist, entscheidet weiter Python.

import type { EntwurfAntwort } from "./abo";
import { DEFAULT_FILTERS, encodeFilters } from "./url-state";

export type VorschauHinweis = { art: "breit" | "eng"; text: string };

export type VorschauEinordnung = {
  ueberschrift: string;
  hinweis: VorschauHinweis | null;
  /** Nur bei engem Ergebnis und nur mit einem Begriff aus dem Satz selbst. */
  explorer: { begriff: string; href: string } | null;
};

// Bis hierhin gilt ein Ergebnis als „eng“. Die Fälle aus der Auswertung lagen
// bei 0, 1 und 2 Treffern; ab drei Dokumenten kann man eine Regel beurteilen.
const ENG_BIS = 2;

// Ab so vielen hochgerechnet passenden Dokumenten (Anteil der geprüften mal
// alle der Regel) gilt ein Thema als zu breit. Hundert Dokumente sind bei einem
// Jahr Bestand zwei Meldungen pro Woche allein aus dem Altbestand; mehr liest
// niemand als Frühwarnung. Die Hochrechnung entscheidet nur, OB der Hinweis
// kommt: im Text steht sie nie, weil sie eine Schätzung über ungeprüfte
// Dokumente ist. Anlass (Browser-Abnahme „Radwege“): 8 von 20 geprüften bei
// 399 Dokumenten, rund 160 hochgerechnet; eine Anteilsschwelle (drei Viertel
// der geprüften) ließ genau diesen Fall ohne Hinweis.
const BREIT_AB_HOCHGERECHNET = 100;

export function vorschauEinordnung(e: EntwurfAntwort): VorschauEinordnung {
  const n = e.vorschau.length;
  // Gedeckelt: die Regel fand mehr Dokumente, als die Vorschau einzeln prüft.
  // Dann ist jede Trefferzahl eine Untergrenze.
  const gedeckelt = e.geprueft > 0 && e.gefiltert > e.geprueft;
  const allePassen = gedeckelt && n === e.geprueft;

  // Gedeckelt ist jede Zahl eine Untergrenze, und die Überschrift sagt das.
  // „mindestens“, nicht „mehr als“: ob hinter dem Deckel weitere Treffer
  // stehen, hat niemand geprüft, es ist nur sehr wahrscheinlich.
  const ueberschrift = allePassen
    ? `Vorschau: mindestens ${zahl(n)} Treffer`
    : gedeckelt
      ? `Vorschau: ${zahl(n)} Treffer unter den ${zahl(e.geprueft)} relevantesten`
      : `Vorschau: ${zahl(n)} Treffer`;

  // Breit: gedeckelt, und hochgerechnet passen mehr als die Schwelle. Das Abo
  // schickte dann ebenso viele Meldungen.
  const hochgerechnet = gedeckelt ? (n / e.geprueft) * e.gefiltert : 0;
  if (hochgerechnet >= BREIT_AB_HOCHGERECHNET) {
    const hatOrt = e.regel.orte.length > 0 || e.regel.slugs.length > 0;
    const eingrenzen = hatOrt
      ? "Grenz es mit einem zweiten Begriff ein, etwa einem Vorhaben, einer Einrichtung oder einem Stadtteil."
      : "Grenz es mit einem Ort oder einem zweiten Begriff ein.";
    const befund = allePassen
      ? `Alle ${zahl(e.geprueft)} geprüften Dokumente passen, und die Regel findet insgesamt ${zahl(e.gefiltert)}.`
      : `Die Regel findet ${zahl(e.gefiltert)} Dokumente, geprüft wurden nur die ${zahl(e.geprueft)} relevantesten, davon ${n === 1 ? "passt" : "passen"} ${zahl(n)}.`;
    return {
      ueberschrift,
      hinweis: { art: "breit", text: `Das Thema ist sehr breit. ${befund} ${eingrenzen}` },
      explorer: null,
    };
  }

  if (n <= ENG_BIS) {
    // Bei null Treffern sagt die Liste darunter schon „kein Dokument“; der
    // Hinweis fängt deshalb gleich beim Rat an.
    const anfang = n === 0 ? "Wenn du Treffer erwartest" : `Nur ${zahl(n)} Treffer. Wenn du mehr erwartest`;
    return {
      ueberschrift,
      hinweis: {
        art: "eng",
        text:
          `${anfang}: Beschreib das Thema mit weniger oder anderen Worten, ` +
          "am besten mit dem Namen des Vorhabens und dem Ort.",
      },
      explorer: explorerVerweis(e.regel.satz, e.regel.any_of[0] ?? []),
    };
  }

  return { ueberschrift, hinweis: null, explorer: null };
}

function zahl(n: number): string {
  return n.toLocaleString("de-DE");
}

// Gleiche Faltung wie der Vorfilter (abo_regel.normalize): klein, Umlaute
// ausgeschrieben, alles andere zu Leerzeichen.
function falte(text: string): string {
  return ` ${text
    .toLowerCase()
    .replace(/ä/g, "ae")
    .replace(/ö/g, "oe")
    .replace(/ü/g, "ue")
    .replace(/ß/g, "ss")
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, " ")
    .trim()} `;
}

/**
 * Die Explorer-Suche mit dem Wort, das der Redakteur selbst geschrieben hat.
 *
 * Gesucht wird unter den Begriffen der ersten Regelgruppe (das Sachthema) nach
 * denen, die im Satz vorkommen; der längste gewinnt, weil er am meisten
 * unterscheidet. Gezeigt wird dann das ganze Wort aus dem Satz („Lindenviertel“)
 * statt des Wortstamms („lindenviert“): so erkennt der Redakteur seine Eingabe
 * wieder, und die Volltextsuche matcht ohnehin als Präfix.
 *
 * Steht kein Regelbegriff im Satz, gibt es keinen Link: ein geratener
 * Oberbegriff („quartier“) führte in eine Trefferliste, die mit dem Thema
 * nichts zu tun hat.
 */
function explorerVerweis(
  satz: string,
  thema: string[]
): { begriff: string; href: string } | null {
  const woerter = satz
    .split(/\s+/)
    .map((w) => w.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, ""))
    .filter(Boolean);
  let bestes: { begriff: string; laenge: number } | null = null;
  for (const term of thema) {
    const kern = falte(term).trim();
    if (!kern) continue;
    const wort = woerter.find((w) => falte(w).includes(kern));
    if (!wort) continue;
    if (!bestes || kern.length > bestes.laenge) bestes = { begriff: wort, laenge: kern.length };
  }
  if (!bestes) return null;
  return {
    begriff: bestes.begriff,
    href: `/explorer?${encodeFilters({ ...DEFAULT_FILTERS, q: bestes.begriff })}`,
  };
}
