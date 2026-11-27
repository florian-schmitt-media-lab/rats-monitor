// Die Beratungsfolge als rechte Spalte der Vorlagen-Karte (Explorer und
// Vorlagenseite; Entwurf mockups/src/explorer-rechte-spalte/variante-1.html).
//
// Hier liegt die Regel, die Ansicht rendert nur: welche Station erledigt ist,
// welche der nächste Termin, was ohne Datum offen bleibt, wo Kalender und Abo
// stehen und wie eine lange Kette gekappt wird. „Heute" kommt als Argument
// (Berliner Zeit, im Browser nach dem Mount), weil die Seiten ISR-gecacht sind:
// in Python wäre „nächster Termin" morgens bis zu 14 h falsch
// (frontend/CLAUDE.md, wie lib/beschluss-status).

import type { Beratung } from "./explorer-data";
import { sortiereBeratungen } from "./beratungsfolge";
import { stationsErgebnis } from "./beratungsergebnis";
import { matchGremium, type Gremium, type GremiumLookup } from "./gremien";
import { sitzungsSchluessel } from "./sitzungs-lookup";
import type { KalenderEingabe } from "./kalender-eintrag";
import type { GremiumRef, SitzungRef } from "./abo-gremien";

/**
 * - `erledigt`: Termin vor heute.
 * - `naechst`: der früheste Termin ab heute (höchstens einer je Kette).
 * - `kuenftig`: weitere Termine nach dem nächsten.
 * - `offen`: kein Termin eingetragen (noch nicht angesetzt).
 * - `still`: kommt nach einem Rückzug („zurückgezogen"). Ob das Gremium
 *   dazu je tagt, ist offen; die Ansicht nennt nur Gremium und Rolle.
 */
export type StationZustand = "erledigt" | "naechst" | "kuenftig" | "offen" | "still";

export type Station = {
  beratung: Beratung;
  zustand: StationZustand;
  /** Ergebnis-Wert der Allowlist (lib/beratungsergebnis), null bei Freitext oder ohne Vermerk. */
  ergebnis: string | null;
  /** Das Gremium, nur bei eindeutigem Namen (bei Mehrdeutigkeit kein Treffer). */
  gremium: Gremium | null;
  /** Kalendertermin, nur an künftigen Stationen mit eindeutig bekannter Sitzung. */
  kalender: KalenderEingabe | null;
  /** Das Abo-Angebot; höchstens eine Station je Kette trägt es. */
  abo: StationAbo | null;
};

/**
 * Sitzungs-Abo, wo die künftige Sitzung bekannt ist (Mail zu Einladung,
 * Tagesordnung und Protokoll genau dieser Sitzung, endet von selbst);
 * sonst Gremien-Abo (die Mail kommt, sobald das Gremium eine Sitzung ansetzt).
 */
export type StationAbo =
  | { typ: "sitzung"; gremium: GremiumRef; sitzung: SitzungRef }
  | { typ: "gremium"; gremium: GremiumRef };

export function baueStationen(args: {
  vorlage: { slug: string; stadt: string | null; kommune?: string | null };
  beratungen: readonly Beratung[] | null | undefined;
  heuteIso: string;
  lookup: GremiumLookup;
  /** Termine unter `sitzungsSchluessel` (lib/kalender-eintrag); fehlt er, gibt es keinen Kalender. */
  kalenderTermine?: Record<string, KalenderEingabe>;
  /** Die Vorlage ist laut Beschluss-Status zurückgezogen (auch ohne Vermerk an einer Station). */
  zurueckgezogen?: boolean;
}): Station[] {
  const { vorlage } = args;
  const kette = sortiereBeratungen([...(args.beratungen ?? [])]);
  // Nach einem Rückzug gibt es keinen „nächsten Termin" mehr.
  const rueckzug = kette.findIndex((b) => stationsErgebnis(b.beschluss) === "zurueckgezogen");
  const naechstesDatum = kette
    .filter((_, i) => rueckzug < 0 || i < rueckzug)
    .map((b) => b.sitzungsdatum?.slice(0, 10) ?? "")
    .filter((d) => d && d >= args.heuteIso)
    .sort()[0];
  let naechsteVergeben = false;
  const stationen: Station[] = kette.map((beratung, i) => {
    const datum = beratung.sitzungsdatum?.slice(0, 10) ?? "";
    let zustand: StationZustand;
    // Die Station mit dem Rückzug ist abgeschlossen, auch ohne oder mit künftigem Datum.
    if ((datum && datum < args.heuteIso) || i === rueckzug) zustand = "erledigt";
    else if (rueckzug >= 0 && i > rueckzug) zustand = "still";
    else if (!datum) zustand = "offen";
    else if (datum === naechstesDatum && !naechsteVergeben) {
      zustand = "naechst";
      naechsteVergeben = true;
    } else zustand = "kuenftig";
    const kuenftig = zustand === "naechst" || zustand === "kuenftig";
    const schluessel = kuenftig ? sitzungsSchluessel(vorlage.slug, beratung.gremium, datum) : null;
    return {
      beratung,
      zustand,
      ergebnis: stationsErgebnis(beratung.beschluss),
      gremium: matchGremium(args.lookup, beratung.gremium, vorlage.kommune),
      kalender: (schluessel && args.kalenderTermine?.[schluessel]) || null,
      abo: null,
    };
  });

  // Das Abo steht am nächsten Termin, sonst an der ersten Station ohne Termin.
  // Eine Station je Karte: drei Glocken für drei offene Stationen wären eine
  // Knopfleiste (Hick).
  // Nach einem Rückzug gibt es nichts mehr zu verfolgen.
  const ziel =
    rueckzug >= 0 || args.zurueckgezogen
      ? undefined
      : (stationen.find((s) => s.zustand === "naechst") ?? stationen.find((s) => s.zustand === "offen"));
  if (ziel?.gremium) {
    const gremium: GremiumRef = {
      slug: vorlage.slug,
      stadt: vorlage.stadt ?? "",
      id: ziel.gremium.id,
      name: ziel.gremium.name,
      kommune: vorlage.kommune ?? null,
    };
    const k = ziel.kalender;
    ziel.abo = k
      ? {
          typ: "sitzung",
          gremium,
          sitzung: { id: k.sitzungId, sitzungsdatum: k.datum, uhrzeit: k.uhrzeit, ort: k.ort },
        }
      : { typ: "gremium", gremium };
  }
  return stationen;
}

