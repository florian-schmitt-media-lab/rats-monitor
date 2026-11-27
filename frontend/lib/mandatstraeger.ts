// Das schlanke Teil der Mandatsträger-Seite: alles, was Filterleiste,
// Ergebnisliste, Kacheln und Ratsansicht eines Gebiets brauchen, in EINER
// Antwort (`/api/mandatstraeger/[gebiet]`).
//
// Warum ein eigenes Teil statt des Personen-Index: der Index ist 3 MB groß und
// führt alle Gebiete. Bis Oktober 2026 ging er komplett als Prop an jeden
// Besucher der Seite. Das Teil trägt nur das Gebiet des Nutzers und nur die
// Felder, die eine Zeile zeigt (frontend/CLAUDE.md: die großen Indexe bleiben
// auf dem Server).
//
// Hier steht nur der Server-Join. Fachregeln (welche Fraktion zu welcher
// Partei gehört, was ein Amt ist, welche Änderung ein Ereignis ist) kommen
// fertig aus Python: `fraktionen_norm` im Index, `data/raete.json`,
// `data/personen-journal.json`. Bewusst ohne Server-Importe, damit testbar.

import type { GremiumRef } from "./abo-gremien";
import { stadtFacetForName } from "./filter-sort";
import type { GremienIndex } from "./gremien";
import {
  anzeigeName,
  fraktionsZeile,
  hoechstesAmt,
  istAmtierend,
  istGewaehlt,
  ortszeile,
  type PersonIndexEntry,
} from "./personen";
import { gebietFuerFacette, type GebietKey } from "./regionen";

export type Status = "amtierend" | "gewaehlt" | "ehemalig";

export type MandatstraegerZeile = {
  id: string;
  name: string;
  /** Name samt Titel, wie ihn das Dossier zeigt. */
  anzeige: string;
  status: Status;
  ab?: string;
  kommunen: string[];
  gemeinden?: string[];
  /** Ort der Unterzeile (lib/personen.ortszeile). */
  ort: string;
  /** Fraktion (Partei) in der Schreibweise des RIS, für die Unterzeile. */
  fraktion?: string;
  /** Filterschlüssel: normalisiert aus Python, ohne das Feld roh. */
  fraktionen: string[];
  fraktionJeKommune?: Record<string, string>;
  amt?: { amt: string; rang: number; stadt: string };
  /** Alle Amtsränge der Person (für den Amt-Filter über Kommunen hinweg). */
  raenge: number[];
  /** Laufende Gremien als Gremium-Id aus gremien.json („melle:gr_123"). */
  gremien: string[];
  anzahlGremien?: number;
  foto?: string;
  email?: string;
  telefon?: string;
};

export type GremiumEintrag = {
  key: string;
  slug: string;
  id: string;
  name: string;
  kommune: string;
  art: string | null;
  vorsitz: string | null;
  /** Person hinter `vorsitz`, nur wenn der Name genau ein Mitglied trifft. */
  vorsitz_ref: string | null;
  mitglieder: number;
};

// ---- data/raete.json (Python: raete.py) ----------------------------------------

export type RatMitglied = {
  person_ref: string | null;
  name: string;
  fraktion: string | null;
  fraktion_key: string | null;
  rollen: string[];
  amt: string | null;
  /** Partei laut RIS-Herkunft; bei `partei_erschlossen` aus der Gruppe geschlossen (raete.py). */
  partei?: string;
  partei_erschlossen?: boolean;
};

/** `parteien`: die Parteien, die der Fraktionsname nennt (`fraktion_norm.parteien_in`). */
export type RatFraktion = { key: string; label: string; sitze: number; parteien?: string[] };

export type Rat = {
  slug: string;
  /** Portal-Stadt, Namensraum wie Index-`kommunen` und Journal-`kommune`. */
  stadt: string;
  /** Mitgliedsgemeinde eines Amtsportals, sonst `null`. */
  kommune: string | null;
  gremium_id: string;
  name: string;
  sitze: number;
  vorsitz: { person_ref: string | null; name: string } | null;
  spitze: { amt: string; rang: number; person_ref: string | null; name: string; fraktion: string | null }[];
  fraktionen: RatFraktion[];
  mitglieder: RatMitglied[];
  kuenftig: { ab: string; mitglieder: RatMitglied[]; fraktionen: RatFraktion[] } | null;
};

export type RaeteDatei = { v: 1; stand: string; raete: Record<string, Rat> };

