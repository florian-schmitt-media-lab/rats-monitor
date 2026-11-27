// Personen-Abo („Person beobachten", Paket C2): reine Logik rund um den
// zweiten Abo-Typ neben dem Themen-Abo.
//
// WICHTIG ZUR ARCHITEKTUR — wie in lib/abo.ts: Die Fachlogik liegt komplett in
// Python (`abo_service.py`, `person_changes.py`). Hier steht nur, wie die
// Antworten des Dienstes aussehen, wie die Nutzlast für `POST /abo-person`
// gebaut wird und wie beide Abo-Sorten in der Liste auseinandergehalten werden.
//
// Bewusst eine EIGENE Datei statt eines Anhangs an lib/abo.ts: das Themen-Abo
// hat dort schon reichlich Platz belegt. Dieses Modul importiert zur Laufzeit
// NICHTS aus abo.ts (die Listen-Helfer sind strukturell typisiert) — abo.ts
// darf umgekehrt `normalisierePersonDaten` benutzen, ohne dass ein Zyklus
// entsteht.

// Gremien-Abos: eigenes Modul, das wie dieses nichts aus abo.ts importiert.
import { istGremienAbo } from "./abo-gremien";

/** Die zwei Anlässe, aus denen ein Personen-Abo mailt. */
export type AboAusloeser = {
  /** Ein neu erfasstes Dokument nennt den Namen. */
  dokumente: boolean;
  /** Die Stammdaten ändern sich (Fraktion, Gremium, Vorsitz, ausgeschieden). */
  stammdaten: boolean;
};

/** Beide Auslöser an — die Voreinstellung im Formular und der Rückfall. */
export const AUSLOESER_STANDARD: AboAusloeser = { dokumente: true, stammdaten: true };

/**
 * Eine bereits verschickte Meldung, wie der Zustell-Lauf sie ans Abo hängt
 * (`abo_person.meldungen_aus_nachrichten`).
 *
 * `gemeldet_am` ist der ZUSTELL-Zeitpunkt, nicht das Datum des Dokuments: ein
 * Stammdaten-Ereignis trägt gar keins, und für den Leser zählt, wann er davon
 * erfahren hat. Nur Stammdaten-Meldungen haben einen `text` — den fertigen
 * Satz aus `person_changes.py` („Fraktionswechsel in Melle: von CDU zu SPD").
 */
export type Meldung = {
  id: string;
  art: "dokument" | "stammdaten";
  titel: string;
  text: string | null;
  /**
   * Nur Dokument-Meldungen, seit dem Wortmeldungs-Ausbau: was die Person im
   * Dokument gesagt oder beantragt hat, von einem Modell formuliert. Deshalb
   * ein eigenes Feld neben `text` — jede Ansicht zeigt es gekennzeichnet
   * (`meldungsZusammenfassung`).
   */
  zusammenfassung?: string | null;
  /**
   * Nur Dokument-Meldungen: das PDF und die Sprungstelle darin (Beleg der
   * Wortmeldung oder Suchausschnitt). Die Id ist hier die Sidecar-Kennung,
   * aus der sich keine Seite bilden lässt; `meldungsZiel` springt deshalb in
   * den PDF-Viewer.
   */
  pdf_view_url?: string | null;
  stelle?: string | null;
  stadt: string;
  gemeldet_am: string;
};

export type PersonAboDaten = {
  person_id: string;
  name: string;
  nachname: string;
  kommunen: string[];
  ausloeser: AboAusloeser;
};

// ------------------------------------------------------------ Hilfsfunktionen

function alsText(v: unknown): string {
  if (typeof v === "string") return v;
  if (typeof v === "number" && Number.isFinite(v)) return String(v);
  return "";
}

function alsTextListe(v: unknown): string[] {
  if (!Array.isArray(v)) return [];
  return v.map(alsText).filter((s) => s.length > 0);
}