/** Ab so vielen Stationen wird die Kette gekappt (10 % der Vorlagen haben drei oder mehr). */
export const KAPPUNG_AB = 5;

export type KettenZeile =
  | { art: "station"; station: Station; index: number }
  | { art: "mehr"; anzahl: number; index: number };

/**
 * Die Zeilen der Kette. Ab `KAPPUNG_AB` Stationen bleiben die letzte erledigte,
 * die mit dem Abo bzw. dem nächsten Termin und die letzte (meist die
 * Entscheidung) stehen; jede Lücke dazwischen wird EINE Sammelzeile an ihrer
 * Stelle („+2 weitere Stationen"), nichts verschwindet still. `index` ist die
 * Position der ersten Station der Zeile in der Kette.
 */
export function kappeKette(stationen: readonly Station[], offen: boolean): KettenZeile[] {
  const alle = (): KettenZeile[] =>
    stationen.map((station, index) => ({ art: "station", station, index }));
  if (offen || stationen.length < KAPPUNG_AB) return alle();

  const bleibt = new Set<number>([stationen.length - 1]);
  const erledigt = stationen.map((s) => s.zustand).lastIndexOf("erledigt");
  if (erledigt >= 0) bleibt.add(erledigt);
  const vorn = stationen.findIndex((s) => s.zustand === "naechst");
  const ziel = vorn >= 0 ? vorn : stationen.findIndex((s) => s.zustand === "offen");
  if (ziel >= 0) bleibt.add(ziel);

  const zeilen: KettenZeile[] = [];
  stationen.forEach((station, index) => {
    if (bleibt.has(index)) {
      zeilen.push({ art: "station", station, index });
      return;
    }
    const letzte = zeilen[zeilen.length - 1];
    if (letzte?.art === "mehr") letzte.anzahl++;
    else zeilen.push({ art: "mehr", anzahl: 1, index });
  });
  return zeilen;
}

/** Bis so viele Anlagen stehen alle da, darüber drei plus „+N weitere Anlagen". */
export const ANLAGEN_SICHTBAR = 3;

export function kappeAnlagen<T>(anlagen: readonly T[], offen: boolean): { sichtbar: T[]; versteckt: number } {
  if (offen || anlagen.length <= ANLAGEN_SICHTBAR) return { sichtbar: [...anlagen], versteckt: 0 };
  return { sichtbar: anlagen.slice(0, ANLAGEN_SICHTBAR), versteckt: anlagen.length - ANLAGEN_SICHTBAR };
}

export function mehrStationenText(n: number): string {
  return `+${n} weitere ${n === 1 ? "Station" : "Stationen"}`;
}

export function mehrAnlagenText(n: number): string {
  return `+${n} weitere ${n === 1 ? "Anlage" : "Anlagen"}`;
}

/** Trägt keine Station einen Termin? Dann steht „Termine noch offen" einmal im Kopf statt an jeder Station. */
export function alleOhneTermin(stationen: readonly Station[]): boolean {
  return stationen.length > 0 && stationen.every((s) => !s.beratung.sitzungsdatum);
}

export type Kompakt = {
  /** naechst: nächster Termin; erledigt: letzte Station mit Termin; offen: kein Termin; anlagen: nur Anlagen. */
  art: "naechst" | "erledigt" | "offen" | "anlagen";
  station: Station | null;
  /** Was die aufgeklappte Kette zusätzlich zeigt („2 Stationen · 1 Anlage"), leer, wenn nichts. */
  unterzeile: string;
  /** Nichts dahinter: die Zeile ist kein Knopf. */
  statisch: boolean;
};

/**
 * Die eine Zeile, die in einer schmalen Karte für die ganze Spalte steht: die
 * Station, die den Stand sagt (nächster Termin, sonst die letzte erledigte),
 * darunter, was beim Aufklappen dazukommt.
 */
export function kompaktZeile(stationen: readonly Station[], anlagen: number): Kompakt {
  const teile = [
    stationen.length > 1 ? `${stationen.length} Stationen` : "",
    anlagen > 0 ? `${anlagen} ${anlagen === 1 ? "Anlage" : "Anlagen"}` : "",
  ].filter(Boolean);
  const unterzeile = teile.join(" · ");
  const statisch = !unterzeile;
  if (stationen.length === 0) return { art: "anlagen", station: null, unterzeile, statisch };
  const naechst = stationen.find((s) => s.zustand === "naechst");
  if (naechst) return { art: "naechst", station: naechst, unterzeile, statisch };
  const erledigt = [...stationen].reverse().find((s) => s.zustand === "erledigt");
  if (erledigt) return { art: "erledigt", station: erledigt, unterzeile, statisch };
  return { art: "offen", station: null, unterzeile, statisch };
}
