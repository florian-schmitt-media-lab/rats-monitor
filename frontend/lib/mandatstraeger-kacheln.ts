// Die Kacheln der Mandatsträger-Seite (Muster der Abos-Seite, lib/abos-
// uebersicht): welche es gibt, in welcher Reihenfolge sie stehen, welche
// ausgeblendet sind, welche gewählt ist, und was jede an Zahl und Statuszeile
// trägt.
//
// Anordnung wie die Heute-Seitenspalte (lib/heute-spalte): `reihenfolge` führt
// IMMER alle Kacheln, auch die ausgeblendeten, damit „Einblenden" eine Kachel
// an ihren alten Platz bringt. Gespeichert im Konto (lib/preferences,
// `mandKacheln` und `mandKachel`).
//
// Vier Kacheln stehen immer da, auch leer: man soll sehen, dass es sie gibt.
// Eine leere Kachel sagt, wie man sie füllt, statt nur „0" zu zeigen
// (Designziel, mockups/src/mandatstraeger/designziel.md).

import type { MandatstraegerTeil } from "./mandatstraeger";
import { feed, fenster, fensterSeit, FENSTER_TAGE, tagKurz } from "./veraenderungen";

export const KACHEL_IDS = ["veraenderungen", "ansichten", "raete", "beobachtet", "spitzenaemter"] as const;
export type KachelId = (typeof KACHEL_IDS)[number];

export type KachelAnordnung = { reihenfolge: KachelId[]; ausgeblendet: KachelId[] };

/** Im Standard ausgeblendet: erscheint nur, wenn jemand sie einblendet. */
const STANDARD_AUS: readonly KachelId[] = ["spitzenaemter"];

export const KACHELN_STANDARD: KachelAnordnung = {
  reihenfolge: [...KACHEL_IDS],
  ausgeblendet: [...STANDARD_AUS],
};

export function istKachelId(v: unknown): v is KachelId {
  return typeof v === "string" && (KACHEL_IDS as readonly string[]).includes(v);
}

function bekannte(v: unknown): KachelId[] {
  if (!Array.isArray(v)) return [];
  const out: KachelId[] = [];
  for (const x of v) if (istKachelId(x) && !out.includes(x)) out.push(x);
  return out;
}

/**
 * Macht aus einem gespeicherten (unsicheren) Stand eine gültige Anordnung.
 * Eine Kachel, die der Stand nicht kennt, kommt an ihren Standardplatz und mit
 * ihrer Standard-Sichtbarkeit: eine neu dazugebaute Kachel erscheint bei allen,
 * eine im Standard versteckte bleibt versteckt.
 */
export function normalisiereKacheln(roh: unknown): KachelAnordnung {
  if (!roh || typeof roh !== "object") return KACHELN_STANDARD;
  const obj = roh as Record<string, unknown>;
  const reihenfolge = bekannte(obj.reihenfolge);
  const ausgeblendet = bekannte(obj.ausgeblendet);
  KACHEL_IDS.forEach((id, platz) => {
    if (reihenfolge.includes(id)) return;
    reihenfolge.splice(Math.min(platz, reihenfolge.length), 0, id);
    if (STANDARD_AUS.includes(id) && !ausgeblendet.includes(id)) ausgeblendet.push(id);
  });
  return { reihenfolge, ausgeblendet };
}

export function sichtbareKacheln(s: KachelAnordnung): KachelId[] {
  return s.reihenfolge.filter((id) => !s.ausgeblendet.includes(id));
}

export type Richtung = "links" | "rechts";

/** Ein Schritt unter den sichtbaren; geht er nicht, kommt dasselbe Objekt zurück. */
export function verschiebe(s: KachelAnordnung, id: KachelId, richtung: Richtung): KachelAnordnung {
  const sichtbar = sichtbareKacheln(s);
  const i = sichtbar.indexOf(id);
  const j = richtung === "links" ? i - 1 : i + 1;
  if (i < 0 || j < 0 || j >= sichtbar.length) return s;
  [sichtbar[i], sichtbar[j]] = [sichtbar[j], sichtbar[i]];
  let k = 0;
  const reihenfolge = s.reihenfolge.map((x) => (s.ausgeblendet.includes(x) ? x : sichtbar[k++]));
  return { reihenfolge, ausgeblendet: s.ausgeblendet };
}

export const kannVerschieben = (s: KachelAnordnung, id: KachelId, r: Richtung) => verschiebe(s, id, r) !== s;

export function blendeAus(s: KachelAnordnung, id: KachelId): KachelAnordnung {
  if (s.ausgeblendet.includes(id)) return s;
  return { reihenfolge: s.reihenfolge, ausgeblendet: [...s.ausgeblendet, id] };
}

