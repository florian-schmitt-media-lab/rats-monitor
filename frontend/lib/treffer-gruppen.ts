// Die EINE Regel, nach der eine Trefferliste in Gruppen zerfällt.
//
// Zwei Ansichten speisen sich daraus: die Trefferliste des Explorers
// (app/explorer/explorer-client.tsx) und „Wo der Name im Volltext auftaucht"
// im Personen-Dossier (app/components/PersonFundstellen.tsx). Die beiden
// rendern UNTERSCHIEDLICHE Karten — der Explorer eine Vorlagen-Karte mit
// Zusammenfassung, Themen-Chips und Beratungsfolge, das Dossier eine schlanke
// Fundstellen-Karte. Damit die Regel trotzdem nur einmal existiert, trägt
// `TrefferEintrag<T>` ausschließlich die Merkmale, über die gruppiert und
// sortiert wird, und reicht die Nutzlast unangetastet durch. Diese Datei kennt
// deshalb keine React-Komponente und keinen Kartentyp.
//
// Wer eine dritte Ansicht dazubaut, schreibt einen Adapter (ausVorlage /
// ausSitzungsDok / ausHit) und eine Render-Funktion — nicht eine zweite Regel.
//
// Schwester-Modul: sortierung.ts (der Vergleicher, den `gruppiere` anwendet).

import { DOKTYP_BUCKETS, DOKTYP_LABEL, doktypBucket, type SitzungsDokFlat } from "./sitzungen";
import { hatSchluessel, vergleicher, type Sortierbar, type SortValue } from "./sortierung";
import { isSitzungHit, type Hit } from "./fulltext-search";
import { anzeigeArt, MITTEILUNG } from "./vorlagenart";

// Woher die Art eines Treffers kommt, hängt an seiner Familie:
//   vorlage  — `vorlagenart` aus explorer.json. WICHTIG: `null`/`""` heisst
//              „der Index führt keine Art", `undefined` heisst „nicht
//              nachgesehen bzw. Nachsehen gescheitert". Zwei Wahrheiten, zwei
//              Gruppen (im Dossier kommt die Art über eine Route dazu, die auch
//              ausfallen kann). `slug` nennt die Kommune: unter welcher Art
//              die Vorlage erscheint, hängt an ihr (lib/vorlagenart.ts).
//   sitzung  — der Doktyp, wie ihn die Pipeline klassifiziert hat.
export type ArtAngabe =
  | {
      familie: "vorlage";
      vorlagenart: string | null | undefined;
      rolle?: string | null;
      slug?: string | null;
    }
  | { familie: "sitzung"; doktyp: string | null; label: string | null };

export type Familie = ArtAngabe["familie"];

// Sentinel-Zeichen, das in keinem RIS-Wert vorkommt — damit eine Kommune, die
// eine Vorlagenart „ohne" einführte, nicht in der Sonderfall-Gruppe landet.
const S = "\u0000";
const KEY_OHNE_ART = `vorlage:${S}ohne`;
const KEY_ART_UNBEKANNT = `vorlage:${S}unbekannt`;

/**
 * Der Gruppenschlüssel eines Treffers.
 *
 * Die Familie steht im Präfix, damit eine Vorlagenart „Protokoll" nie mit dem
 * Doktyp-Bucket „protokoll" zusammenfällt.
 *
 * Gruppiert wird nach der ANZEIGE-Art (`anzeigeArt`), genau wie die
 * Vorlagenart-Pille in der Seitenspalte schneidet. Eine Gruppe, die anders
 * schnitte als die Pille daneben, wäre eine zweite Regel. Einen Sammeltopf für
 * seltene Arten gibt es nicht: eine neue Kommune mit eigenem RIS-Namen bringt
 * ihre eigene Gruppe mit, bis sie in lib/vorlagenart.ts zugeordnet ist.
 */
export function gruppeFuer(art: ArtAngabe): string {
  if (art.familie === "sitzung") return `sitzung:${doktypBucket(art.doktyp)}`;
  if (art.vorlagenart === undefined) return KEY_ART_UNBEKANNT;
  const wert = (anzeigeArt(art.slug, art.vorlagenart) ?? "").trim();
  return wert ? `vorlage:${wert}` : KEY_OHNE_ART;
}

