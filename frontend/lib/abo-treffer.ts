// Anzeige-Helfer für einen Treffer des Themen-Abos (Rückblick, Vorschau,
// knapp daneben). Übersicht, „Heute" und das Protokoll auf /statistik zeigen
// dieselben Treffer; was dort steht (Titel, Doktyp, Stellen, Zitat), wird
// deshalb HIER entschieden und nie in einer Ansicht.
//
// Der Abo-Dienst liefert seit 2026-09 zusätzliche Felder (titel, doktyp_label,
// inhalt, fundstelle_geprueft). Alt-Treffer tragen sie nicht; jeder Helfer
// fällt deshalb auf die alten Felder zurück.

import type { AboStelle, AboTreffer } from "./abo";
import { ZITAT_ETIKETT, ZITAT_UNGEPRUEFT } from "./meldungen";
import { DOKTYP_LABEL } from "./sitzungen";

// ------------------------------------------------------------ entzitiert
//
// Zwilling von `abo_treffer.entzitiert` (Python): dieselben Fälle, dieselben
// Regeln. Wer hier etwas ändert, zieht den Zwilling nach.

/** Öffnendes Zeichen → die Zeichen, die es schließen dürfen. */
const SCHLIESSER: Record<string, readonly string[]> = {
  "„": ["“", '"', "”"],
  '"': ['"', "“", "”"],
  "“": ["”", "“", '"'],
  "»": ["«"],
  "«": ["»"],
  "‚": ["‘", "'", "’"],
  "'": ["'", "‘", "’"],
  "‘": ["’", "‘", "'"],
  "›": ["‹"],
  "‹": ["›"],
};

/** Ein einzelnes führendes Zeichen fällt nur weg, wenn es kein Apostroph sein kann. */
const EINZELN_VORNE = new Set(["„", '"', "“", "»", "«", "‚", "‘", "›", "‹"]);
/** Ein einzelnes abschließendes Zeichen ebenso („Klaus’" behält sein Apostroph). */
const EINZELN_HINTEN = new Set(["“", '"', "”", "«", "»", "‘", "‹", "›"]);

/**
 * Stehen `auf` und `zu` nach dem Abnehmen der Ränder im Inneren noch
 * aufgeräumt? Sonst gehörten die Randzeichen zu zwei verschiedenen inneren
 * Zitaten („Ja“ sagte sie, „nein“) und dürfen nicht weg.
 */
function innenAusgeglichen(innen: string, auf: string, zu: string): boolean {
  if (auf === zu) {
    let n = 0;
    for (const ch of innen) if (ch === auf) n++;
    return n % 2 === 0;
  }
  let tiefe = 0;
  for (const ch of innen) {
    if (ch === auf) tiefe++;
    else if (ch === zu && --tiefe < 0) return false;
  }
  return true;
}

function einmalEntzitiert(s: string): string {
  const erstes = s[0];
  const letztes = s[s.length - 1];
  const schliesser = SCHLIESSER[erstes];

  // Äußeres Paar: „…“, "…", »…« usw.
  if (s.length >= 2 && schliesser?.includes(letztes)) {
    const innen = s.slice(1, -1);
    if (innenAusgeglichen(innen, erstes, letztes)) return innen;
  }
  // Einzelnes führendes Zeichen ohne passenden Schließer im Rest.
  if (EINZELN_VORNE.has(erstes) && ![...s.slice(1)].some((ch) => schliesser.includes(ch))) {
    return s.slice(1);
  }
  // Einzelnes abschließendes Zeichen ohne passenden Öffner davor.
  if (EINZELN_HINTEN.has(letztes)) {
    const davor = s.slice(0, -1);
    const hatOeffner = [...davor].some((ch) => SCHLIESSER[ch]?.includes(letztes));
    if (!hatOeffner) return davor;
  }
  return s;
}

/**
 * Die Fundstelle ohne umschließende Anführungszeichen. Die Ansicht setzt das
 * Zitat selbst (blockquote), Altbestand trägt die Zeichen aber oft noch mit,
 * teils doppelt („„…““) oder gemischt („"…"“). Innere Zitate bleiben stehen.
 */
