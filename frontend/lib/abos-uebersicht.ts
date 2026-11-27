// Die Seite „Abos" (`/abos`, Entwurf mockups/src/gremien-abos/variante-G.html,
// vierte Kachel Storyalarm aus mockups/src/storyalarm/variante-6.html):
// vier Kacheln, die zugleich die Reiter sind, darunter die Liste der gewählten
// Art. Hier steht, was die Kacheln zählen und sagen und wie die Gremien-Liste
// geordnet ist. Die Komponente rendert nur.
//
// Jede Zeile hängt am heutigen Datum (nächste Mail, Abgeschlossen) und wird
// deshalb erst nach dem Mount im Browser gerechnet.

import type { Abo } from "./abo";
import { istPersonAbo, teileNachTyp } from "./abo-person";
import {
  abweichungen,
  ende,
  istAbgeschlossen,
  letzteMeldungText,
  naechsteMail,
  naechsteMailText,
  naechsterLauf,
  TAKTE,
  taktLabel,
  type LetzteMeldung,
  type Takt,
} from "./abo-gremien";
import { taktSatz } from "./abo-storyalarm";
import { datumInBerlin } from "./format-date";

export type AboArt = "gremien" | "themen" | "personen" | "storyalarm";

export const ABO_ARTEN: readonly AboArt[] = ["gremien", "themen", "personen", "storyalarm"];

/**
 * Die gewählte Kachel aus `?art=`. Gremien sind der Standard (Pareto: sie
 * machen bei einer Lokalredakteurin den Großteil der Abos aus). Ein doppelter
 * Parameter nimmt den ersten Wert, ein unbekannter fällt auf den Standard.
 */
export function artAusQuery(wert: string | string[] | null | undefined): AboArt {
  return angefragteArt(wert) ?? "gremien";
}

/** Die Art aus `?art=`, `null` ohne (gültigen) Parameter. */
export function angefragteArt(wert: string | string[] | null | undefined): AboArt | null {
  const roh = Array.isArray(wert) ? wert[0] : wert;
  return (ABO_ARTEN as readonly string[]).includes(roh ?? "") ? (roh as AboArt) : null;
}

/**
 * Welche Kachel /abos zeigt: ein Link mit `?art=` gewinnt; ohne (die
 * Navigation) die zuletzt gewählte aus dem Konto (lib/preferences `aboArt`),
 * sonst Gremien.
 */
export function startArt(
  wert: string | string[] | null | undefined,
  gespeichert: string | null,
): AboArt {
  return angefragteArt(wert) ?? artAusQuery(gespeichert);
}

// Immer mit Parameter: ohne zeigt /abos die zuletzt gewählte Art (startArt),
// ein Link auf die Gremien soll aber bei den Gremien landen.
export function artHref(art: AboArt): string {
  return `/abos?art=${art}`;
}

export function zahlWort(n: number): string {
  return n === 1 ? "Abo" : "Abos";
}

// ---------------------------------------------------------- Gremien-Tafel

export type GremienTafel = { laufend: Abo[]; abgeschlossen: Abo[] };

function istEigenesGremienAbo(a: Abo): boolean {
  return (a.typ === "gremium" || a.typ === "sitzung") && !!a.gremien && !a.beispiel;
}

/**
 * Die Gremien-Tafel: erst die Gremien nach Name, dann die Sitzungen nach
 * Datum (die nächste oben). Abgeschlossenes steht getrennt, das zuletzt
 * beendete zuerst, damit es zugeklappt ans Ende der Liste kann.
 */
export function gremienTafel(abos: Abo[], heute: string): GremienTafel {
  const eigene = abos.filter(istEigenesGremienAbo);
  const laufend = eigene.filter((a) => !istAbgeschlossen(a, heute));
  const abgeschlossen = eigene.filter((a) => istAbgeschlossen(a, heute));
  laufend.sort((a, b) => {
    if (a.typ !== b.typ) return a.typ === "gremium" ? -1 : 1;
    if (a.typ === "sitzung") {
      return (a.gremien!.sitzung?.sitzungsdatum ?? "").localeCompare(b.gremien!.sitzung?.sitzungsdatum ?? "");
    }
    return a.titel.localeCompare(b.titel, "de");
  });
  // Ohne Ende (über den Link beendet) zählt es als eben beendet.
  const schluss = (a: Abo) => (a.gremien ? ende(a.gremien) : null) ?? "9999-12-31";
  abgeschlossen.sort((a, b) => schluss(b).localeCompare(schluss(a)));
  return { laufend, abgeschlossen };
}

