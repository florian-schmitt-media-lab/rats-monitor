// Reine Hilfsfunktionen für die Sortierung/Gruppierung der Filter-Dropdowns
// (Dienststelle, Gremium) im Explorer. Bewusst OHNE React/DOM-Bezug, damit sie
// isoliert mit Vitest testbar sind — die Persistenz (localStorage) und das
// Rendern liegen in app/explorer-client.tsx.

// Eine wählbare Filter-Option, angereichert um ihre Kommune (für Gruppierung
// bzw. Inline-Ortsangabe) und die Trefferzahl.
export type FilterOption = {
  value: string; // <option>-Wert (Dienststellen-Name bzw. Gremium-Id)
  name: string; // angezeigter Basis-Text (ohne Stadt/Anzahl)
  stadt: string;
  count: number;
};

// Eine Kommune-Gruppe für die <optgroup>-Darstellung im "kommune"-Modus.
export type OptionGroup = { stadt: string; options: FilterOption[] };

const byName = (a: FilterOption, b: FilterOption) =>
  a.name.localeCompare(b.name, "de") || a.stadt.localeCompare(b.stadt, "de");

// Nach Kommune gruppiert: Städte alphabetisch, Einträge je Stadt alphabetisch.
export function groupByCity(options: FilterOption[]): OptionGroup[] {
  const byCity = new Map<string, FilterOption[]>();
  for (const o of options) {
    const list = byCity.get(o.stadt);
    if (list) list.push(o);
    else byCity.set(o.stadt, [o]);
  }
  return [...byCity.keys()]
    .sort((a, b) => a.localeCompare(b, "de"))
    .map((stadt) => ({
      stadt,
      options: [...byCity.get(stadt)!].sort(byName),
    }));
}

// Die minimalen Record-Felder, aus denen sich Top-Stadt- und Member-Facette
// ableiten lassen.
export type FacetInput = {
  slug?: string | null;
  stadt?: string | null;
  kommune?: string | null;
  dienststelle?: string | null;
};

// --- Samtgemeinde-Aufschlüsselung -------------------------------------------
// Die Samtgemeinden erscheinen als je EINE Top-Stadt-Pille, lassen sich aber
// optional auf ihre Mitgliedsgemeinden herunterbrechen (eingerückte Unter-Chips,
// die nur bei aktiver Samtgemeinde-Pille erscheinen). Die Datenstruktur ist je RIS
// verschieden und wird hier vereinheitlicht:
//   - Bersenbrück ist EIN Portal-slug ("bersenbrueck"); die Mitgliedskommune steckt
//     im kommune-Feld (Fallback dienststelle, das bei Bersenbrück deckungsgleich ist,
//     solange der Index noch keine kommune trägt). Fürstenau und Neuenkirchen
//     folgen demselben Muster.
// Jede Definition liefert: die Top-Facette, die geordnete Member-Liste (SG-Ebene
// zuerst) und wie man den Member eines Records liest (null = gehört nicht dazu).
type SamtgemeindeDef = {
  top: string;
  members: string[];
  member: (v: FacetInput) => string | null;
};

