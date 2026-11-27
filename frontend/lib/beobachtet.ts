// Beobachtete Personen auf der Mandatsträger-Übersicht: die reine Logik hinter
// der Glocke an der Zeile, der Pille „Beobachtet N" und den Karten der
// Startfläche.
//
// Wie überall im Abo-Bereich liegt hier KEINE Fachlogik — die steckt im
// Python-Dienst (`abo_person.py`, `abo_lauf.py`). Hier steht nur, wie seine
// Antworten für diese eine Ansicht sortiert, gezählt und in Sätze übersetzt
// werden.

import { istPersonAbo, type Meldung } from "./abo-person";
import { istMeldungUngelesen } from "./meldungen";

/**
 * Wie lange eine Meldung als „neu" gilt.
 *
 * Drei Wochen, weil der Takt der Kommunalpolitik der Sitzungsrhythmus ist:
 * Ausschüsse tagen alle vier bis acht Wochen. Ein Band, das nach zwei Tagen
 * verschwindet, hätte kaum je jemand gesehen; eines, das ein Vierteljahr
 * stehen bleibt, sagt nichts mehr über „neu".
 */
export const NEU_FENSTER_TAGE = 21;

export type Band = { art: "dokument" | "stammdaten"; text: string };

type AboArtig = {
  typ?: string | null;
  person?: { person_id: string } | null;
  aktiv?: boolean;
  beispiel?: boolean;
};

/**
 * Das laufende Personen-Abo GENAU dieser Person, sonst null.
 *
 * Dieselbe Regel wie `beobachtetePersonIds` (abbestellt und Beispiel zählen
 * nicht), nur als Einzelabfrage für den Knopf im Dossier. Vorher suchte der
 * Knopf selbst in der Liste und ließ das Beispiel-Abo aus der Bedingung — zwei
 * Orte, zwei Wahrheiten für dieselbe Frage.
 *
 * `null` als Liste ist ausdrücklich erlaubt: ohne `BeobachtetProvider`
 * (Direktaufruf von `/person/<id>`) gibt es gar keine Abos, und das ist kein
 * Fehler.
 */
export function aboFuerPerson<T extends AboArtig>(
  abos: T[] | null | undefined,
  personId: string,
): T | null {
  if (!abos || !personId) return null;
  return (
    abos.find(
      (a) =>
        istPersonAbo(a) &&
        a.person?.person_id === personId &&
        a.aktiv !== false &&
        !a.beispiel,
    ) ?? null
  );
}

/**
 * Die Personen, die diese Adresse beobachtet.
 *
 * Ein Set, weil die Liste damit je Zeile in konstanter Zeit fragen kann —
 * bei 1.703 gerenderten Namen ist ein `find` über die Abos spürbar.
 */
export function beobachtetePersonIds(abos: AboArtig[]): Set<string> {
  const ids = new Set<string>();
  for (const abo of abos) {
    if (!istPersonAbo(abo) || !abo.person) continue;
    // Ein abbestelltes Abo liegt weiter im Speicher, meldet aber nichts mehr.
    if (abo.aktiv === false || abo.beispiel) continue;
    ids.add(abo.person.person_id);
  }
  return ids;
}

/** „04.08." — Tag und Monat reichen, das Jahr steht im Fenster ohnehin fest. */
function tagUndMonat(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? "");
  return m ? `${m[3]}.${m[2]}.` : "";
}

function alterInTagen(iso: string, jetzt: Date): number {
  const zeit = Date.parse(iso ?? "");
  if (Number.isNaN(zeit)) return Number.POSITIVE_INFINITY;
  return (jetzt.getTime() - zeit) / 86_400_000;
}

/**
 * Die Bänder einer Personen-Karte: was seit Kurzem zu dieser Person kam.
 *
 * Ohne sie ist die Karte eine Adressbuchzeile — sie sagt, dass beobachtet
 * wird, aber nicht, ob es sich lohnt. Zwei Anlässe, deshalb höchstens zwei
 * Bänder; die Stammdaten-Änderung steht oben, weil ein Fraktionswechsel die
 * größere Nachricht ist als eine weitere Nennung im Protokoll.
 */