/**
 * Ein Satz als Urteil über die Bündelung (Prägnanz): „Täglich: 2 Abos in
 * einer Mail. Wöchentlich: 1. Sofort: 1." Der häufigste Takt steht vorn, bei
 * Gleichstand die Reihenfolge der Takte, Sofort zuletzt. Ohne laufendes Abo
 * schweigt er.
 */
export function buendelSatz(laufend: Abo[]): string {
  const zaehler = new Map<Takt, number>();
  for (const a of laufend) {
    if (!a.gremien) continue;
    zaehler.set(a.gremien.takt, (zaehler.get(a.gremien.takt) ?? 0) + 1);
  }
  // Sofort steht bei Gleichstand hinten: es bündelt kaum (eine Mail je Lauf).
  const rang = (t: Takt) => (t === "sofort" ? TAKTE.length : TAKTE.findIndex((x) => x.wert === t));
  const eintraege = [...zaehler.entries()].sort((a, b) => b[1] - a[1] || rang(a[0]) - rang(b[0]));
  return eintraege
    .map(([takt, n], i) => {
      if (i > 0) return `${taktLabel(takt)}: ${n}.`;
      return n === 1 ? `${taktLabel(takt)}: 1 Abo.` : `${taktLabel(takt)}: ${n} Abos in einer Mail.`;
    })
    .join(" ");
}

/** Wie viele laufende Abos desselben Takts es außer diesem gibt (für `taktHilfe`). */
export function andereMitTakt(laufend: Abo[], takt: Takt, ausser: string | null): number {
  return laufend.filter((a) => a.id !== ausser && a.gremien?.takt === takt).length;
}

// ---------------------------------------------------------------- Kacheln

export type KachelStand = {
  anzahl: number;
  /** Erste Statuszeile: wann die nächste Mail frühestens kommt. */
  naechste: string;
  /** Zweite Statuszeile: was zuletzt kam. `null` = keine Angabe möglich. */
  zuletzt: string | null;
};

export type GremienKachel = KachelStand & { abmeldungen: number };

/**
 * Die Kachel „Gremien & Sitzungen". Die Abmeldungen zählt sie mit, damit eine
 * Abweichung auch dann auffällt, wenn eine andere Liste offen ist (Selective
 * Attention). „Zuletzt" ist die jüngste Meldung über alle laufenden Abos,
 * keine Summe der Mails: eine Sammelmail deckt mehrere Abos ab, eine Summe
 * zählte sie mehrfach.
 */
export function kachelGremien(abos: Abo[], jetzt: Date, heute: string): GremienKachel {
  const { laufend } = gremienTafel(abos, heute);
  if (laufend.length === 0) {
    return { anzahl: 0, abmeldungen: 0, naechste: "Noch kein Gremium abonniert", zuletzt: null };
  }
  let frueheste: Date | null = null;
  let juengste: LetzteMeldung | null = null;
  let standBekannt = false;
  let abmeldungen = 0;
  for (const a of laufend) {
    const d = a.gremien!;
    abmeldungen += abweichungen(d.empfaenger).length;
    const z = naechsteMail(d, jetzt);
    if (!frueheste || z < frueheste) frueheste = z;
    if (d.stand) {
      standBekannt = true;
      const lm = d.stand.letzte_meldung;
      if (lm && (!juengste || lm.datum > juengste.datum)) juengste = lm;
    }
  }
  return {
    anzahl: laufend.length,
    abmeldungen,
    naechste: `Nächste Mail frühestens ${naechsteMailText(frueheste!, jetzt)}`,
    zuletzt: juengste
      ? `Zuletzt: ${letzteMeldungText(juengste)}`
      : standBekannt
        ? "Noch nichts gemeldet"
        : null,
  };
}