/** Die Überschrift des Klappmenüs. */
export function gruppenLabel(key: string): string {
  if (key === KEY_OHNE_ART) return "Vorlagen ohne Angabe der Art";
  if (key === KEY_ART_UNBEKANNT) return "Vorlagen, Art nicht ermittelt";
  if (key.startsWith("sitzung:")) {
    const bucket = key.slice("sitzung:".length);
    // „Sonstige" allein sagt in einer gemischten Liste nicht, wovon.
    if (bucket === "sonstige") return "Sonstige Sitzungsunterlagen";
    return DOKTYP_LABEL[bucket] ?? bucket;
  }
  return key.slice("vorlage:".length);
}

/**
 * Das Etikett AM EINZELNEN DOKUMENT (der Chip auf der Karte).
 *
 * Löst drei Fassungen derselben Regel ab, die bereits auseinandergelaufen
 * waren: `doktypLabel` in PersonFundstellen, der Badge-Block in SitzungCard und
 * eine dritte in heute.ts, die bei „sonstige" das generische „Sonstige" zeigte,
 * wo die Karten das aussagekräftigere RIS-Label nennen.
 */
export function dokumentLabel(art: ArtAngabe): string {
  if (art.familie === "sitzung") {
    const bucket = doktypBucket(art.doktyp);
    return bucket === "sonstige"
      ? art.label || "Sitzungsdokument"
      : DOKTYP_LABEL[bucket];
  }
  // Ein Fund in einer Anlage bleibt als solcher erkennbar — für die Einordnung
  // der Fundstelle wichtiger als die Art, die schon in der Überschrift steht.
  if (art.rolle === "anlage") return "Anlage";
  return (art.vorlagenart ?? "").trim() || "Vorlage";
}

// Die fünf Arten mit eigener Farbklasse stehen vorn und in fester Reihe
// (deckungsgleich mit farbKlasse in lib/vorlagenart.ts). Alles
// Weitere sortiert sich alphabetisch dahinter. Es sind Anzeige-Arten.
export const VORLAGENART_REIHENFOLGE: readonly string[] = [
  "Beschlussvorlage",
  MITTEILUNG,
  "Antrag",
  "Anfrage",
  "Änderungsantrag",
];

// ---------------------------------------------------------------------------
// Einträge, Gruppen, Adapter.

/**
 * Ein Treffer, reduziert auf die Merkmale, über die gruppiert und sortiert
 * wird — plus die Nutzlast, die die Ansicht später rendert. Die Regel fasst
 * `nutzlast` nie an; damit kann der Explorer eine Union aus Vorlage und Hit
 * durchreichen, während das Dossier nur Hits schickt.
 */
export type TrefferEintrag<T> = Sortierbar & { art: ArtAngabe; nutzlast: T };

export type Gruppe<T> = {
  key: string;
  label: string;
  familie: Familie;
  /** Fertig sortiert. */
  eintraege: TrefferEintrag<T>[];
  /**
   * Wonach hier WIRKLICH sortiert wurde. Weicht von der Auswahl ab, wenn kein
   * einziger Eintrag der Gruppe den Schlüssel trägt (Sitzungsunterlagen unter
   * „Vorlagennummer") — die Ansicht sagt das in der Kopfzeile.
   */
  sortiertNach: SortValue;
  /**
   * `sortiertNach` weicht von der Auswahl ab. Ein EIGENES Feld, weil sich das
   * nicht aus `ohneSchluessel` ableiten lässt: nach dem Rückfall auf das Datum
   * zählt der gegen das Datum, und das haben die Einträge ja — der Zähler wäre
   * 0 und die Abweichung unsichtbar.
   */
  sortAbweichend: boolean;
  /** Wie viele Einträge den Schlüssel von `sortiertNach` nicht tragen (stehen hinten). */
  ohneSchluessel: number;
  /** Wie viele Einträge gar kein Datum tragen. */
  ohneDatum: number;
};