/** Die Gremium-Id eines Rats in der Form von gremien.json (mit Slug). */
export function ratGremiumId(r: Pick<Rat, "slug" | "gremium_id">): string {
  return r.gremium_id.includes(":") ? r.gremium_id : `${r.slug}:${r.gremium_id}`;
}

/**
 * Was das Gremien-Abo aus der Ratsansicht abonniert: dieselbe Id wie auf der
 * Gremiumsseite und, wo gremien.json den Rat kennt, auch derselbe Name, damit
 * ein Abo aus beiden Einstiegen gleich heißt.
 */
export function aboGremiumFuerRat(rat: Rat, gremien: GremiumEintrag[]): GremiumRef {
  const id = ratGremiumId(rat);
  const name = gremien.find((g) => g.key === id)?.name ?? rat.name;
  return { slug: rat.slug, stadt: rat.stadt, id, name, kommune: rat.kommune };
}

// ---- data/personen-journal.json (Python: person_changes.py) ---------------------

export type EreignisTyp =
  | "person_neu"
  | "ausgeschieden"
  | "fraktionswechsel"
  | "gremium_neu"
  | "gremium_beendet"
  | "vorsitz";

export type Veraenderung = {
  id: string;
  /** Zeitpunkt des Abgleichs, der die Änderung erkannt hat (ISO, UTC). */
  erkannt: string;
  typ: EreignisTyp;
  person_id: string;
  name: string;
  kommune: string | null;
  gremium: string | null;
  gremium_art: string | null;
  alt: string | null;
  neu: string | null;
  text: string;
};

export type PersonenJournal = {
  v: 1;
  laeufe: { run_ts: string; anzahl: number }[];
  ereignisse: Veraenderung[];
};

// ---- Das Teil --------------------------------------------------------------------

export type MandatstraegerTeil = {
  v: 1;
  gebiet: GebietKey;
  zeilen: MandatstraegerZeile[];
  gremien: GremiumEintrag[];
  raete: Rat[];
  veraenderungen: Veraenderung[];
  /** Letzter Abgleich des Personen-Jobs; `null`, solange es kein Journal gibt. */
  geprueft: string | null;
  /**
   * Erster Lauf im Journal: ab da reicht der Feed zurück. Fehlt bei Teilen
   * aus dem Cache vor dem 08.10.2026.
   */
  erfasstSeit?: string | null;
};

export type MandatstraegerQuellen = {
  index: PersonIndexEntry[];
  gremien: GremienIndex;
  /** Slug -> Portal-Stadt (lib/portal-namen-server). */
  portalNamen: Record<string, string>;
  raete: RaeteDatei | null;
  journal: PersonenJournal | null;
};

/**
 * Das Teil reicht 45 Tage zurück, die Seite zeigt 30: so friert das
 * Fenster auf der ISR-Antwort nicht ein, der Client schneidet mit seinem
 * eigenen „heute" (frontend/CLAUDE.md: jede „jetzt"-Angabe zieht der Client
 * nach).
 */
export const VERAENDERUNGEN_VORLAUF_TAGE = 45;

// Namensraum-Falle: der Index führt reine Kommunennamen („Stadt Eichendorf"), die
// Gebietszuordnung Top-Facetten („Samtgemeinde Lindental").
const gebietVonKommune = (k: string) => gebietFuerFacette(stadtFacetForName(k));

function statusVon(e: PersonIndexEntry): Status {
  if (istAmtierend(e)) return "amtierend";
  return istGewaehlt(e) ? "gewaehlt" : "ehemalig";
}

function zeileAus(e: PersonIndexEntry, gremien: string[]): MandatstraegerZeile {
  const amt = hoechstesAmt(e);
  const raenge = [...new Set(Object.values(e.aemter_je_kommune ?? {}).map((a) => a.rang))].sort(
    (a, b) => a - b,
  );
  const fraktion = fraktionsZeile(e.fraktionen, e.parteien);
  const z: MandatstraegerZeile = {
    id: e.canonical_id,
    name: e.name,
    anzeige: anzeigeName(e),
    status: statusVon(e),
    kommunen: e.kommunen,
    ort: ortszeile(e),
    fraktionen: e.fraktionen_norm ?? e.fraktionen,
    raenge,
    gremien,
  };
  if (e.ab) z.ab = e.ab;
  if (e.gemeinden?.length) z.gemeinden = e.gemeinden;
  if (fraktion) z.fraktion = fraktion;
  const jeKommune = e.fraktion_norm_je_kommune ?? e.fraktion_je_kommune;
  if (jeKommune && Object.keys(jeKommune).length) z.fraktionJeKommune = jeKommune;
  if (amt) z.amt = amt;
  if (typeof e.gremien === "number") z.anzahlGremien = e.gremien;
  if (e.foto) z.foto = e.foto;
  if (e.email) z.email = e.email;
  if (e.telefon) z.telefon = e.telefon;
  return z;
}

