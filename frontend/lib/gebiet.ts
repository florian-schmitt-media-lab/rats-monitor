// Das persönliche Gebiet als AUSWAHL-Liste — reine, testbare Logik.
//
// Warum ein zweites Modul neben `preferences.ts`: Bis 2026-08 war das Gebiet eine
// AUSBLEND-Liste (`hiddenStaedte`). Die kann zwei Zustände nicht unterscheiden, die
// fachlich weit auseinanderliegen: „hat noch nie etwas gewählt" und „hat bewusst
// alles abgewählt". Beide sind dort die leere Menge. Genau daran hängen zwei
// Funktionen der neuen Gebiets-Seite: der Hinweis „du siehst gerade alle 18" und der
// Nachrück-Hinweis bei neu erfassten Kommunen. Deshalb der Wechsel auf eine
// Auswahl-Liste mit drei Zuständen:
//
//   gebiet === null  → nie gewählt  = alle Kommunen sichtbar
//   gebiet === []    → alles abgewählt (leerer Einstieg, KEIN Rückfall auf „alle")
//   gebiet === [...] → genau diese Kommunen
//
// Die Einträge sind dieselben zwei Sorten wie bisher: blanke Top-Facetten
// ("Melle", "Samtgemeinde Lindental") meinen die ganze Kommune, `gemeinde:`-präfixierte
// nur eine Mitgliedsgemeinde. Präfix und Begründung stehen in `preferences.ts` und
// werden von hier aus mitbenutzt, nicht kopiert.

import {
  GEMEINDE_PRAEFIX,
  gemeindeSchluessel,
  type KommuneZustand,
} from "./preferences";

/** Eine Kommune samt ihrer Mitgliedsgemeinden (Quelle: `filter-sort.membersOf`). */
export type KommuneMitMitgliedern = {
  top: string;
  mitglieder: readonly string[];
};

/** Die gespeicherte Auswahl. `null` = nie gewählt = alles. */
export type Gebiet = ReadonlySet<string> | null;

/**
 * Übersetzt eine alte Ausblend-Liste in die neue Auswahl-Liste.
 *
 * Aufgerufen wird das nur, wenn im Profil noch KEIN `gebiet` steht. Ist dann auch
 * nichts ausgeblendet, war der Nutzer nie in der Auswahl — das Ergebnis muss `null`
 * sein und nicht die volle Liste. Sonst bekäme jedes Bestandsprofil am
 * Umstellungstag den Zustand „bewusst alle 18 gewählt", und der Nachrück-Hinweis
 * könnte eine neu erfasste Kommune nie von einer bewusst abgewählten unterscheiden.
 */
export function migriereHiddenZuGebiet(
  hidden: readonly string[],
  kommunen: readonly KommuneMitMitgliedern[]
): string[] | null {
  if (hidden.length === 0) return null;
  const versteckt = new Set(hidden);
  const gebiet: string[] = [];

  for (const { top, mitglieder } of kommunen) {
    // Ganze Kommune ausgeblendet: fällt raus, auch wenn zusätzlich einzelne
    // Gemeinde-Ausnahmen gespeichert waren (die waren ohnehin wirkungslos).
    if (versteckt.has(top)) continue;

    const sichtbare = mitglieder.filter((m) => !versteckt.has(gemeindeSchluessel(m)));
    if (mitglieder.length === 0) {
      gebiet.push(top);
    } else if (sichtbare.length === mitglieder.length) {
      gebiet.push(top);
    } else if (sichtbare.length > 0) {
      for (const m of sichtbare) gebiet.push(gemeindeSchluessel(m));
    }
    // sichtbare.length === 0: alle Mitglieder einzeln ausgeblendet = Kommune ist aus.
  }

  return gebiet;
}

/**
 * Liegt ein einzelner Eintrag im Gebiet? Gegenstück zu `preferences.istImGebiet`,
 * nur mit Auswahl- statt Ausblend-Semantik.
 */
export function istImGebietAuswahl(
  topFacet: string,
  gemeindeFacet: string | null,
  gebiet: Gebiet
): boolean {
  if (gebiet === null) return true;
  if (gebiet.has(topFacet)) return true;
  return Boolean(gemeindeFacet && gebiet.has(gemeindeSchluessel(gemeindeFacet)));
}