export function baender(
  abo: { meldungen?: Meldung[] },
  jetzt: Date
): Band[] {
  const frisch = (abo.meldungen ?? []).filter(
    (m) => alterInTagen(m.gemeldet_am, jetzt) <= NEU_FENSTER_TAGE
  );
  if (frisch.length === 0) return [];

  const baender: Band[] = [];
  const stammdaten = juengste(frisch.filter((m) => m.art === "stammdaten"));
  if (stammdaten) {
    const satz = stammdaten.text || "Die Stammdaten haben sich geändert";
    baender.push({
      art: "stammdaten",
      text: `${satz} (gemeldet am ${tagUndMonat(stammdaten.gemeldet_am)})`,
    });
  }

  const dokumente = frisch.filter((m) => m.art === "dokument");
  const letztes = juengste(dokumente);
  if (letztes) {
    const wann = tagUndMonat(letztes.gemeldet_am);
    baender.push({
      art: "dokument",
      text:
        dokumente.length === 1
          // Dasselbe Muster wie beim Stammdaten-Band. „Neue Nennung am 09.08.:
          // Beschlussvorlage: Ganztagsbetreuung" hätte zwei Doppelpunkte in
          // einem Satz — die Titel der Pipeline tragen selbst schon einen.
          ? `${letztes.titel} (gemeldet am ${wann})`
          : `${dokumente.length} neue Nennungen, zuletzt am ${wann}`,
    });
  }
  return baender;
}

function juengste(meldungen: Meldung[]): Meldung | null {
  let treffer: Meldung | null = null;
  for (const m of meldungen) {
    if (!treffer || m.gemeldet_am > treffer.gemeldet_am) treffer = m;
  }
  return treffer;
}

/**
 * Die eigenen Personen-Abos in der Reihenfolge der Übersicht.
 *
 * Oben stehen die Personen, zu denen es kürzlich etwas gab — sie sind der
 * Grund, warum jemand die Seite öffnet. Danach die übrigen nach Anlagedatum,
 * die zuletzt hinzugefügte zuerst.
 */
export function sortiereBeobachtete<
  T extends { typ?: string | null; person?: unknown; aktiv?: boolean;
              beispiel?: boolean; erstellt?: string; meldungen?: Meldung[] },
>(abos: T[], jetzt: Date): T[] {
  return eigenePersonenAbos(abos).sort((a, b) => {
    const fa = juengsteFrische(a, jetzt);
    const fb = juengsteFrische(b, jetzt);
    if (fa !== fb) return fa > fb ? -1 : 1;
    return (b.erstellt ?? "").localeCompare(a.erstellt ?? "");
  });
}

/**
 * Die Abos, die die Übersicht zeigt: laufende Personen-Abos ohne Beispiele.
 * Eine Stelle, damit Übersicht und Rückweg-Zahl nicht auseinanderlaufen.
 */
function eigenePersonenAbos<
  T extends { typ?: string | null; person?: unknown; aktiv?: boolean; beispiel?: boolean },
>(abos: readonly T[]): T[] {
  return abos.filter((a) => istPersonAbo(a) && a.aktiv !== false && !a.beispiel);
}

/** Eine beobachtete Person, wie die Kachel „Beobachtet" auf /personen sie zeigt. */
export type BeobachtetePersonKurz = {
  id: string;
  name: string;
  /**
   * Kommunen aus dem Abo. Die Kachel braucht sie für Personen außerhalb des
   * eigenen Gebiets: deren Zeile fehlt in den Mandatsträger-Daten, und ohne
   * Rückfall stünde dort nur der Name.
   */
  ort: string;
  /** Meldungen der letzten `NEU_FENSTER_TAGE` Tage. */
  meldungen: number;
};

/**
 * Die Personen der Kachel „Beobachtet". Dieselbe Auswahl wie Übersicht und
 * Rückweg: abbestellte und Beispiel-Abos zählen nicht.
 */
export function beobachtetePersonen(
  abos: readonly {
    typ?: string | null;
    person?: { person_id: string; name: string; kommunen: string[] } | null;
    aktiv?: boolean;
    beispiel?: boolean;
    meldungen?: Meldung[];
  }[],
  jetzt: Date,
): BeobachtetePersonKurz[] {
  return eigenePersonenAbos(abos).map((a) => ({
    id: a.person!.person_id,
    name: a.person!.name,
    ort: a.person!.kommunen.join(", "),
    meldungen: (a.meldungen ?? []).filter((m) => alterInTagen(m.gemeldet_am, jetzt) <= NEU_FENSTER_TAGE)
      .length,
  }));
}

/** Zeitpunkt der jüngsten frischen Meldung, sonst "" (sortiert nach hinten). */
function juengsteFrische(
  abo: { meldungen?: Meldung[] },
  jetzt: Date
): string {
  const frisch = (abo.meldungen ?? []).filter(
    (m) => alterInTagen(m.gemeldet_am, jetzt) <= NEU_FENSTER_TAGE
  );
  return juengste(frisch)?.gemeldet_am ?? "";
}