const SAMTGEMEINDEN: SamtgemeindeDef[] = [
  {
    top: "Samtgemeinde Bersenbrück",
    // Alle sieben Mitgliedsgemeinden, auch die, die (noch) keine eigenen Vorlagen
    // führen: Ankum hat dort nur Sitzungen, Kettenkamp bisher gar nichts. Beide sind
    // Mandanten desselben Portals und kommen mit dem stündlichen Lauf von selbst.
    members: [
      "Samtgemeinde Bersenbrück",
      "Stadt Bersenbrück",
      "Gemeinde Alfhausen",
      "Gemeinde Ankum",
      "Gemeinde Eggermühlen",
      "Gemeinde Gehrde",
      "Gemeinde Kettenkamp",
      "Gemeinde Rieste",
    ],
    member: (v) =>
      v.slug === "bersenbrueck"
        ? v.kommune || v.dienststelle || "Samtgemeinde Bersenbrück"
        : null,
  },
  {
    top: "Samtgemeinde Fürstenau",
    members: [
      "Samtgemeinde Fürstenau",
      "Stadt Fürstenau",
      "Gemeinde Berge",
      "Gemeinde Bippen",
    ],
    member: (v) =>
      v.slug === "fuerstenau"
        ? v.kommune || v.dienststelle || "Samtgemeinde Fürstenau"
        : null,
  },
  {
    // Achtung Verwechslungsgefahr: Ein anderer slug, der nur mit "neuenkirchen"
    // beginnt, ist KEINE Samtgemeinde. Der Matcher greift deshalb nur bei exakt
    // slug === "neuenkirchen", nicht bei Präfixen.
    top: "Samtgemeinde Neuenkirchen",
    members: [
      "Samtgemeinde Neuenkirchen",
      "Gemeinde Merzen",
      "Gemeinde Neuenkirchen",
      "Gemeinde Voltlage",
    ],
    member: (v) =>
      v.slug === "neuenkirchen"
        ? v.kommune || v.dienststelle || "Samtgemeinde Neuenkirchen"
        : null,
  },
];

// --- Ämter-Aufschlüsselung (Schleswig-Holstein) ------------------------------
// Ein AMT ist in Schleswig-Holstein die Verwaltung mehrerer eigenständiger
// Gemeinden, fachlich dasselbe wie eine niedersächsische Samtgemeinde, nur
// oft deutlich breiter (Amt Itzehoe-Land: 20 Gemeinden). Ohne Aufschlüsselung
// bekäme eine Redakteurin, die für eine einzelne Gemeinde zuständig ist,
// entweder das ganze Amt oder nichts.
//
// **Warum die Mitglieder hier NICHT als Liste stehen** (anders als bei den
// Samtgemeinden): Nicht jede Amts-Registry der Pipeline führt eine
// Gemeinde-Namensliste. Bei `amtsylt` etwa leitet die Pipeline die Kommune zur
// LAUFZEIT aus Gremiumsname, Mandant oder Körperschaft ab; es gibt dort keine
// Liste zum Abschreiben, und eine erfundene wäre nach der nächsten
// Gemeindefusion falsch. Die Mitgliederliste kommt deshalb aus den Daten
// (`baueAufschluesselung`), fest verdrahtet ist allein die PORTAL-Identität
// (der slug), und die ist so stabil wie die Adresse des RIS.
const AMT_SLUGS = new Set(["amtsylt", "itzehoeland"]);

// Die Kommune EINES Amts-Records. Steht in `kommune` nichts, gehört der Record
// der Amtsebene selbst (so hält es der `member`-Rückfall bei Bersenbrück auch);
// die trägt hier denselben Namen wie die Top-Facette, also `stadt`.
// Bewusst KEIN Rückfall auf `dienststelle` wie bei Bersenbrück: dort ist sie
// deckungsgleich mit der Kommune, bei den Ämtern trägt sie das Gremium
// ("Gemeindevertretung der Gemeinde Kampen") und wäre keine Kommune.
function amtMember(v: FacetInput): string | null {
  if (!v.slug || !AMT_SLUGS.has(v.slug)) return null;
  return v.kommune || v.stadt || null;
}

// Die Top-Stadt-Facette, unter der eine Vorlage im Stadt-Filter erscheint. Für die
// meisten Kommunen ist das schlicht die Portal-Stadt. Records einer Samtgemeinde
// (Bersenbrück, Fürstenau, Neuenkirchen) kollabieren auf EINE Top-Facette ("Samtgemeinde …") — die
// Einzelgemeinde bleibt über memberFacet() als optionale Unter-Filterung erreichbar.
export function stadtFacet(v: FacetInput): string {
  for (const sg of SAMTGEMEINDEN) {
    if (sg.member(v) != null) return sg.top;
  }
  return v.stadt || "";
}