/** Letzter Namensteil als Rückfall, wenn kein gepflegter Nachname vorliegt. */
function nachnameAusName(name: string): string {
  const teile = (name || "").trim().split(/\s+/).filter(Boolean);
  return teile.length > 0 ? teile[teile.length - 1] : "";
}

// ------------------------------------------------------------ Normalisierung

/**
 * Auslöser aus einer Dienst-Antwort.
 *
 * Ein FEHLENDES Feld heißt „beide an": ein Abo ohne Auslöser wäre stumm, und
 * der Dienst schreibt immer beide Werte. Nur ein ausdrückliches `false` schaltet
 * ab. Andere Werte (0, "nein") zählen NICHT als false — sonst hinge die
 * Bedeutung eines Abos an der Serialisierungslaune des Dienstes.
 */
export function normalisiereAusloeser(raw: unknown): AboAusloeser {
  if (!raw || typeof raw !== "object") return { ...AUSLOESER_STANDARD };
  const a = raw as Record<string, unknown>;
  return {
    dokumente: a.dokumente !== false,
    stammdaten: a.stammdaten !== false,
  };
}

/** True, wenn beide Häkchen aus sind — dann gäbe es nichts zu melden. */
export function keinAusloeser(ausloeser: AboAusloeser): boolean {
  return !ausloeser.dokumente && !ausloeser.stammdaten;
}

/**
 * Personen-Daten eines Abos. `null`, wenn keine `person_id` dabei ist: ohne sie
 * ließe sich der Eintrag weder einem Profil zuordnen noch sinnvoll anzeigen.
 * Der Dienst darf die Felder flach oder in einem `person`-Objekt liefern.
 */
export function normalisierePersonDaten(raw: unknown): PersonAboDaten | null {
  if (!raw || typeof raw !== "object") return null;
  const a = raw as Record<string, unknown>;
  const p = (a.person && typeof a.person === "object" ? a.person : a) as Record<string, unknown>;
  const personId = alsText(p.person_id).trim();
  if (!personId) return null;
  // Der Dienst speichert den Namen nur als `titel` (`abo_person.neues_person_abo`),
  // ein `name` steht in keinem Abo. „Person" ist dort der Platzhalter für fehlende
  // Angaben und kein Name.
  const titel = alsText(a.titel).trim();
  const name = alsText(p.name).trim() || (titel === "Person" ? "" : titel);
  return {
    person_id: personId,
    name,
    nachname: alsText(p.nachname).trim() || nachnameAusName(name),
    kommunen: alsTextListe(p.kommunen),
    ausloeser: normalisiereAusloeser(p.ausloeser),
  };
}

/**
 * Meldungen aus einer Dienst-Antwort. Einträge ohne Zeitpunkt fallen raus: sie
 * ließen sich weder einordnen noch sortieren, und ein Band ohne Datum wäre
 * eine Behauptung ohne Beleg.
 */
export function normalisiereMeldungen(raw: unknown): Meldung[] {
  if (!Array.isArray(raw)) return [];
  const meldungen: Meldung[] = [];
  for (const eintrag of raw) {
    if (!eintrag || typeof eintrag !== "object") continue;
    const m = eintrag as Record<string, unknown>;
    const gemeldetAm = alsText(m.gemeldet_am).trim();
    if (!gemeldetAm) continue;
    meldungen.push({
      id: alsText(m.id).trim(),
      art: m.art === "stammdaten" ? "stammdaten" : "dokument",
      titel: alsText(m.titel).trim(),
      text: alsText(m.text).trim() || null,
      zusammenfassung: alsText(m.zusammenfassung).trim() || null,
      pdf_view_url: alsText(m.pdf_view_url).trim() || null,
      stelle: alsText(m.stelle).trim() || null,
      stadt: alsText(m.stadt).trim(),
      gemeldet_am: gemeldetAm,
    });
  }
  return meldungen;
}

// -------------------------------------------------------------- Listen-Logik

/**
 * Ein Personen-Abo braucht BEIDES: den Typ und verwertbare Personen-Daten. Ein
 * `typ: "person"` ohne `person_id` landet damit nicht in der Personen-Sektion,
 * wo es als Eintrag ohne Namen und ohne Ziel stünde.
 */