/**
 * Filtert eine Liste auf das Gebiet. Bei `null` kommt die identische
 * Array-Referenz zurück (stabile useMemo-Deps, kein unnötiges Kopieren) — genau
 * wie `applyHiddenStaedte` es bei leerer Ausblend-Menge tat.
 */
export function applyGebiet<T>(
  data: T[],
  gebiet: Gebiet,
  facetOf: (d: T) => string,
  gemeindeOf?: (d: T) => string | null
): T[] {
  if (gebiet === null) return data;
  return data.filter((d) =>
    istImGebietAuswahl(facetOf(d), gemeindeOf ? gemeindeOf(d) : null, gebiet)
  );
}

/**
 * Wie steht diese Kommune in der Auswahl?
 *
 * Sind ALLE Mitglieder einzeln gewählt, gilt die Kommune als „an" — „teilweise"
 * wäre gelogen, es fehlt ja nichts.
 */
export function kommuneZustandAuswahl(
  top: string,
  mitglieder: readonly string[],
  gebiet: Gebiet
): KommuneZustand {
  if (gebiet === null) return "an";
  if (gebiet.has(top)) return "an";
  const gewaehlte = mitglieder.filter((m) => gebiet.has(gemeindeSchluessel(m)));
  if (gewaehlte.length === 0) return "aus";
  return gewaehlte.length === mitglieder.length ? "an" : "teilweise";
}

/**
 * Eine ganze Kommune an-/abwählen.
 *
 * Aus einem teilweisen Zustand heraus wählt ein Klick die Kommune GANZ (die
 * vergebende Richtung, gespiegelt aus `preferences.toggleKommune`). Käme sie
 * heimlich ohne die früher abgewählten Gemeinden zurück, sähe niemand, warum dort
 * Dokumente fehlen.
 */
export function toggleKommuneAuswahl(
  gebiet: ReadonlySet<string>,
  top: string,
  mitglieder: readonly string[]
): Set<string> {
  const next = new Set(gebiet);
  const warAn = kommuneZustandAuswahl(top, mitglieder, gebiet) === "an";
  next.delete(top);
  for (const m of mitglieder) next.delete(gemeindeSchluessel(m));
  if (!warAn) next.add(top);
  return next;
}

/**
 * „Nur diese": das Gebiet auf genau eine Kommune setzen.
 *
 * Der häufigste Wunsch in der Gebiets-Wahl (PostHog, 2026-09-29) war „nur
 * Kommune X", und der Weg dorthin hieß: in jeder Gruppe „alle abwählen", dann
 * anhaken. Semantik wie `toggleKommuneAuswahl` beim Anschalten: die GANZE
 * Kommune samt Mitgliedern, keine Einzel-Schlüssel. Die übrige Auswahl fällt
 * bewusst weg, auch Einträge außerhalb des aktiven Gebiets: das Gebiet ist
 * exklusiv (s. `AppChrome.setzeRegion`), und die Schnellauswahl ersetzt die
 * Menge genauso vollständig.
 */
export function nurKommuneAuswahl(top: string): Set<string> {
  return new Set([top]);
}

/**
 * Eine einzelne Mitgliedsgemeinde an-/abwählen.
 *
 * `kontext` wird gebraucht, wenn die übergeordnete Samtgemeinde gerade als Ganzes
 * gewählt ist: Ohne ihn klickte man das Häkchen ab und es passierte sichtbar
 * nichts, weil die Auswahl der Samtgemeinde weiterhin alles einschließt. Also:
 * Samtgemeinde auflösen und stattdessen alle ANDEREN Gemeinden einzeln wählen.
 */
export function toggleGemeindeAuswahl(
  gebiet: ReadonlySet<string>,
  gemeinde: string,
  kontext?: { samtgemeinde: string; mitglieder: readonly string[] }
): Set<string> {
  const schluessel = gemeindeSchluessel(gemeinde);
  const next = new Set(gebiet);

  if (kontext && next.has(kontext.samtgemeinde)) {
    next.delete(kontext.samtgemeinde);
    for (const m of kontext.mitglieder) {
      if (m !== gemeinde) next.add(gemeindeSchluessel(m));
    }
    next.delete(schluessel);
    return next;
  }

  if (next.has(schluessel)) next.delete(schluessel);
  else next.add(schluessel);
  return next;
}

/**
 * Macht aus „nie gewählt" eine echte Menge, damit die Toggle-Funktionen eine Basis
 * haben. Die Oberfläche ruft das genau einmal, bevor sie das erste Häkchen setzt.
 */