function familieVon(key: string): Familie {
  return key.startsWith("sitzung:") ? "sitzung" : "vorlage";
}

// Ordnungsstufe innerhalb des Vorlagen-Blocks: erst die fünf Arten mit eigener
// Farbe, dann alle übrigen alphabetisch, zuletzt die beiden Sonderfälle.
function stufe(key: string): number {
  if (key === KEY_OHNE_ART) return 2;
  if (key === KEY_ART_UNBEKANNT) return 3;
  return VORLAGENART_REIHENFOLGE.includes(gruppenLabel(key)) ? 0 : 1;
}

function vergleicheGruppen(a: string, b: string): number {
  const fa = familieVon(a);
  const fb = familieVon(b);
  // Vorlagen vor Sitzungsunterlagen: die Vorlage ist der Vorgang, das Protokoll
  // sein Ergebnis. Eine feste Reihe (statt „größte Gruppe zuerst") ist die
  // Voraussetzung dafür, dass zugeklappte Menüs schnell lesbar werden — das
  // Auge lernt die Position.
  if (fa !== fb) return fa === "vorlage" ? -1 : 1;
  if (fa === "sitzung") {
    const idx = (k: string) => {
      const i = DOKTYP_BUCKETS.indexOf(k.slice("sitzung:".length) as (typeof DOKTYP_BUCKETS)[number]);
      return i < 0 ? DOKTYP_BUCKETS.length : i;
    };
    return idx(a) - idx(b);
  }
  const sa = stufe(a);
  const sb = stufe(b);
  if (sa !== sb) return sa - sb;
  if (sa === 0) {
    return (
      VORLAGENART_REIHENFOLGE.indexOf(gruppenLabel(a)) -
      VORLAGENART_REIHENFOLGE.indexOf(gruppenLabel(b))
    );
  }
  return gruppenLabel(a).localeCompare(gruppenLabel(b), "de");
}

/**
 * Ob eine Gruppe aufgeklappt beginnt. Nur die einzige: dann gibt es nichts
 * auszuwählen, und zugeklappt kostete sie bloß einen Klick. Bei mehreren
 * bleiben alle zu, damit man sich die Art aussucht, statt durch alle zu
 * scrollen.
 */
export function startetOffen(anzahlGruppen: number): boolean {
  return anzahlGruppen === 1;
}

/**
 * Die Trefferliste in ihre Gruppen zerlegen, jede für sich sortiert.
 *
 * Leere Gruppen entstehen nicht — die Nullen stehen weiterhin an den
 * Facetten-Pillen, wo sie hingehören.
 */
export function gruppiere<T>(
  eintraege: readonly TrefferEintrag<T>[],
  sort: SortValue
): Gruppe<T>[] {
  const nach = new Map<string, TrefferEintrag<T>[]>();
  for (const e of eintraege) {
    const key = gruppeFuer(e.art);
    const liste = nach.get(key);
    if (liste) liste.push(e);
    else nach.set(key, [e]);
  }

  return [...nach.entries()]
    .sort(([a], [b]) => vergleicheGruppen(a, b))
    .map(([key, liste]) => {
      // Trägt kein einziger Eintrag den gewählten Schlüssel, greift im
      // Vergleicher ohnehin der Datums-Rückfall — hier wird das nur benannt,
      // damit die Ansicht es sagen kann, statt scheinbar sortiert dazustehen.
      const greift = liste.some((e) => hatSchluessel(e, sort));
      const sortiertNach: SortValue = greift ? sort : "date_desc";
      return {
        key,
        label: gruppenLabel(key),
        familie: familieVon(key),
        eintraege: [...liste].sort(vergleicher(sort)),
        sortiertNach,
        sortAbweichend: sortiertNach !== sort,
        ohneSchluessel: liste.filter((e) => !hatSchluessel(e, sortiertNach)).length,
        ohneDatum: liste.filter((e) => !e.datum).length,
      };
    });
}

