// Melder für Aktionen, die bis zum Abdeckungs-Test (2026-10-09) nur als
// Breadcrumb existierten: Kontakt aus dem Personendossier, Gebietswahl,
// Themen-Filter, Suche im PDF, Reiter und Fundstellen-Segment im Dossier,
// Aktionen auf „Heute" und der Vorschlag einer fehlenden Kommune.
//
// Muster wie `call-sites.ts`: eine importierte Funktion ist an der Call-Site
// eine Zeile Diff, und das Detail trägt nur feste Wörter und Slugs (registry.ts,
// Regel zu `detail`). Adresse, Telefonnummer, Suchbegriff oder Kommunenliste
// gehören nie hierher.

import { erstmals } from "./erstmals";
import { SUCHE_RUHE_MS } from "./mandatstraeger-meldung";
import { trackFeature } from "./tracker";

/** Wie jemand eine Person aus dem Dossier heraus erreicht hat. */
export type KontaktAktion = "email_kopiert" | "email_geoeffnet" | "anruf" | "nummer_gross";

/** Eine Kontaktangabe im Personendossier wurde benutzt (KontaktWert.tsx). */
export function meldeKontakt(aktion: KontaktAktion): void {
  trackFeature("person_kontakt", { aktion });
}

/** Was an der Gebietswahl geändert wurde (app/gebiet/gebiet-client.tsx). */
export type GebietAktion =
  | "region"
  | "region_frage"
  | "schnellauswahl"
  | "keine"
  | "gruppe_an"
  | "gruppe_aus"
  | "kommune_an"
  | "kommune_aus"
  | "nur_diese"
  | "nachruecker_aufnehmen"
  | "nachruecker_ignorieren"
  | "region_abgebrochen"
  | "region_rueckgaengig";

/** Wo in der Gebietswahl geklickt wurde (Karte, Liste, Schalter in der Kartenleiste). */
export type GebietWeg = "karte" | "liste" | "leiste";

/** Das eigene Gebiet wurde von Hand geändert. `gebiet` ist der Gebiets-Slug
 *  (Region), nie die gewählte Kommunenliste; `weg` sagt, ob auf der Karte, in
 *  der Liste oder an einem Schalter der Kartenleiste gewählt wurde. */
export function meldeGebiet(aktion: GebietAktion, gebiet?: string | null, weg?: GebietWeg): void {
  const detail: Record<string, string> = { aktion };
  if (gebiet) detail.gebiet = gebiet;
  if (weg) detail.weg = weg;
  trackFeature("gebiet_geaendert", detail);
}

/** Gastansicht eines fremden Gebiets über einen geteilten Link
 *  (lib/link-gebiet): `angezeigt` einmal je Aufruf, `zu_meinem_gebiet` beim
 *  Verlassen. `gebiet` ist das Gebiet des Links, `quelle` parameter/abgeleitet. */
export function meldeGastGebiet(
  aktion: "angezeigt" | "zu_meinem_gebiet",
  { seite, gebiet, quelle }: { seite: "personen" | "explorer"; gebiet: string; quelle: "parameter" | "abgeleitet" },
): void {
  trackFeature("gast_gebiet", { aktion, seite, gebiet, quelle });
}

/** Bedienung der Gebietskarte, die die Auswahl nicht ändert. */
export type GebietKarteAktion = "zoom" | "zoom_zurueck" | "ansicht" | "vorschau";

/** Zoom in eine Samtgemeinde und zurück, Wechsel der Ansicht (`ansicht`:
 *  beides/karte/liste), Vorschau eines geplanten Gebiets. */
export function meldeGebietKarte(aktion: GebietKarteAktion, extra?: { ansicht?: string }): void {
  const detail: Record<string, string> = { aktion };
  if (extra?.ansicht) detail.ansicht = extra.ansicht;
  trackFeature("gebiet_karte", detail);
}

/** Was die Suche in der Gebietswahl gefunden hat, ohne den Begriff. */
export type GebietSuchErgebnis = "eigen" | "nah" | "fremd" | "keine" | "geleert";

let gebietSucheTimer: ReturnType<typeof setTimeout> | null = null;

/** Das Suchfeld der Gebietswahl, nach `SUCHE_RUHE_MS` Ruhe einmal je Anlauf
 *  (Muster Themen-Suche). Gemeldet wird nur die Art des Ergebnisses. */