export function materialisiereGebiet(
  gebiet: Gebiet,
  alleTopFacetten: readonly string[]
): Set<string> {
  return gebiet === null ? new Set(alleTopFacetten) : new Set(gebiet);
}

/** Die Top-Facetten, von denen im Gebiet mindestens etwas übrig ist. */
export function gebietsKommunen(
  gebiet: Gebiet,
  alleKommunen: readonly string[],
  mitgliederVon: (top: string) => readonly string[]
): string[] {
  if (gebiet === null) return [...alleKommunen];
  return alleKommunen.filter(
    (top) => kommuneZustandAuswahl(top, mitgliederVon(top), gebiet) !== "aus"
  );
}

/**
 * In welchem der drei Zustände steht die Auswahl, gemessen am AKTIVEN Gebiet?
 *
 * „leer" heißt: keine einzige Kommune des Gebiets ist (auch nur teilweise)
 * gewählt. Das schließt Reste ein, die hier nichts treffen (ein Eintrag einer
 * anderen Landkarte), denn für die Ansichten dahinter ist das Ergebnis
 * dasselbe: Einstieg, Explorer und Mandatsträgerliste stehen leer da. Die
 * Gebiets-Wahl muss das aussprechen, statt „0 ausgewählt, gespeichert" zu
 * melden; einen Rückfall auf „alle" gibt es bewusst nicht (s. Kopf).
 */
export function auswahlStand(
  gebiet: Gebiet,
  alleKommunen: readonly string[],
  mitgliederVon: (top: string) => readonly string[]
): "nie-gewaehlt" | "leer" | "gewaehlt" {
  if (gebiet === null) return "nie-gewaehlt";
  return gebietsKommunen(gebiet, alleKommunen, mitgliederVon).length === 0
    ? "leer"
    : "gewaehlt";
}

/** Zeigt der geteilte Link Kommunen, die nicht im eigenen Gebiet liegen? */
export function linkAusserhalbGebiet(
  gebiet: Gebiet,
  urlStadt: readonly string[],
  mitgliederVon: (top: string) => readonly string[]
): boolean {
  if (gebiet === null || urlStadt.length === 0) return false;
  const drin = new Set(gebietsKommunen(gebiet, urlStadt, mitgliederVon));
  return urlStadt.some((s) => !drin.has(s));
}

/**
 * Kommunen, die es beim letzten Speichern des Gebiets noch nicht gab.
 *
 * Leerer Stand = Bestandsprofil ohne das Feld → bewusst KEINE Nachrücker melden,
 * sonst stünden am ersten Tag alle 18 Kommunen als „neu erfasst" im Band.
 */
export function nachrueckerKommunen(
  aktuelleKommunen: readonly string[],
  gebietKommunenStand: readonly string[]
): string[] {
  if (gebietKommunenStand.length === 0) return [];
  const bekannt = new Set(gebietKommunenStand);
  return aktuelleKommunen.filter((k) => !bekannt.has(k));
}

/** Ist der Eintrag ein `gemeinde:`-Schlüssel (statt einer blanken Top-Facette)? */
export function istGemeindeSchluessel(eintrag: string): boolean {
  return eintrag.startsWith(GEMEINDE_PRAEFIX);
}

/**
 * Wie die Ebene heißt, auf der das Gebiet gewählt wird.
 *
 * Das Gebiet wird über **Städte und Samtgemeinden** ausgewählt (14), nicht über
 * Kommunen (20): Die Samtgemeinde Bersenbrück ist EIN Eintrag der Auswahl, aber
 * sechs Kommunen. Solange beide Ebenen „Kommunen" hießen, standen im Explorer
 * „20 Kommunen" im Kopf und 14 Chips darunter — das las sich wie ein Fehler,
 * obwohl beide Zahlen stimmten. Also bekommt die Auswahl-Ebene ihren eigenen
 * Namen, statt eine der beiden Zahlen zu verstecken.
 *
 * `kasus`, weil derselbe Text einmal als Aufzählung („14 Städte und
 * Samtgemeinden") und einmal nach „von" steht („3 von 14 Städten und
 * Samtgemeinden").
 */
export function staedteWort(
  anzahl: number,
  kasus: "nominativ" | "dativ" = "nominativ"
): string {
  if (anzahl === 1) return "Stadt oder Samtgemeinde";
  return kasus === "dativ"
    ? "Städten und Samtgemeinden"
    : "Städte und Samtgemeinden";
}