export function blendeEin(s: KachelAnordnung, id: KachelId): KachelAnordnung {
  if (!s.ausgeblendet.includes(id)) return s;
  return { reihenfolge: s.reihenfolge, ausgeblendet: s.ausgeblendet.filter((x) => x !== id) };
}

export function istStandard(s: KachelAnordnung): boolean {
  const gleich = (a: readonly string[], b: readonly string[]) =>
    a.length === b.length && a.every((x, i) => x === b[i]);
  return (
    gleich(s.reihenfolge, KACHELN_STANDARD.reihenfolge) &&
    gleich([...s.ausgeblendet].sort(), [...KACHELN_STANDARD.ausgeblendet].sort())
  );
}

/** Die gespeicherte Wahl, solange sie sichtbar ist; sonst die erste sichtbare. */
export function gewaehlteKachel(gespeichert: string | null, s: KachelAnordnung): KachelId | null {
  const sichtbar = sichtbareKacheln(s);
  if (istKachelId(gespeichert) && sichtbar.includes(gespeichert)) return gespeichert;
  return sichtbar[0] ?? null;
}

// ---- Zahl und Statuszeile -------------------------------------------------------

export type KachelStand = {
  /** `null`: keine Angabe möglich (lieber schweigen als 0 behaupten). */
  zahl: number | null;
  einheit: string;
  status: string;
  leer: boolean;
};

export const KACHEL_NAME: Record<KachelId, string> = {
  veraenderungen: "Veränderungen",
  ansichten: "Eigene Ansichten",
  raete: "Räte",
  beobachtet: "Beobachtet",
  spitzenaemter: "Spitzenämter",
};

const mehrzahl = (n: number, eins: string, mehr: string) => (n === 1 ? eins : mehr);

export function kachelStaende({
  teil,
  heute,
  ansichten,
  beobachtet,
  neueMeldungen,
}: {
  teil: MandatstraegerTeil;
  heute: Date;
  ansichten: number;
  beobachtet: number;
  neueMeldungen: number;
}): Record<KachelId, KachelStand> {
  const imFenster = feed(teil.veraenderungen, heute);
  const geprueft = teil.geprueft ? `geprüft am ${tagKurz(teil.geprueft)}` : "";
  const zeitraum = fenster(teil.erfasstSeit, heute);
  const ab = fensterSeit(teil.erfasstSeit, heute);
  const seit = ab ? `Seit ${ab}` : `Seit ${FENSTER_TAGE} Tagen`;
  const veraenderungen: KachelStand = !teil.geprueft
    ? { zahl: null, einheit: "", status: "Der erste Abgleich steht noch aus", leer: true }
    : imFenster.length === 0
      ? { zahl: 0, einheit: zeitraum, status: `${seit} keine erkannt, ${geprueft}`, leer: true }
      : { zahl: imFenster.length, einheit: zeitraum, status: `Zuletzt ${geprueft}`, leer: false };

  // Das Journal kennt nur das Portal: die Gemeindevertretungen eines Amts
  // (`kommune` gesetzt) bekommen deshalb keine Zahl, statt alle eine falsche.
  const kommunenMitEreignis = new Set(imFenster.map((e) => e.kommune));
  const raeteMit = teil.raete.filter((r) => !r.kommune && kommunenMitEreignis.has(r.stadt)).length;
  const raete: KachelStand = teil.raete.length
    ? {
        zahl: teil.raete.length,
        einheit: "im Gebiet",
        status: raeteMit
          ? `${raeteMit} mit Veränderungen ${zeitraum}`
          : `Keine Veränderung ${zeitraum}`,
        leer: false,
      }
    : { zahl: null, einheit: "", status: "Die Sitzverteilung wird noch zusammengestellt", leer: true };

  const spitzen = teil.zeilen.filter((z) => z.status === "amtierend" && z.raenge.includes(1)).length;

  return {
    veraenderungen,
    ansichten: ansichten
      ? { zahl: ansichten, einheit: "gespeichert", status: "Gespeicherte Filter, auf all deinen Geräten", leer: false }
      : { zahl: 0, einheit: "gespeichert", status: "Noch keine. Filter setzen und speichern", leer: true },
    raete,
    beobachtet: beobachtet
      ? {
          zahl: beobachtet,
          einheit: mehrzahl(beobachtet, "Person", "Personen"),
          status: neueMeldungen
            ? `${neueMeldungen} ${mehrzahl(neueMeldungen, "neue Meldung", "neue Meldungen")}`
            : "Keine neuen Meldungen",
          leer: false,
        }
      : { zahl: 0, einheit: "Personen", status: "Noch niemand. Im Dossier beobachten", leer: true },
    spitzenaemter: {
      zahl: spitzen,
      einheit: "im Gebiet",
      status: "Spitzenämter in Kommunen und Ortsteilen",
      leer: spitzen === 0,
    },
  };
}
