// Wirkungszahlen der Gebiets-Auswahl („Was das bewirkt").
//
// Gerechnet wird SERVERSEITIG, weil die Grundlage (explorer.json, 5,6 MB) nicht in
// den Browser darf. Der Server liefert nur die Aggregate JE KOMMUNE; die Summe der
// aktuellen Auswahl bildet der Client daraus selbst — so springen die Zahlen bei
// jedem Häkchen sofort um, ohne Server-Roundtrip.

import { memberFacet, stadtFacet, type FacetInput } from "./filter-sort";
import { gemeindeSchluessel } from "./preferences";
import { kommuneZustandAuswahl, type Gebiet } from "./gebiet";

/** Aggregat einer Kommune (Top-Facette) oder einer Mitgliedsgemeinde. */
export type KommunenWirkung = {
  /** Vorlagen der letzten 12 Monate. */
  dokumente: number;
  /** Dokumente der letzten 30 Tage — Grundlage des Tagesschnitts. */
  letzte30: number;
  /**
   * Dokumente der Sitzungen im Fenster (Einladung, Tagesordnung, Niederschrift,
   * Beschlussübersicht …) — die zweite Hälfte des Bestands, die `dokumente`
   * NICHT enthält.
   */
  sitzungsdokumente: number;
  /** Gremien mit Sitzungskalender (mindestens eine Sitzung im Fenster). */
  gremien: number;
};

/** Schlüssel: Top-Facette (`"Melle"`) oder `gemeinde:<Name>`. */
export type WirkungsIndex = Record<string, KommunenWirkung>;

export type WirkungsSumme = {
  kommunen: number;
  dokumente: number;
  /** Schnitt über die vollen 12 Monate, auf eine Nachkommastelle. */
  proTag: number;
  /** Rohzahl der letzten 30 Tage — Grundlage von `letzte30ProTag`. */
  letzte30: number;
  /**
   * Die letzten 30 Tage in DERSELBEN Einheit wie `proTag`.
   *
   * Neben dem Schnitt darf keine Rohzahl stehen: „8,9 pro Tag" und daneben
   * „in den letzten 30 Tagen waren es 18" liest sich wie ein Widerspruch,
   * weil die Einheiten wechseln (Rate gegen Menge). Erst als Rate zeigt der
   * Zusatz, was er zeigen soll — nämlich wie ruhig oder lebhaft es GERADE ist.
   */
  letzte30ProTag: number;
  gremien: number;
};

type VorlageLike = FacetInput & { freigabedatum?: string | null };
type SitzungLike = FacetInput & {
  gremium?: string | null;
  sitzungsdatum?: string | null;
  dokumente?: readonly unknown[] | null;
};