export function meldeGebietSuche(_eingabe: string, ergebnis: GebietSuchErgebnis): void {
  if (gebietSucheTimer) clearTimeout(gebietSucheTimer);
  gebietSucheTimer = setTimeout(() => {
    gebietSucheTimer = null;
    trackFeature("gebiet_karte", { aktion: "suche", ergebnis });
  }, SUCHE_RUHE_MS);
}

/** Ein Filter auf /themen. Nur die Art, nie der gewählte Typ, Ort oder
 *  Suchbegriff. */
export function meldeThemenFilter(filter: "typ" | "kommune" | "suche", an: boolean): void {
  trackFeature("themen_filter", { filter, aktion: an ? "setzen" : "zuruecksetzen" });
}

let themenSucheTimer: ReturnType<typeof setTimeout> | null = null;

/** Das Suchfeld auf /themen, gemeldet erst nach `SUCHE_RUHE_MS` Ruhe (Muster
 *  Mandatsträger-Suchfeld): ein Anlauf zählt einmal, nicht jeder Buchstabe.
 *  Der Begriff selbst bleibt draußen, nur ob gesucht oder geleert wurde. */
export function meldeThemenSuche(eingabe: string): void {
  if (themenSucheTimer) clearTimeout(themenSucheTimer);
  const an = eingabe.trim().length > 0;
  themenSucheTimer = setTimeout(() => {
    themenSucheTimer = null;
    meldeThemenFilter("suche", an);
  }, SUCHE_RUHE_MS);
}

/** Was in der Suchleiste des PDF-Viewers getan wurde. */
export type PdfSucheAktion = "eingabe" | "springen" | "seite" | "zuruecksetzen";

/**
 * Die Suche im geöffneten PDF wurde benutzt (Begriff eingegeben, Treffer
 * anspringen, Seite wählen, auf den Suchbegriff zurücksetzen). Gemeldet je Dokument und Aktion nur
 * einmal (`erstmals`): wer mit Enter durch 30 Treffer geht, hat einmal im
 * Dokument gesucht, nicht dreißigmal. `dokument` dient nur dem Entprellen und
 * geht nicht ins Detail.
 */
export function meldePdfSuche(aktion: PdfSucheAktion, dokument: string): void {
  if (!erstmals(`pdf_suche:${aktion}`, dokument)) return;
  trackFeature("pdf_suche", { aktion });
}

/** Im Fundstellen-Reiter des Dossiers zwischen „Inhalt" und „Anwesenheit"
 *  umgeschaltet. */
export function meldeFundstellenSegment(segment: string): void {
  trackFeature("person_fundstellen_segment", { segment });
}

/** Einen Reiter im Personendossier gewählt. `reiter` ist die feste Reiter-Id
 *  (lib/dossier-reiter), `weg` Klick oder Pfeiltaste. */
export function meldeDossierReiter(reiter: string, weg: "klick" | "taste"): void {
  trackFeature("dossier_reiter", { reiter, weg });
}

/** Was auf der Startseite „Heute" getan wurde (app/heute-client.tsx). */
export type HeuteAktion = "fokus" | "alle_gelesen" | "personen_meldungen" | "gebiet_oeffnen";

/** Eine Aktion auf „Heute". `fokus` ist das feste Wort des Feed-Fokus
 *  (lib/besuch.ts, FeedFokus) bzw. „alle", wenn der Fokus aufgehoben wurde. */
export function meldeHeute(aktion: HeuteAktion, fokus?: string | null): void {
  const detail: Record<string, string> = { aktion };
  if (aktion === "fokus") detail.fokus = fokus ?? "alle";
  trackFeature("heute_aktion", detail);
}

/** Eine fehlende Kommune wurde vorgeschlagen (KommuneWunsch.tsx), gemeldet
 *  nach der Annahme durch den Server. Der Text selbst ist Freitext und bleibt
 *  draußen; `bescheid` sagt, ob jemand Rückmeldung möchte. */
export function meldeKommuneWunsch(bescheid: boolean, weg?: KommuneWunschWeg): void {
  trackFeature("kommune_gewuenscht", weg ? { bescheid, weg } : { bescheid });
}

/** Woher ein Vorschlag kam: graue Fläche auf der Karte, Zeile „Nicht erfasst in
 *  der Nähe", Knopf in der Kartenleiste (ohne Fläche). Ohne Angabe: die Leiste
 *  „Fehlt dir eine Kommune?". */
export type KommuneWunschWeg = "karte" | "liste" | "karte_knopf";