// gremien.json nennt den Vorsitz nur mit Namen (derselbe Rohname wie in den
// Mitgliedern). Tragen zwei Mitglieder den Namen, bleibt der Link weg.
function vorsitzRef(g: { vorsitz: string | null; mitglieder: { name: string; person_ref?: string | null }[] }): string | null {
  if (!g.vorsitz) return null;
  const refs = new Set(g.mitglieder.filter((m) => m.name === g.vorsitz).map((m) => m.person_ref ?? null));
  const [ref] = refs;
  return refs.size === 1 && ref ? ref : null;
}

export function teilFuerGebiet(
  q: MandatstraegerQuellen,
  gebiet: GebietKey,
  jetzt: Date,
): MandatstraegerTeil {
  const personen = q.index.filter((e) => e.kommunen.some((k) => gebietVonKommune(k) === gebiet));
  const imTeil = new Set(personen.map((e) => e.canonical_id));

  // Gremien des Gebiets mit mindestens einem Mitglied aus dem Teil. Ein
  // aufgelöstes Gremium hat keine laufenden Mitglieder mehr, auch wenn die
  // Liste noch Namen trägt.
  const gremienJePerson = new Map<string, string[]>();
  const gremien: GremiumEintrag[] = [];
  for (const [slug, liste] of Object.entries(q.gremien ?? {})) {
    const portal = q.portalNamen[slug];
    if (!portal || gebietVonKommune(portal) !== gebiet) continue;
    for (const g of liste) {
      if (g.aufgeloest) continue;
      // Die Gremium-Id trägt den Slug schon („melle:gr_123").
      const key = g.id;
      let mitglieder = 0;
      for (const m of g.mitglieder) {
        if (!m.person_ref || !imTeil.has(m.person_ref)) continue;
        mitglieder++;
        const bisher = gremienJePerson.get(m.person_ref);
        if (bisher) {
          if (!bisher.includes(key)) bisher.push(key);
        } else gremienJePerson.set(m.person_ref, [key]);
      }
      if (mitglieder === 0) continue;
      gremien.push({
        key,
        slug,
        id: g.id,
        name: g.name,
        kommune: g.kommune || portal,
        art: g.art,
        vorsitz: g.vorsitz,
        vorsitz_ref: vorsitzRef(g),
        mitglieder,
      });
    }
  }

  // Das Gebiet hängt am Portal (`stadt`, Namensraum wie Index-`kommunen`);
  // `kommune` ist die Mitgliedsgemeinde eines Amtsportals und kennt das
  // Gebiet nicht (fiele still ins Standard-Gebiet).
  const raete = Object.values(q.raete?.raete ?? {}).filter((r) => gebietVonKommune(r.stadt) === gebiet);

  const grenze = jetzt.getTime() - VERAENDERUNGEN_VORLAUF_TAGE * 86400000;
  const veraenderungen = (q.journal?.ereignisse ?? [])
    .filter((e) => e.kommune && gebietVonKommune(e.kommune) === gebiet)
    .filter((e) => Date.parse(e.erkannt) >= grenze)
    .sort((a, b) => (a.erkannt < b.erkannt ? 1 : a.erkannt > b.erkannt ? -1 : 0));
  const laeufe = q.journal?.laeufe ?? [];
  const geprueft = laeufe.length
    ? laeufe.reduce((m, l) => (l.run_ts > m ? l.run_ts : m), laeufe[0].run_ts)
    : null;
  const erfasstSeit = laeufe.length
    ? laeufe.reduce((m, l) => (l.run_ts < m ? l.run_ts : m), laeufe[0].run_ts)
    : null;

  return {
    v: 1,
    gebiet,
    zeilen: personen.map((e) => zeileAus(e, gremienJePerson.get(e.canonical_id) ?? [])),
    gremien,
    raete,
    veraenderungen,
    geprueft,
    erfasstSeit,
  };
}