export function istPersonAbo(abo: { typ?: string | null; person?: unknown }): boolean {
  return abo.typ === "person" && !!abo.person;
}

/**
 * Abo-Liste des Dienstes in die zwei Sektionen der Seite teilen. Beide Sorten
 * kommen aus demselben `GET /abos`; Alt-Abos ohne `typ` sind Themen-Abos
 * (so schreibt es der Dienst, und so las die Seite sie bisher auch).
 */
export function teileNachTyp<T extends { typ?: string | null; person?: unknown }>(
  abos: T[]
): { themen: T[]; personen: T[] } {
  return {
    // Gremien- und Sitzungs-Abos gehören in keine der beiden Listen: sie
    // haben weder Regel noch Person und stehen auf /abos in einer eigenen Tafel.
    // Dasselbe gilt für den Storyalarm (lib/abo-storyalarm.ts).
    themen: abos.filter((a) => !istPersonAbo(a) && !istGremienAbo(a) && a.typ !== "storyalarm"),
    personen: abos.filter(istPersonAbo),
  };
}

/** Die aktiven Auslöser in Worten, für die Zeile unter dem Namen. */
export function ausloeserText(ausloeser: AboAusloeser): string {
  if (ausloeser.dokumente && ausloeser.stammdaten) {
    return "neue Dokumente und Stammdaten-Änderungen";
  }
  if (ausloeser.dokumente) return "neue Dokumente";
  if (ausloeser.stammdaten) return "Stammdaten-Änderungen";
  return "nichts mehr";
}

// ------------------------------------------------------------------ Nutzlast

export type PersonProfilKern = {
  canonical_id: string;
  name: string;
  nachname: string | null;
  kommunen: string[];
};

export type AboPersonNutzlast = {
  person_id: string;
  name: string;
  nachname: string;
  kommunen: string[];
  ausloeser: AboAusloeser;
  email: string;
  rhythmus: string;
};

/**
 * Nutzlast für `POST /abo-person`.
 *
 * Die Kommunen kommen aus dem Profil und begrenzen später die Dokumentensuche
 * des Dienstes; sie werden KOPIERT, damit ein späteres Sortieren im Formular
 * das Profil-Array nicht anfasst. Der Nachname fällt auf den letzten Namensteil
 * zurück (dieselbe Regel wie `nachnameFuerSuche` in lib/fundstellen.ts) — ohne
 * ihn fände der Dienst nichts.
 */
export function baueAboPersonNutzlast(
  profil: PersonProfilKern,
  opts: { ausloeser: AboAusloeser; email: string; rhythmus: string }
): AboPersonNutzlast {
  const name = (profil.name || "").trim();
  return {
    person_id: profil.canonical_id,
    name,
    nachname: (profil.nachname || "").trim() || nachnameAusName(name),
    kommunen: [...profil.kommunen],
    ausloeser: { ...opts.ausloeser },
    email: (opts.email || "").trim(),
    rhythmus: opts.rhythmus,
  };
}

/** Grobe Plausibilität wie in lib/abo.ts (`emailPlausibel`), kein RFC-Parser. */
function emailBrauchbar(email: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test((email || "").trim());
}

/**
 * Darf der Bestätigen-Knopf gedrückt werden? Ohne Auslöser wäre das Abo stumm,
 * ohne Adresse ginge die Mail nirgendwohin, ohne Person fehlte das Ziel — und
 * während ein Aufruf läuft, wäre ein zweiter nur ein Doppel-Abo.
 */
export function personAboMoeglich(opts: {
  email: string;
  ausloeser: AboAusloeser;
  laeuft: boolean;
  person_id: string;
}): boolean {
  if (opts.laeuft) return false;
  if (!opts.person_id.trim()) return false;
  if (keinAusloeser(opts.ausloeser)) return false;
  return emailBrauchbar(opts.email);
}