/** Für die Kopfzahl über der Liste und den Feedback-Kontext. */
export function zaehleFamilien(
  eintraege: readonly TrefferEintrag<unknown>[]
): { vorlagen: number; sitzungen: number } {
  let vorlagen = 0;
  let sitzungen = 0;
  for (const e of eintraege) {
    if (e.art.familie === "vorlage") vorlagen++;
    else sitzungen++;
  }
  return { vorlagen, sitzungen };
}

// ---------------------------------------------------------------------------
// Adapter: Datensatz -> Eintrag. Beide Ansichten kommen hierüber, damit keine
// von ihnen ihre eigene Zuordnung baut.

/** Schmaler struktureller Typ statt einer Abhängigkeit auf explorer-data. */
export type VorlageFelder = {
  id: string;
  slug?: string | null;
  vorlagenart: string | null;
  freigabedatum: string | null;
  vorlagennummer: string | null;
  dienststelle: string | null;
};

export function ausVorlage<T>(
  v: VorlageFelder,
  nutzlast: T,
  opts: { vorrang?: number; rang?: number | null } = {}
): TrefferEintrag<T> {
  return {
    id: v.id,
    art: { familie: "vorlage", vorlagenart: v.vorlagenart, slug: v.slug },
    datum: v.freigabedatum,
    vorlagennummer: v.vorlagennummer,
    dienststelle: v.dienststelle,
    rang: opts.rang ?? null,
    vorrang: opts.vorrang ?? 0,
    nutzlast,
  };
}

/**
 * Maßgeblich ist, wann das Dokument ERSCHIENEN ist, nicht wann die Sitzung
 * war: Niederschriften kommen regelmäßig Wochen später (bei Melle gemessen 54
 * Tage). Dieselbe Regel steht im Heute-Feed; `sitzungsDokToHit` verliert das
 * Freigabedatum auf dem Weg in den Hit, deshalb der eigene Adapter.
 */
export function ausSitzungsDok<T>(d: SitzungsDokFlat, nutzlast: T): TrefferEintrag<T> {
  return {
    id: d.key,
    // `bucket` statt `doktyp`: der Bucket ist bereits klassifiziert, und
    // doktypBucket ist darauf idempotent — so kann eine Alt-Zeile mit einem
    // rohen RIS-Doktyp („niederschrift") nicht still im Sammel-Bucket landen.
    art: { familie: "sitzung", doktyp: d.bucket, label: d.label },
    datum: d.freigabedatum || d.sitzungsdatum,
    vorlagennummer: null,
    dienststelle: null,
    rang: null,
    vorrang: 0,
    nutzlast,
  };
}

/**
 * Was ein Treffer der Volltextsuche über einen Vorlagen-Hit NICHT weiss.
 *
 * Die FTS-Zeile trägt für Vorlagen weder die Art noch ein Datum (Spalten gibt
 * es nicht). Der Explorer holt beides über den Index, den er ohnehin im
 * Speicher hat; das Dossier über /api/vorlagen-meta. Fehlt der Zusatz ganz
 * (`undefined`), bleibt die Art ausdrücklich „nicht ermittelt" — geraten wird
 * nichts.
 */
export type HitZusatz = { vorlagenart: string | null; freigabedatum: string | null };

export function ausHit<T>(
  h: Hit,
  nutzlast: T,
  zusatz?: HitZusatz,
  opts: { vorrang?: number } = {}
): TrefferEintrag<T> {
  const id = h.doc_id || String(h.id);
  if (isSitzungHit(h)) {
    return {
      id,
      art: { familie: "sitzung", doktyp: h.rolle, label: h.label },
      datum: h.sitzungsdatum,
      vorlagennummer: null,
      dienststelle: null,
      rang: h.rank,
      vorrang: opts.vorrang ?? 0,
      nutzlast,
    };
  }
  return {
    id,
    art: {
      familie: "vorlage",
      vorlagenart: zusatz ? zusatz.vorlagenart : undefined,
      rolle: h.rolle,
      slug: h.slug,
    },
    datum: zusatz?.freigabedatum ?? null,
    vorlagennummer: h.vorlagennummer,
    dienststelle: null,
    rang: h.rank,
    vorrang: opts.vorrang ?? 0,
    nutzlast,
  };
}