/** Eine beobachtete Person samt der Zahl ihrer frischen Meldungen. */
export type BeobachtetePerson<T> = { abo: T; frisch: number };

/**
 * Die beobachteten Personen in zwei Gruppen: mit ungelesenen Meldungen und ohne.
 *
 * Die Seitenspalte zeigt beide unter eigenen Überschriften („Neu seit deinem
 * letzten Besuch" / „Ruhig"). Maßstab ist DERSELBE wie im Feed
 * (`lib/meldungen.istMeldungUngelesen`, `lib/besuch.istUngelesen`): der letzte
 * Besuch plus die ausdrücklich als gelesen gemerkten Meldungen. Zwei Begriffe
 * von „neu" in einer Ansicht wären ein Widerspruch, den niemand auflösen
 * könnte — und die Zahl soll sinken, wenn man hingesehen hat.
 *
 * Gezählt werden alle ungelesenen Meldungen, auch Stammdaten-Ereignisse: die
 * Zahl am rechten Rand beantwortet „wie oft gab es hier etwas", nicht „wie
 * viele Dokumente".
 */
export function teileNachUngelesen<
  T extends { id: string; typ?: string | null; person?: unknown; aktiv?: boolean;
              beispiel?: boolean; erstellt?: string; meldungen?: Meldung[] },
>(
  abos: T[],
  letzterBesuchIso: string | null,
  gelesen: ReadonlySet<string>,
): { neu: BeobachtetePerson<T>[]; ruhig: BeobachtetePerson<T>[] } {
  const neu: BeobachtetePerson<T>[] = [];
  const ruhig: BeobachtetePerson<T>[] = [];
  // Die Reihenfolge kommt weiter aus `sortiereBeobachtete`; die Trennung
  // ändert nur, unter welcher Überschrift ein Eintrag landet.
  const jetzt = letzterBesuchIso ? new Date(letzterBesuchIso) : new Date(0);
  for (const abo of sortiereBeobachtete(abos, jetzt)) {
    const frisch = zaehleUngelesen(abo, letzterBesuchIso, gelesen);
    (frisch > 0 ? neu : ruhig).push({ abo, frisch });
  }
  return { neu, ruhig };
}

/** Zahl der ungelesenen Meldungen eines Abos. */
export function zaehleUngelesen(
  abo: { id: string; meldungen?: Meldung[] },
  letzterBesuchIso: string | null,
  gelesen: ReadonlySet<string>,
): number {
  return (abo.meldungen ?? []).filter((m) =>
    istMeldungUngelesen(abo.id, m, letzterBesuchIso, gelesen)
  ).length;
}

/**
 * Die Überschrift der Ruhig-Gruppe, wenn es NICHTS Frisches gibt.
 *
 * Dann fehlt die Gruppe „Neu", und ein blankes „Ruhig" beschriebe plötzlich die
 * ganze Karte statt einer Gruppe darin. Das Datum der jüngsten Meldung macht
 * daraus wieder eine Aussage: „Ruhig seit dem 03.08."
 *
 * Ohne jede Meldung bleibt es bei „Ruhig" — ein erfundenes Datum („seit deinem
 * Abo") wäre eine Behauptung über einen Zeitraum, in dem nie jemand hingesehen
 * hat.
 */
export function ruhigSeitSatz(
  ruhige: readonly { abo: { meldungen?: Meldung[] } }[],
): string {
  let juengste = "";
  for (const e of ruhige) {
    for (const m of e.abo.meldungen ?? []) {
      if (m.gemeldet_am > juengste) juengste = m.gemeldet_am;
    }
  }
  return juengste ? `Ruhig seit dem ${tagUndMonat(juengste)}` : "Ruhig";
}

/**
 * Der Text des Rückwegs aus einem Dossier zur Übersicht der Beobachteten.
 *
 * Die Übersicht steht nur auf der Startfläche von /personen; mit offenem
 * Dossier gab es keinen sichtbaren Weg dorthin (die Pille „Beobachtet" filtert
 * nur die Liste). Wer niemanden beobachtet, bekommt keinen Rückweg: er führte
 * zu einer leeren Übersicht.
 */
export function rueckwegText(
  abos: readonly { typ?: string | null; person?: unknown; aktiv?: boolean; beispiel?: boolean }[],
): string | null {
  // Dieselbe Auswahl wie die Übersicht: Themen-Abos, abbestellte und
  // Beispiel-Abos liegen mit in der Liste, zählen dort aber nicht.
  const anzahl = eigenePersonenAbos(abos).length;
  if (anzahl === 0) return null;
  return anzahl === 1
    ? "Deine beobachtete Person (1)"
    : `Deine beobachteten Personen (${anzahl})`;
}