function tageVorher(isoDatum: string, tage: number): string {
  const d = new Date(`${isoDatum}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - tage);
  return d.toISOString().slice(0, 10);
}

function leer(): KommunenWirkung {
  return { dokumente: 0, letzte30: 0, sitzungsdokumente: 0, gremien: 0 };
}

/**
 * Rechnet die Aggregate je Kommune aus den beiden Indexen.
 *
 * Samtgemeinden erscheinen DOPPELT: einmal als Top-Facette mit allen Dokumenten
 * ihrer Mitgliedsräte, einmal je Mitglied unter `gemeinde:<Name>`. Der Client
 * nimmt je nach Auswahl das eine ODER die anderen, nie beides (s. summiereWirkung).
 */
export function wirkungProKommune(
  explorer: readonly VorlageLike[],
  sitzungen: readonly SitzungLike[],
  heute: string
): WirkungsIndex {
  const grenze12 = tageVorher(heute, 365);
  const grenze30 = tageVorher(heute, 30);
  const index: WirkungsIndex = {};
  // Gremien werden erst als Namensmengen gesammelt und am Ende gezählt —
  // dasselbe Gremium hält viele Sitzungen.
  const gremienJeKey = new Map<string, Set<string>>();

  const eintrag = (key: string) => (index[key] ??= leer());
  const gremien = (key: string) => {
    let set = gremienJeKey.get(key);
    if (!set) gremienJeKey.set(key, (set = new Set()));
    return set;
  };

  for (const v of explorer) {
    const datum = v.freigabedatum;
    if (!datum || datum < grenze12) continue;
    const top = stadtFacet(v);
    if (!top) continue;
    const member = memberFacet(v);
    const keys = member ? [top, gemeindeSchluessel(member)] : [top];
    for (const key of keys) {
      const e = eintrag(key);
      e.dokumente += 1;
      if (datum >= grenze30) e.letzte30 += 1;
    }
  }

  for (const s of sitzungen) {
    const datum = s.sitzungsdatum;
    // Künftige Termine zählen mit — ein Sitzungskalender lebt von ihnen.
    if (!datum || datum < grenze12) continue;
    const top = stadtFacet(s);
    if (!top) continue;
    const member = memberFacet(s);
    const keys = member ? [top, gemeindeSchluessel(member)] : [top];
    const anzahl = s.dokumente?.length ?? 0;
    for (const key of keys) eintrag(key).sitzungsdokumente += anzahl;
    // Der Gremienname fehlt vereinzelt; die Dokumente der Sitzung zählen
    // trotzdem, nur der Sitzungskalender kann sie nicht einordnen.
    const name = (s.gremium || "").trim();
    if (!name) continue;
    for (const key of keys) gremien(key).add(name);
  }

  for (const [key, set] of gremienJeKey) eintrag(key).gremien = set.size;
  return index;
}

/**
 * Summiert die Aggregate der aktuellen Auswahl.
 *
 * Ist eine Samtgemeinde ganz gewählt, zählt ihr Top-Aggregat; sind einzelne
 * Mitglieder gewählt, zählen deren Aggregate. Nie beides — sonst stünden die
 * Dokumente der Mitgliedsräte doppelt in der Summe.
 */
export function summiereWirkung(
  index: WirkungsIndex,
  gebiet: Gebiet,
  alleKommunen: readonly string[],
  mitgliederVon: (top: string) => readonly string[]
): WirkungsSumme {
  let kommunen = 0;
  let dokumente = 0;
  let letzte30 = 0;
  let gremien = 0;

  const addiere = (key: string) => {
    const e = index[key];
    if (!e) return;
    dokumente += e.dokumente;
    letzte30 += e.letzte30;
    gremien += e.gremien;
  };

  for (const top of alleKommunen) {
    const mitglieder = mitgliederVon(top);
    const zustand = kommuneZustandAuswahl(top, mitglieder, gebiet);
    if (zustand === "aus") continue;
    kommunen += 1;
    if (gebiet === null || gebiet.has(top) || mitglieder.length === 0) {
      addiere(top);
    } else {
      for (const m of mitglieder) {
        if (gebiet.has(gemeindeSchluessel(m))) addiere(gemeindeSchluessel(m));
      }
    }
  }

  // **Gerechnet wird über die vollen 12 Monate, NICHT über die letzten 30 Tage.**
  // Kommunalpolitik hat eine Sommerpause, und die ist kein Randeffekt: gemessen
  // am 11.08.2026 lagen im Juli 15 Vorlagen gegen 428 im Juni, im Juli 2025
  // waren es 12. Die 30-Tage-Zahl fiele in diesem Fenster auf „1 pro Tag" und
  // im Herbst auf „14" — dieselbe Auswahl, dreizehnfacher Unterschied, ohne dass
  // sich am Gebiet etwas geändert hätte. „Im Schnitt" soll die typische Menge
  // beziffern, an der jemand seine Auswahl misst, nicht die Ferienlage.
  return {
    kommunen,
    dokumente,
    proTag: Math.round((dokumente / 365) * 10) / 10,
    letzte30,
    letzte30ProTag: Math.round((letzte30 / 30) * 10) / 10,
    gremien,
  };
}

/**
 * Die Zusatzzeile für eine Kommune, deren Zahl in der Liste 0 lautet.
 *
 * Die Zahl an der Kachel zählt VORLAGEN. Amt Probemark stellt keine einzige ein (die
 * Quelle führt je Sitzung genau Bekanntmachung und Niederschrift), hat aber über hundert
 * Sitzungsdokumente und etliche Gremien — ohne diesen Satz steht dort eine nackte 0
 * und liest sich als „hier ist nichts erfasst", obwohl das Häkchen einen
 * vollen Sitzungskalender ins Gebiet holt.
 *
 * Bewusst eine reine BESCHREIBUNG des Gemessenen und keine Aussage über das
 * RIS („dieses Portal veröffentlicht keine Vorlagen"): dass die Quelle sie
 * strukturell nicht hergibt, ist nur für Amt Probemark nachgesehen (`paritaet.py`,
 * `QUELLENGRENZEN`) — bei einer kleinen Gemeinde kann dieselbe 0 schlicht eine
 * ruhige Jahreshälfte sein.
 */
export function ohneVorlagenSatz(w: KommunenWirkung | undefined): string | null {
  if (!w || w.dokumente > 0 || w.sitzungsdokumente < 1) return null;
  const n = w.sitzungsdokumente.toLocaleString("de-DE");
  return `keine Vorlagen, ${n} ${w.sitzungsdokumente === 1 ? "Sitzungsdokument" : "Sitzungsdokumente"}`;
}