export function entzitiert(s: string): string {
  let aktuell = (s ?? "").trim();
  for (;;) {
    if (!aktuell) return "";
    const naechst = einmalEntzitiert(aktuell).trim();
    if (naechst === aktuell) return aktuell;
    aktuell = naechst;
  }
}

// ------------------------------------------------------------ Titel, Doktyp

/** Der anzuzeigende Titel: der sprechende des Dienstes, sonst der Betreff. */
export function trefferTitel(t: Pick<AboTreffer, "titel" | "betreff">): string {
  return (t.titel || "").trim() || (t.betreff || "").trim() || "Ohne Betreff";
}

/** Doktypen, die es nur im Abo gibt (Zwilling: `abo_treffer.DOKTYP_LABEL`). */
const ABO_DOKTYP_LABEL: Record<string, string> = {
  vorlage: "Vorlage",
  anlage: "Anlage",
  bekanntmachung: "Bekanntmachung",
};

/**
 * Der lesbare Doktyp: das Label des Dienstes, sonst die kanonische Bezeichnung
 * eines Sitzungsdokuments, sonst die Vorlagenart, dann die Abo-Doktypen,
 * zuletzt der rohe Doktyp (lieber „sonderdruck" als gar nichts).
 */
export function trefferDoktypLabel(
  t: Pick<AboTreffer, "doktyp_label" | "doktyp" | "vorlagenart">,
): string {
  const doktyp = (t.doktyp || "").trim();
  return (
    (t.doktyp_label || "").trim() ||
    DOKTYP_LABEL[doktyp] ||
    (t.vorlagenart || "").trim() ||
    ABO_DOKTYP_LABEL[doktyp] ||
    doktyp
  );
}

// ------------------------------------------------------------ Stellen

/**
 * Was die Ansicht unter dem Titel zeigt: die Stellen des KI-Inhaltsauszugs,
 * je mit Tagesordnungspunkt, Zusammenfassung und belegendem Zitat.
 *
 * Altbestand hat keinen Inhaltsauszug. Dann entsteht genau EINE Stelle aus
 * der Begründung des Urteils und der Fundstelle. Auch die Begründung hat ein
 * Modell formuliert; die Ansicht kennzeichnet deshalb JEDE Stelle mit
 * `KI_ETIKETT` (lib/meldungen.ts).
 *
 * Ein Zitat, das der Dienst nicht wörtlich im Dokument gefunden hat
 * (`fundstelle_geprueft === false`), fällt weg: lieber kein Beleg als ein
 * erfundener. Ist sie gar nicht geprüft (Altbestand, Vorschau, kein
 * Volltext), trägt die Stelle `geprueft: false` (s. `zitatEtikett`). Ohne
 * Begründung bleibt die Liste leer, ein Zitat allein ist keine Einordnung.
 */
export function trefferStellen(
  t: Pick<AboTreffer, "inhalt" | "begruendung" | "fundstelle" | "fundstelle_geprueft">,
): AboStelle[] {
  const stellen = t.inhalt?.stellen ?? [];
  if (stellen.length > 0) return stellen;
  const zusammenfassung = (t.begruendung || "").trim();
  if (!zusammenfassung) return [];
  const zitat = t.fundstelle_geprueft === false ? "" : entzitiert(t.fundstelle || "");
  return [{ top: "", zusammenfassung, zitat, geprueft: t.fundstelle_geprueft === true }];
}

/**
 * Das Etikett über dem Zitat einer Stelle. Wörtlich heißt nur, was geprüft
 * ist: die Zitate von Inhaltsauszug und Wortmeldung immer, die Fundstelle des
 * Urteils nur mit `fundstelle_geprueft === true`.
 */
export function zitatEtikett(stelle: AboStelle): string {
  return stelle.geprueft === false ? ZITAT_UNGEPRUEFT : ZITAT_ETIKETT;
}