// Die Einzelgemeinde-Facette eines Records innerhalb seiner Samtgemeinde, oder null,
// wenn die Kommune gar nicht in Mitgliedsgemeinden aufgeschlüsselt wird.
export function memberFacet(v: FacetInput): string | null {
  for (const sg of SAMTGEMEINDEN) {
    const m = sg.member(v);
    if (m != null) return m;
  }
  return amtMember(v);
}

// Die geordnete Member-Liste einer Samtgemeinde-Top-Facette (SG-Ebene zuerst); für
// eine gewöhnliche Stadt eine leere Liste. Treibt Reihenfolge/Auswahl der Unter-Chips.
export function membersOf(top: string): string[] {
  return SAMTGEMEINDEN.find((sg) => sg.top === top)?.members ?? [];
}

// Ist die Top-Facette eine Samtgemeinde (hat also eine Member-Aufschlüsselung)?
export function isSamtgemeinde(top: string): boolean {
  return SAMTGEMEINDEN.some((sg) => sg.top === top);
}

// Die Samtgemeinde-Top-Facette, zu der ein Member gehört (null = kein Member).
// Wird gebraucht, um eine gewählte Gemeinde ihrer Samtgemeinde zuzuordnen.
export function samtgemeindeOf(member: string): string | null {
  return SAMTGEMEINDEN.find((sg) => sg.members.includes(member))?.top ?? null;
}

// Anzeige-Label eines Member-Chips. Die SG-Ebene selbst trägt denselben Namen wie
// die aktive Top-Pille; im Member-Kontext als "Samtgemeinde (Verwaltung)" ausweisen,
// um die verwirrende Dopplung mit der darüberliegenden Pille aufzulösen.
export function memberDisplay(member: string): string {
  return isSamtgemeinde(member) ? verwaltungsLabel(member) : member;
}

// "Samtgemeinde Bersenbrück" -> "Samtgemeinde (Verwaltung)",
// "Amt Heidekamp" -> "Amt (Verwaltung)". Das Gattungswort steht im Namen; es
// abzulesen ist ehrlicher als eine zweite Tabelle, die irgendwann uneins wäre.
// Ein Name ohne bekannte Gattung behält seinen vollen Namen und bekommt nur den
// Zusatz — geraten wird nichts.
function verwaltungsLabel(top: string): string {
  const gattung = /^(Samtgemeinde|Amt)\b/.exec(top)?.[1];
  return gattung ? `${gattung} (Verwaltung)` : `${top} (Verwaltung)`;
}

/**
 * Label eines Member-Chips, wenn die zugehörige Top-Facette bekannt ist.
 *
 * Die Verwaltungsebene trägt in den Daten IMMER denselben Namen wie ihre
 * Top-Facette ("Samtgemeinde Lindental", "Amt Probeacker") — mit dem Top zur Hand
 * genügt also ein Vergleich, und es braucht keine Registry und keine Records.
 * Deshalb ist das der Weg für die Ämter: `memberDisplay` allein kann eine
 * datengetriebene Amtsebene nicht erkennen und gäbe "Amt Probeacker" unter der
 * Pille "Amt Probeacker" aus — genau die Dopplung, die dieses Label auflöst.
 */
export function memberDisplayIn(top: string, member: string): string {
  return member === top ? verwaltungsLabel(top) : memberDisplay(member);
}

/**
 * Die Mitglieder einer Kommune als EINE Zeile ("mit Stadt Eichendorf, Probehain …").
 *
 * Die Verwaltungsebene bleibt weg: sie heißt wie die Kommune darüber und trüge
 * nichts bei. Gedeckelt wird, weil ein Amt leicht zwanzig und mehr Gemeinden
 * hat und eine halbe Bildschirmseite unter ein einzelnes Häkchen
 * schriebe. Genannt wird die Zahl der übrigen, nicht bloß ein "…": erst sie
 * sagt, wie groß das Amt ist, und genau darum geht es beim Auswählen eines
 * Gebiets. Die vollständige Liste steht eine Klappe weiter, mit Häkchen und
 * Zahlen.
 *
 * **Der Deckel steht auf 7, weil die größte Samtgemeinde sieben Mitglieder hat**
 * (Bersenbrück; Fürstenau und Neuenkirchen je 3). Darunter würde aus
 * Bersenbrücks vollständiger Aufzählung ein "und eine weitere", obwohl die
 * Samtgemeinde gar nicht groß ist.
 */
