// Die EINE Registry der Listen-Sortierungen.
//
// Vorher lag derselbe Wertebereich an fünf Stellen: `SortValue` + `SORT_VALUES`
// in url-state.ts, eine handgepflegte Kopie `type Sort` im explorer-client, die
// <option>-Labels ebendort, und `SORT_LABELS` in feedback-context.ts. Die
// Fassungen waren schon auseinandergelaufen — die Mail schrieb „Datum (neueste
// zuerst)", das Dropdown „Datum (neueste)". Ein neuer Sortierwert ist jetzt ein
// Eintrag in SORT_OPTIONEN plus ein Zweig in `schluessel`.
//
// Bewusst ein eigenes Modul neben treffer-gruppen.ts: url-state.ts braucht den
// Sortier-Typ, soll aber nicht die Sitzungs-/Vorlagen-Abhängigkeiten der
// Gruppierungsregel mitziehen. Schwester-Modul zu treffer-gruppen.ts, das den
// Vergleicher von hier auf die Gruppen anwendet.

export type SortValue = "date_desc" | "date_asc" | "vnr" | "dst" | "relevanz";

export type SortOption = {
  value: SortValue;
  /** Kurzform fürs Dropdown. */
  label: string;
  /** Langform für die Feedback-Debug-Mail (Satzkontext „Sortierung: …"). */
  langform: string;
  /**
   * Der Schlüssel existiert nur an Vorlagen (Vorlagennummer, Dienststelle).
   * Eine Gruppe aus Sitzungsunterlagen fällt darunter sichtbar aufs Datum
   * zurück, statt in einer willkürlichen Reihenfolge zu stehen.
   */
  nurVorlagen: boolean;
  /**
   * Trägt nur bei aktiver Volltextsuche (der Rang kommt vom Such-Service).
   * Ohne Suche steht die Option nicht zur Wahl.
   */
  nurBeiSuche: boolean;
};

export const SORT_OPTIONEN: readonly SortOption[] = [
  { value: "date_desc", label: "Datum (neueste)", langform: "Datum (neueste zuerst)", nurVorlagen: false, nurBeiSuche: false },
  { value: "date_asc", label: "Datum (älteste)", langform: "Datum (älteste zuerst)", nurVorlagen: false, nurBeiSuche: false },
  { value: "vnr", label: "Vorlagennummer", langform: "Vorlagennummer", nurVorlagen: true, nurBeiSuche: false },
  { value: "dst", label: "Dienststelle", langform: "Dienststelle", nurVorlagen: true, nurBeiSuche: false },
  { value: "relevanz", label: "Relevanz", langform: "Relevanz", nurVorlagen: false, nurBeiSuche: true },
];

export const SORT_VALUES: readonly SortValue[] = SORT_OPTIONEN.map((o) => o.value);

export const SORT_DEFAULT: SortValue = "date_desc";

export function istSortValue(v: unknown): v is SortValue {
  return typeof v === "string" && SORT_VALUES.includes(v as SortValue);
}

export function sortLabel(sort: SortValue): string {
  return SORT_OPTIONEN.find((o) => o.value === sort)?.langform ?? sort;
}

// ---------------------------------------------------------------------------
// Der Vergleicher.
//
// Ein Eintrag der Trefferliste, reduziert auf das, was die Reihenfolge
// entscheidet. Bewusst KEIN Bezug auf `Vorlage` oder `Hit`: die Regel soll
// nicht wissen, welche Kartensorte hinten dranhängt (die Adapter dafür stehen
// in treffer-gruppen.ts).
export type Sortierbar = {
  /** Stabiler letzter Tiebreaker — macht die Ordnung deterministisch. */
  id: string;
  /** ISO-Datum. Vorlage: freigabedatum. Sitzungsdokument: freigabedatum, sonst sitzungsdatum. */
  datum: string | null;
  vorlagennummer: string | null;
  dienststelle: string | null;
  /** bm25 des Such-Service, NEGATIV und je kleiner desto relevanter. null = keine Relevanz (Browse-Modus). */
  rang: number | null;
  /** Erbe von filter-sort.searchTier: 0 = Metadaten-Treffer, 1 = nur Volltext. */
  vorrang: number;
};

/**
 * Greift die gewählte Sortierung an diesem Eintrag überhaupt?
 *
 * Gebraucht, um die Lücke AUSZUWEISEN statt sie zu verstecken: eine Gruppe aus
 * Sitzungsunterlagen hat unter „Vorlagennummer" keinen einzigen Schlüssel und
 * sagt das in ihrer Kopfzeile, statt scheinbar sortiert dazustehen.
 */
export function hatSchluessel(e: Sortierbar, sort: SortValue): boolean {
  switch (sort) {
    case "date_desc":
    case "date_asc":
      return Boolean(e.datum);
    case "vnr":
      return Boolean(e.vorlagennummer);
    case "dst":
      return Boolean(e.dienststelle);
    case "relevanz":
      return e.rang != null;
  }
}

// Texte deutsch vergleichen (ä vor b, nicht nach z).
function text(a: string, b: string): number {
  return a.localeCompare(b, "de");
}

/**
 * Die Ordnung, in dieser Reihenfolge:
 *   1. `vorrang` — ein Metadaten-Treffer steht immer vor einem reinen
 *      Volltext-Treffer, unabhängig von der gewählten Sortierung (bisheriges
 *      Verhalten des Explorers, s. filter-sort.searchTier).
 *   2. Eintrag MIT Schlüssel vor Eintrag OHNE. Deshalb landen Einträge ohne
 *      Datum in beide Richtungen hinten; vorher rutschten sie unter
 *      „älteste zuerst" still nach vorn und lasen sich wie die ältesten.
 *   3. Der Schlüssel der gewählten Sortierung.
 *   4. Rückfall Datum absteigend (ohne Datum hinten).
 *   5. Rückfall Rang aufsteigend (ohne Rang hinten).
 *   6. Id — damit dieselbe Menge immer dieselbe Reihenfolge ergibt, egal wie
 *      sie in die Sortierung hineinläuft.
 */
export function vergleicher(sort: SortValue): (a: Sortierbar, b: Sortierbar) => number {
  return (a, b) => {
    if (a.vorrang !== b.vorrang) return a.vorrang - b.vorrang;

    const aHat = hatSchluessel(a, sort);
    const bHat = hatSchluessel(b, sort);
    if (aHat !== bHat) return aHat ? -1 : 1;

    if (aHat && bHat) {
      const s = schluesselVergleich(a, b, sort);
      if (s !== 0) return s;
    }

    // Rückfall 1: Datum absteigend.
    if (a.datum !== b.datum) {
      if (!a.datum) return 1;
      if (!b.datum) return -1;
      const d = text(b.datum, a.datum);
      if (d !== 0) return d;
    }

    // Rückfall 2: Relevanz.
    if (a.rang !== b.rang) {
      if (a.rang == null) return 1;
      if (b.rang == null) return -1;
      return a.rang - b.rang;
    }

    return text(a.id, b.id);
  };
}

function schluesselVergleich(a: Sortierbar, b: Sortierbar, sort: SortValue): number {
  switch (sort) {
    case "date_desc":
      return text(b.datum as string, a.datum as string);
    case "date_asc":
      return text(a.datum as string, b.datum as string);
    case "vnr":
      return text(a.vorlagennummer as string, b.vorlagennummer as string);
    case "dst":
      return text(a.dienststelle as string, b.dienststelle as string);
    case "relevanz":
      return (a.rang as number) - (b.rang as number);
  }
}
