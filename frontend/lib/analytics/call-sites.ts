// Fertige Melder für einzelne Ereignisse — damit die Instrumentierung nicht als
// Logik in den Komponenten liegt.
//
// **Warum getrennt.** `explorer-client.tsx` und `VorlageCard.tsx` sind die
// meistberührten Dateien des Frontends; regelmässig arbeiten mehrere Sitzungen
// gleichzeitig daran. Eine importierte Funktion ist EINE Zeile Diff an der
// Call-Site, eine ausgeschriebene Detail-Berechnung wären fünf — und die fünf
// stünden dann in jeder Konfliktauflösung im Weg.
//
// **Die Regel für `detail`:** nur IDs und feste Wörter. Der Dokument-Key und
// der Kommune-Slug sind IDs, `weg` ist ein Enum. Ein Suchbegriff wäre Freitext
// und gehört ins Protokoll, nie hierher.

import type { SummaryAnlass } from "../feedback-record";
import { trackFeature } from "./tracker";

/** Auf welchem Weg wurde das PDF geöffnet? */
/** `storyalarm`: „Im PDF zeigen“ an einem Beleg der Fundseite (Sprung zur Stelle). */
export type PdfWeg = "inline" | "tab" | "storyalarm";

/**
 * Ein PDF wurde geöffnet.
 *
 * Ein Ereignisname, zwei Wege — unterschieden im Detail statt in zwei Namen:
 * die Frage „wie oft öffnen Redakteure PDFs" soll man beantworten können, ohne
 * zwei Zähler addieren zu müssen, und die Frage „inline oder eigener Tab" auch.
 *
 * `dokument` trägt den GCS-Key. Daran hängt die Archiv-Tiefe: der Rollup joint
 * ihn nachts gegen `explorer.json`/`sitzungen.json` und rechnet aus, wie alt
 * das gelesene Dokument war. Das ist die Zahlenbasis fürs 12-Jahres-Archiv, und
 * genau deshalb muss der Key mit — der Client kennt das Dokumentdatum nicht.
 */
export function meldePdfGeoeffnet(
  dokument: string | null | undefined,
  weg: PdfWeg,
  kommune?: string | null,
): void {
  if (!dokument) return;
  const detail: Record<string, string> = { dokument, weg };
  if (kommune) detail.kommune = kommune;
  trackFeature("pdf_opened", detail);
}

// `person_opened` hat hier keinen Melder: das Dossier ist eine
// Server-Komponente und meldet über `<TrackeEreignis name="person_opened">`
// (app/components/PersonProfile.tsx). Der frühere `meldePersonGeoeffnet` hatte
// nie einen Aufrufer und ist seit dem Abdeckungs-Test entfernt.

/** Eine Person wurde in die Beobachtung genommen (oder daraus entlassen). */
export function meldeBeobachtung(person: string | null | undefined, an: boolean): void {
  if (!person) return;
  trackFeature(an ? "person_beobachtet" : "person_entbeobachtet", { person });
}

/**
 * Eine Kurzzusammenfassung wurde erzeugt.
 *
 * Ein Ereignisname, zwei Anlaesse: `erstellung` ist die erstmalige Erzeugung auf
 * Zuruf (praktisch immer eine Archiv-Vorlage, die der stuendliche Lauf wegen der
 * Alters-Bremse auslaesst), `neuerstellung` das bekannte "Neu erstellen" ueber
 * eine vorhandene Fassung. Der Anlass kommt aus der SERVER-Antwort, nicht aus
 * der Client-Vermutung — erzeugt ein Kollege dieselbe Zusammenfassung zwischen
 * Seitenaufbau und Klick, zaehlt das korrekt als Neuerstellung.
 *
 * Der Name bleibt `summary_regenerated`, damit die Journal-Historie und die
 * Kennzahl "Recherche-Output" ohne Addition zweier Zaehler weiterlaufen.
 */
export function meldeZusammenfassungErzeugt(anlass: SummaryAnlass): void {
  trackFeature("summary_regenerated", { anlass });
}

/** Von welcher Oberfläche aus wurde der Kalendereintrag geöffnet? */
export type KalenderQuelle = "sitzung" | "vorlage" | "heute" | "explorer";

/**
 * Eine Sitzung wurde in Google Kalender übernommen (genauer: der vorausgefüllte
 * Termin wurde geöffnet; ob er dort gespeichert wird, sieht der Ratsmonitor
 * nicht). `kommune` ist der Slug aus der Sitzungs-Id, nie Freitext.
 */
export function meldeKalenderEintrag(quelle: KalenderQuelle, sitzungId: string): void {
  const trenner = sitzungId.indexOf(":");
  const detail: Record<string, string> = { quelle };
  if (trenner > 0) detail.kommune = sitzungId.slice(0, trenner);
  trackFeature("kalender_eintrag", detail);
}

/**
 * Ein Gremien- oder Sitzungs-Abo wurde angelegt oder beendet. `kommune` ist
 * der Slug aus der Gremium-Ref, `typ` ein Enum, `weg` sagt, wo es geschah
 * (Knopf auf der Seite, „Gremium hinzufügen" auf /abos, Link „ganzes Gremium",
 * Beratungsfolge einer Vorlagen-Karte im Explorer bzw. auf der Vorlagenseite).
 */
export type GremienAboWeg = "knopf" | "abos" | "alternative" | "explorer" | "vorlage";

export function meldeGremienAbo(
  an: boolean,
  typ: "gremium" | "sitzung",
  kommune: string | null | undefined,
  weg: GremienAboWeg,
): void {
  const detail: Record<string, string> = { typ, weg };
  if (kommune) detail.kommune = kommune;
  trackFeature(an ? "gremien_abo_angelegt" : "gremien_abo_beendet", detail);
}

/** Auf /abos wurde eine andere Kachel gewählt. `art` ist ein Enum. */
export function meldeAbosArt(art: "gremien" | "themen" | "personen" | "storyalarm"): void {
  trackFeature("abos_art_gewechselt", { art });
}

/** Ein Punkt im Menü einer Themen-Karte (themen-karte.tsx). Nur, was der
 *  Abo-Dienst nicht ohnehin ins Protokoll schreibt: Rückblick, Teilen und
 *  Löschen stehen dort schon, hier doppelt gezählt wären sie Lärm. */
export function meldeThemenAktion(aktion: "bearbeiten" | "testmail" | "gebiet"): void {
  trackFeature("themen_aktion", { aktion });
}

/** Ein Auslöser eines Personen-Abos wurde geschaltet. Der Abo-Dienst
 *  protokolliert das nicht, deshalb meldet es die Oberfläche. */
export function meldePersonAusloeser(
  person: string | null | undefined,
  ausloeser: "dokumente" | "stammdaten",
  an: boolean,
): void {
  const detail: Record<string, string> = { ausloeser, aktion: an ? "an" : "aus" };
  if (person) detail.person = person;
  trackFeature("person_ausloeser_geaendert", detail);
}