export function mitgliederSatz(
  top: string,
  mitglieder: readonly string[],
  deckel = 7
): string {
  const ohneVerwaltung = mitglieder.filter((m) => m !== top);
  if (ohneVerwaltung.length === 0) return "";
  const gezeigt = ohneVerwaltung
    .slice(0, deckel)
    .map((m) => memberDisplayIn(top, m));
  const rest = ohneVerwaltung.length - gezeigt.length;
  if (rest === 0) return gezeigt.join(", ");
  return `${gezeigt.join(", ")} und ${rest === 1 ? "eine" : rest} weitere`;
}

// Kurzname einer Samtgemeinde-Top-Facette ohne das "Samtgemeinde "-Präfix
// ("Samtgemeinde Bersenbrück" -> "Bersenbrück"). Für die Überschrift der Unter-
// Chip-Zeile ("Gemeinden in Bersenbrück:"), damit bei mehreren gleichzeitig
// geöffneten Samtgemeinden klar ist, zu welcher die darunter stehenden Gemeinden
// (inkl. der "Samtgemeinde (Verwaltung)") gehören.
export function samtgemeindeShort(top: string): string {
  return top.replace(/^Samtgemeinde\s+/, "");
}

/**
 * Die Überschrift über der Unter-Chip-Zeile ("Gemeinden in Bersenbrück").
 *
 * Warum ein AMT hier NICHT gekürzt wird, obwohl die Pille darüber schon den
 * Amtsnamen trägt: der Kurzname wäre teils falsch, teils sinnlos. Heißt ein
 * Amt wie eine seiner Mitgliedsgemeinden, behauptete der gekürzte Name diese
 * Gemeinde; ein Amt, das nach einer Landschaft heißt, ergäbe
 * gekürzt gar keinen Ortsnamen. Bei den Samtgemeinden trägt der
 * Rest dagegen immer den Ortsnamen ("Bersenbrück", "Samtgemeinde Lindental"), dort bleibt die
 * Kürzung. Der Preis ist die eine Präposition, die mitwandern muss.
 */
export function unterChipUeberschrift(top: string): string {
  if (top.startsWith("Amt ")) return `Gemeinden im ${top}`;
  // Im Verbund stehen auch Städte und ein ganzes Amt, „Gemeinden" wäre falsch.
  if (top.startsWith("Verwaltungsgemeinschaft ")) return `Kommunen der ${top}`;
  return `Gemeinden in ${samtgemeindeShort(top)}`;
}

// --- Aufschlüsselung: fest für die Samtgemeinden, datengetrieben für die Ämter -
//
// Die Samtgemeinden können ihre Mitglieder als Konstante tragen, die Ämter
// nicht (Begründung oben bei `AMT_SLUGS`). Deshalb gibt es die Aufschlüsselung
// in zwei Ausprägungen mit derselben Schnittstelle:
//
//   FESTE_AUFSCHLUESSELUNG  — kennt nur die Samtgemeinden, braucht keine Daten.
//   baueAufschluesselung(records) — dieselbe, ergänzt um die Ämter des Bestands.
//
// Wo Records vorliegen (Explorer, Heute-Server, `kommunenAus`), wird gebaut; wo
// nicht, gilt die feste. Ein Amt erscheint dort dann als gewöhnliche Stadt-Pille
// — nie als Amt mit null Gemeinden, das sich nicht auswählen lässt.
export type Aufschluesselung = {
  /** Geordnete Mitglieder einer Top-Facette; leer = keine Aufschlüsselung. */
  membersOf: (top: string) => string[];
  /** Hat diese Top-Facette Unter-Chips? */
  isSamtgemeinde: (top: string) => boolean;
  /** Zu welcher Top-Facette gehört dieser Member? (null = kein Member) */
  samtgemeindeOf: (member: string) => string | null;
};