/** Themen und Personen laufen im Zustell-Lauf um 6:30 Uhr (`abo_lauf.py`). */
const ZUSTELL_LAUF: [number, number] = [6, 30];

/**
 * Wann frühestens die nächste Themen- oder Personen-Mail kommt. Täglich ist
 * das der nächste Morgenlauf. Bei nur wöchentlichen Abos hängt der Tag an der
 * letzten Zustellung, die `GET /abos` für diese Typen nicht mitliefert; die
 * Kachel nennt dann keinen Tag, statt einen zu raten.
 */
function naechsteThemenMail(rhythmen: string[], jetzt: Date): string {
  // Unbekanntes und das abgeschaffte „sofort" laufen täglich (abo_zustellung.normiere_rhythmus).
  if (rhythmen.some((r) => r !== "woechentlich")) {
    return `Nächste Mail frühestens ${naechsteMailText(naechsterLauf(jetzt, [ZUSTELL_LAUF]), jetzt)}`;
  }
  return "Einmal pro Woche, wenn es Neues gibt";
}

function laufendeEigene(a: Abo): boolean {
  return a.aktiv !== false && !a.beispiel;
}

export function kachelThemen(abos: Abo[], jetzt: Date): KachelStand {
  const themen = teileNachTyp(abos).themen.filter(laufendeEigene);
  if (themen.length === 0) return { anzahl: 0, naechste: "Noch kein Thema abonniert", zuletzt: null };
  return {
    anzahl: themen.length,
    naechste: naechsteThemenMail(
      themen.map((a) => a.rhythmus),
      jetzt,
    ),
    zuletzt: null,
  };
}

const WOCHE_MS = 7 * 86_400_000;

export function kachelPersonen(abos: Abo[], jetzt: Date): KachelStand {
  const personen = abos.filter((a) => istPersonAbo(a) && laufendeEigene(a));
  if (personen.length === 0) return { anzahl: 0, naechste: "Noch niemand beobachtet", zuletzt: null };
  const grenze = jetzt.getTime() - WOCHE_MS;
  const frisch = personen
    .flatMap((a) => a.meldungen)
    .filter((m) => {
      const t = new Date(m.gemeldet_am).getTime();
      return Number.isFinite(t) && t >= grenze;
    }).length;
  return {
    anzahl: personen.length,
    naechste: naechsteThemenMail(
      personen.map((a) => a.rhythmus),
      jetzt,
    ),
    zuletzt:
      frisch === 0
        ? "Diese Woche nichts Neues"
        : `${frisch} ${frisch === 1 ? "Meldung" : "Meldungen"} in den letzten 7 Tagen`,
  };
}

// ------------------------------------------------------------- Storyalarm

/** Das eine laufende Storyalarm-Abo der Adresse (ein Abo je Adresse), sonst null. */
export function storyalarmAboAus(abos: Abo[]): Abo | null {
  return abos.find((a) => a.typ === "storyalarm" && !!a.storyalarm && laufendeEigene(a)) ?? null;
}

/**
 * Die Kachel „Storyalarm": Takt und letzte Mail. Ein Datum der nächsten Mail
 * nennt sie nicht: ob morgen eine kommt, hängt am Nachtlauf, nicht am Takt.
 */
export function kachelStoryalarm(abos: Abo[]): KachelStand {
  const abo = storyalarmAboAus(abos);
  if (!abo?.storyalarm) return { anzahl: 0, naechste: "Noch nicht abonniert", zuletzt: null };
  const d = abo.storyalarm;
  const takt = taktSatz(d.takt);
  const naechste =
    d.takt.art === "sofort"
      ? "Sofort, morgens nach dem Nachtlauf"
      : `${takt.charAt(0).toUpperCase()}${takt.slice(1)}, wenn es Neues gibt`;
  const t = d.letzteZustellung ? new Date(d.letzteZustellung) : null;
  const zuletzt =
    t && Number.isFinite(t.getTime()) ? `Zuletzt: Mail am ${datumInBerlin(t)}` : "Noch keine Mail";
  return { anzahl: 1, naechste, zuletzt };
}
