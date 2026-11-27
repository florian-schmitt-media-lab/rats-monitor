// Reine Regeln des Bearbeiten-Bildschirms (`/themen-monitoring/<id>/bearbeiten`).
//
// KEINE Fachlogik: ob eine geänderte Regel den Rückblick ungültig macht,
// entscheidet weiterhin Python (`abo_service.regel_gleich`) und sagt es in der
// Antwort (`regel_geaendert`). Hier steht nur, was der Bildschirm selbst
// entscheiden muss: ob der Speichern-Knopf angeht, ob das Titelfeld dem Modell
// folgt und ob der Satz einen Warnhinweis braucht.

import type { AboRegel, Laufend } from "./abo";
import { istGesperrt } from "./abo";

export type ThemaStand = {
  satz: string;
  titel: string;
  rhythmus: string;
  regel: AboRegel | null;
};

function knapp(text: string): string {
  return (text ?? "").trim().replace(/\s+/g, " ");
}

/**
 * Der Titel nach einem Nachschärfen: Modellvorschlag oder Handarbeit.
 *
 * Das Feld folgt dem Modell, bis jemand es anfasst. Erkennbar ist das daran,
 * dass im Feld noch genau der vorige Modelltitel steht (oder gar nichts). Eine
 * eigene „berührt"-Markierung wäre die naheliegende Alternative, ginge aber
 * beim Neuladen verloren und behauptete Handarbeit, wo nur der Cursor im Feld
 * war.
 */
export function uebernimmModellTitel(
  feldwert: string,
  alterModellTitel: string,
  neuerModellTitel: string
): string {
  const vorschlag = knapp(neuerModellTitel);
  if (!vorschlag) return feldwert;
  const wert = knapp(feldwert);
  if (!wert || wert === knapp(alterModellTitel)) return vorschlag;
  return feldwert;
}

/**
 * Hat ein Änderungswunsch den Themensatz NICHT erreicht?
 *
 * Der Satz ist die Frage, gegen die der Betrieb später jedes Dokument einzeln
 * prüft (`abo_service._urteile`). Das Modell soll ihn beim Nachschärfen
 * mitschreiben; gehorcht es nicht, sucht der Vorfilter das Neue und das Urteil
 * verwirft es wieder. Statt das still hinzunehmen, sagt der Bildschirm es und
 * lässt den Satz von Hand nachbessern.
 */
export function satzWurdeNichtFortgeschrieben(
  alt: string,
  neu: string,
  hinweis: string
): boolean {
  if (!knapp(hinweis)) return false;
  return knapp(alt) === knapp(neu);
}

// Welche Regel-Felder eine echte Änderung darstellen. Spiegelt
// `abo_service.REGEL_WIRKFELDER`: Begründung und Rückfrage beschreiben die
// Regel, sie wirken nicht.
const WIRKFELDER = ["slugs", "orte", "any_of", "not"] as const;

function regelKern(regel: AboRegel | null): string {
  if (!regel) return "";
  return JSON.stringify(WIRKFELDER.map((f) => regel[f]));
}

/** Weicht der aktuelle Formularstand vom geladenen Abo ab? */
export function hatAenderung(ausgang: ThemaStand, aktuell: ThemaStand): boolean {
  return (
    knapp(ausgang.satz) !== knapp(aktuell.satz) ||
    knapp(ausgang.titel) !== knapp(aktuell.titel) ||
    ausgang.rhythmus !== aktuell.rhythmus ||
    regelKern(ausgang.regel) !== regelKern(aktuell.regel)
  );
}

/**
 * Darf gespeichert werden? Ohne Änderung bleibt der Knopf aus: ein Speichern,
 * das nichts tut, wirft bei geänderter Regel trotzdem den Rückblick weg und
 * kostet anderthalb Minuten Neuberechnung.
 */
export function speichernMoeglich(opts: {
  ausgang: ThemaStand;
  aktuell: ThemaStand;
  laufend: Laufend;
}): boolean {
  if (istGesperrt(opts.laufend)) return false;
  const { aktuell } = opts;
  if (!aktuell.regel || aktuell.regel.any_of.length === 0) return false;
  if (!knapp(aktuell.titel)) return false;
  return hatAenderung(opts.ausgang, aktuell);
}