// Ein Amt mit nur EINEM Mitglied ist keine Aufschlüsselung, sondern ein Chip, der
// nichts eingrenzt. Das ist der Normalfall am Anfang eines Backfills: die ersten
// Vorlagen eines Portals stammen oft alle aus derselben Gemeinde. Bis die zweite
// dazukommt, bleibt das Amt eine gewöhnliche Stadt-Pille.
const MIN_MITGLIEDER = 2;

/**
 * Baut die Aufschlüsselung aus dem Bestand: die festen Samtgemeinden plus
 * jedes Amt, das im Datensatz mindestens zwei verschiedene Kommunen zeigt.
 *
 * Reihenfolge der Amts-Mitglieder: die AMTSEBENE zuerst (nur wenn sie im Bestand
 * überhaupt vorkommt — das Amt Musterbeek führt keine eigene Vorlage, dort
 * wäre der Chip eine leere Behauptung), dahinter die Gemeinden alphabetisch. Die
 * Samtgemeinden halten ihre gepflegte Reihenfolge (SG, Stadt, Gemeinden);
 * datengetrieben gäbe es keine, aus der sich „Stadt vor Gemeinde" ableiten ließe.
 */
export function baueAufschluesselung(
  records: readonly FacetInput[]
): Aufschluesselung {
  const gefunden = new Map<string, Set<string>>();
  for (const r of records) {
    const m = amtMember(r);
    if (m == null) continue;
    const top = r.stadt || "";
    if (!top) continue;
    const bekannt = gefunden.get(top);
    if (bekannt) bekannt.add(m);
    else gefunden.set(top, new Set([m]));
  }

  const aemter = new Map<string, string[]>();
  for (const [top, menge] of gefunden) {
    if (menge.size < MIN_MITGLIEDER) continue;
    const gemeinden = [...menge]
      .filter((m) => m !== top)
      .sort((a, b) => a.localeCompare(b, "de"));
    aemter.set(top, menge.has(top) ? [top, ...gemeinden] : gemeinden);
  }

  // Umkehrabbildung Member -> Top. Bewusst erst NACH dem Deckel gefüllt: ein Amt,
  // das gar nicht aufgeschlüsselt wird, darf auch keine Member melden.
  const topVonMember = new Map<string, string>();
  for (const [top, mitglieder] of aemter) {
    for (const m of mitglieder) topVonMember.set(m, top);
  }

  return {
    membersOf: (top) => aemter.get(top) ?? membersOf(top),
    isSamtgemeinde: (top) => aemter.has(top) || isSamtgemeinde(top),
    samtgemeindeOf: (member) => topVonMember.get(member) ?? samtgemeindeOf(member),
  };
}

/** Die Aufschlüsselung ohne Datenkenntnis: nur die Samtgemeinden. */
export const FESTE_AUFSCHLUESSELUNG: Aufschluesselung = {
  membersOf,
  isSamtgemeinde,
  samtgemeindeOf,
};

// Anzahl distinkter Einzelkommunen im Bestand — für die "Kommunen"-Kennzahl oben.
// Samtgemeinde-Mitglieder zählen EINZELN (die kollabierte Samtgemeinde-Pille darf
// die Zahl nicht künstlich drücken); Leaf-Kommune = die Mitgliedsgemeinde, sonst
// die Portal-Stadt.
export function countKommunen(records: FacetInput[]): number {
  const set = new Set<string>();
  for (const r of records) {
    const k = memberFacet(r) ?? stadtFacet(r);
    if (k) set.add(k);
  }
  return set.size;
}

// Soll ein (z.B. aus einem geteilten Link wiederhergestelltes) Gremium erhalten
// bleiben? Ja, wenn die Id bekannt ist UND (keine Stadt gewählt ODER die Kommune
// des Gremiums mit ausgewählt ist). Bewusst UNABHÄNGIG von aktuellen Trefferzahlen
// — ein Gremium ohne Vorlage im rollierenden Zeitfenster bleibt gültig, damit ein
// geteilter Link seinen Filter nicht verliert. Id-Format: "<slug>:<name>".
export function keepGremiumFilter(
  gremiumId: string,
  selectedCities: ReadonlySet<string>,
  cityBySlug: Record<string, string>,
  isKnownId: (id: string) => boolean
): boolean {
  if (!gremiumId) return false;
  if (!isKnownId(gremiumId)) return false;
  if (selectedCities.size === 0) return true;
  const stadt = cityBySlug[gremiumId.split(":")[0]];
  return !!stadt && selectedCities.has(stadt);
}

// Matcht eine Vorlage gegen den Freitext-Suchbegriff der Metadaten-Suche: prüft
// betreff + vorlagennummer + Stadt-Facette. `query` ist der BEREITS getrimmte,
// kleingeschriebene Begriff (der Aufrufer normalisiert einmal, statt pro Record).
// Leerer Query -> true (keine Textbedingung). In der vereinheitlichten Suche
// wird ihr Ergebnis zusätzlich mit dem PDF-Volltext-Treffer ge-ODER-t, damit ein
// Titel-Treffer nicht verschwindet, nur weil der Begriff nicht im PDF steht (und
// searchTier stuft Metadaten-Treffer vor reine Volltext-Treffer).
//
// Schreibweisen-tolerant wie die FTS-Suche (buildMatchQuery): Terme matchen
// bindestrich-blind, und ein Kompositum-Term ("lokviertel") findet auch die
// getrennte Schreibweise ("Lok Viertel") über die leerzeichen-freie Variante
// des Heuhaufens. Mehrere Terme sind UND-verknüpft (wie das FTS-AND).
export function recordMatchesText(
  record: {
    slug?: string | null;
    stadt?: string | null;
    kommune?: string | null;
    dienststelle?: string | null;
    betreff?: string | null;
    vorlagennummer?: string | null;
  },
  query: string
): boolean {
  if (!query) return true;
  const hay =
    `${record.betreff || ""} ${record.vorlagennummer || ""} ${stadtFacet(record)}`.toLowerCase();
  const hayNorm = hay.replace(/-/g, "");
  const hayJoined = hayNorm.replace(/\s+/g, "");
  return query
    .split(/\s+/)
    .map((t) => t.replace(/-/g, ""))
    .filter(Boolean)
    .every((t) => hayNorm.includes(t) || hayJoined.includes(t));
}

// Relevanz-Rang einer Vorlage für die vereinheitlichte Suche: 0 = der Begriff
// steht in den Metadaten (Betreff/Nummer/Stadt-Facette, s. recordMatchesText),
// 1 = er wurde nur im PDF-Volltext gefunden. Die Trefferliste sortiert damit
// Titel-/Nummern-Treffer VOR reine Volltext-Treffer (ein Treffer im Titel ist
// fast immer relevanter als einer tief im PDF); innerhalb eines Rangs greift die
// gewählte Listensortierung. `query` ist der bereits getrimmte, kleingeschriebene
// Begriff. Leerer Query -> alle Rang 0 (ohne Suche keine Priorisierung).
export function searchTier(
  record: Parameters<typeof recordMatchesText>[0],
  query: string
): 0 | 1 {
  if (!query) return 0;
  return recordMatchesText(record, query) ? 0 : 1;
}

// Kontextuelle Facetten-Trefferzahlen: zählt `records` gruppiert nach dem von
// `keyOf` gelieferten Facetten-Key, wendet dabei ALLE `predicates` an außer dem/den
// unter `skip` benannten (Standard-Faceted-Search: eine Facette zählt gegen alle
// anderen aktiven Filter, klammert aber ihre eigene Auswahl aus, damit ihre
// übrigen Optionen sichtbar/anwählbar bleiben). `skip` ist ein einzelner Name oder
// ein Array (z.B. um Stadt UND ihre verschachtelte Gemeinde-Verfeinerung gemeinsam
// auszuklammern). `keyOf` darf einen Key, mehrere (z.B. alle Gremien einer
// Beratungsfolge — pro Record je Key nur einmal gezählt) oder null/leer (Record
// trägt zu keiner Option bei) liefern.
export function facetCounts<T>(
  records: T[],
  predicates: Record<string, (r: T) => boolean>,
  skip: string | string[],
  keyOf: (r: T) => string | string[] | null | undefined
): Map<string, number> {
  const skipSet = new Set(Array.isArray(skip) ? skip : [skip]);
  const active = Object.entries(predicates).filter(([name]) => !skipSet.has(name));
  const out = new Map<string, number>();
  for (const r of records) {
    if (!active.every(([, pred]) => pred(r))) continue;
    const raw = keyOf(r);
    const keys = raw == null ? [] : Array.isArray(raw) ? [...new Set(raw)] : [raw];
    for (const k of keys) {
      if (!k) continue;
      out.set(k, (out.get(k) || 0) + 1);
    }
  }
  return out;
}

// Trägt eine Vorlage mindestens ein per OCR (Document AI) durchsuchbar gemachtes
// Dokument? True, wenn ihre pdf_view_url ODER irgendeine dokumente[].url im
// OCR-Set liegt. Das Set enthält die vollständigen öffentlichen GCS-URLs der
// OCR-Dokumente (data/ocr-docs.json), die exakt den url-/pdf_view_url-Werten des
// Index entsprechen. Robust gegen fehlende/null-URLs. Leeres Set -> immer false.
export function recordHasOcrDoc(
  record: {
    pdf_view_url?: string | null;
    dokumente?: { url?: string | null }[];
  },
  ocrSet: ReadonlySet<string>
): boolean {
  if (ocrSet.size === 0) return false;
  if (record.pdf_view_url && ocrSet.has(record.pdf_view_url)) return true;
  for (const doc of record.dokumente ?? []) {
    if (doc.url && ocrSet.has(doc.url)) return true;
  }
  return false;
}

// --- Kommunenname → Facette ------------------------------------------------
//
// Nicht jede Datenquelle trägt einen `slug`. Der Personen-Index und das
// Themen-Register führen Kommunen als reine NAMEN — und zwar als Portal-/
// Mitgliedsnamen ("Stadt Eichendorf", "Probehain", "Bersenbrück"), nicht als
// Top-Facetten ("Samtgemeinde Lindental", "Samtgemeinde Bersenbrück"). Ein
// direkter Vergleich mit dem gespeicherten Gebiet ginge dort still ins Leere:
// wer die Samtgemeinde Lindental im Gebiet hat, sähe keinen einzigen
// Mandatsträger aus Stadt Eichendorf.
//
// Sonderfall "Bersenbrück": der Portal-Stadt-Wert steht nicht in der
// Member-Liste der Samtgemeinde (dort heißt er "Stadt Bersenbrück"), gehört
// aber zur Top-Facette "Samtgemeinde Bersenbrück".

/** Top-Facette zu einem bloßen Kommunennamen. */
export function stadtFacetForName(stadt: string): string {
  if (stadt === "Bersenbrück") return "Samtgemeinde Bersenbrück";
  return samtgemeindeOf(stadt) ?? stadt;
}

/** Mitglieds-Facette zu einem bloßen Kommunennamen (null = keine Samtgemeinde). */
export function memberFacetForName(stadt: string): string | null {
  if (stadt === "Bersenbrück") return "Stadt Bersenbrück";
  return samtgemeindeOf(stadt) ? stadt : null;
}
