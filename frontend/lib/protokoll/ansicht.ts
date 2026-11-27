// Aufbereitung des Nutzungs-Protokolls für /statistik. Reine Logik, damit die
// Seite selbst nur noch rendert (und das hier ohne DOM testbar bleibt).
//
// Der Grundsatz: Ereignisarten, die dieses Modul nicht kennt, werden STILL
// ÜBERGANGEN statt irgendwo einsortiert. Das Protokoll wird von zwei
// Programmen in zwei Sprachen beschrieben (Python-Abo-Dienst, Next-Route);
// eine später hinzukommende Art darf die Seite nicht mit Leer-Karten fluten,
// bevor jemand entschieden hat, wie sie aussehen soll.

export type ProtokollEintrag = {
  id: string;
  zeit: string;
  art: string;
  [feld: string]: unknown;
};

export const THEMEN_ARTEN = [
  "vorschau",
  "vorschau_fehler",
  "abo_angelegt",
  "abo_geloescht",
  "rueckblick",
] as const;

export const ART_LABELS: Record<string, string> = {
  vorschau: "Vorschau",
  vorschau_fehler: "Vorschau gescheitert",
  abo_angelegt: "Abo angelegt",
  abo_geloescht: "Abo gelöscht",
  rueckblick: "90-Tage-Rückblick",
};

export type Geteilt = {
  themen: ProtokollEintrag[];
  suchen: ProtokollEintrag[];
  anzahlVorschauen: number;
  anzahlAbos: number;
};

export function teileProtokoll(eintraege: ProtokollEintrag[]): Geteilt {
  const themen = eintraege.filter((e) =>
    (THEMEN_ARTEN as readonly string[]).includes(e.art)
  );
  return {
    themen,
    suchen: eintraege.filter((e) => e.art === "suche"),
    anzahlVorschauen: themen.filter(
      (e) => e.art === "vorschau" || e.art === "vorschau_fehler"
    ).length,
    anzahlAbos: themen.filter((e) => e.art === "abo_angelegt").length,
  };
}

export type Suchbegriff = {
  begriff: string;
  anzahl: number;
  treffer: number;
  zuletzt: string;
};

/**
 * Bündelt gleiche Begriffe (Groß-/Kleinschreibung und Rand-Leerzeichen egal).
 * Behalten wird die Schreibweise und die Trefferzahl des JÜNGSTEN Vorkommens:
 * ändert sich der Bestand, ist die letzte Zahl die wahre.
 */
export function suchbegriffeGebuendelt(eintraege: ProtokollEintrag[]): Suchbegriff[] {
  const nach = new Map<string, Suchbegriff>();
  for (const e of eintraege) {
    if (e.art !== "suche") continue;
    const roh = typeof e.begriff === "string" ? e.begriff.trim() : "";
    if (!roh) continue;
    const schluessel = roh.toLowerCase();
    const treffer = typeof e.treffer === "number" ? e.treffer : 0;
    const vorhanden = nach.get(schluessel);
    if (!vorhanden) {
      nach.set(schluessel, { begriff: roh, anzahl: 1, treffer, zuletzt: e.zeit });
      continue;
    }
    vorhanden.anzahl += 1;
    if (e.zeit > vorhanden.zuletzt) {
      vorhanden.zuletzt = e.zeit;
      vorhanden.treffer = treffer;
      vorhanden.begriff = roh;
    }
  }
  return [...nach.values()].sort(
    (a, b) => b.anzahl - a.anzahl || (a.zuletzt < b.zuletzt ? 1 : -1)
  );
}

const ZEIT_FORMAT = new Intl.DateTimeFormat("de-DE", {
  timeZone: "Europe/Berlin",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

/** Zeitstempel in Berliner Zeit — der Zeitrahmen, in dem die Redaktion denkt. */
export function zeitLabel(zeit: string): string {
  const d = new Date(zeit);
  if (Number.isNaN(d.getTime())) return zeit;
  return ZEIT_FORMAT.format(d);
}

/**
 * Länge der angezeigten Kurzform. Das volle Pseudonym hat 16 Hex-Zeichen
 * (SPEC §4.2); für das Auge einer Redaktion mit ein paar Dutzend Nutzern
 * unterscheiden die ersten 8 zuverlässig genug, und eine Zeile mit 16
 * Zufallszeichen liest niemand mehr. Der FILTER arbeitet trotzdem immer auf
 * dem vollen Wert, sonst würde die Kürzung zum Kollisionsrisiko.
 */
export const PSEUDONYM_KURZ = 8;

/**
 * Ein Pseudonym ist reiner Hex-Text. Die Prüfung hält zweierlei draußen:
 * Müll (leere Strings, `null` aus dem fail-open-Pfad des Abo-Dienstes) und
 * vor allem Alt-Werte aus der Zeit vor der Pseudonymisierung. Eine
 * E-Mail-Adresse ist kein Hex und fällt damit von selbst durch.
 * Kürzer als die Kurzform wird nicht akzeptiert: was man ohnehin nicht
 * anzeigen kann, ist auch als Filter-Schlüssel wertlos.
 */
function gueltigesPseudonym(wert: unknown): string {
  if (typeof wert !== "string") return "";
  const roh = wert.trim().toLowerCase();
  if (roh.length < PSEUDONYM_KURZ) return "";
  return /^[0-9a-f]+$/.test(roh) ? roh : "";
}

/**
 * Wer war das? Nur die Kurzform des Pseudonyms, sonst "unbekannt".
 *
 * Hier stand früher die Kette Adresse > Browser-Kennung > "anonym". Sie ist
 * ERSATZLOS entfallen: die Weboberfläche zeigt zu einem Pseudonym niemals
 * einen Namen und niemals eine Adresse (SPEC §4.3), aufgelöst wird allein per
 * CLI. Alt-Einträge, die noch ein Feld `email` tragen, bleiben deshalb
 * bewusst "unbekannt" — die Adresse steht zwar im Bestand, aber nicht auf
 * dieser Seite.
 */
export function pseudonymLabel(eintrag: Record<string, unknown>): string {
  const voll = gueltigesPseudonym(eintrag.pseudonym);
  return voll ? voll.slice(0, PSEUDONYM_KURZ) : "unbekannt";
}

/**
 * Filtert das Protokoll auf einen Nutzer (`?nutzer=<pseudonym>`, SPEC §12.3).
 * Ohne Angabe bleibt alles stehen, damit ein fehlender Query-Parameter die
 * Seite nicht leer aussehen lässt. Verglichen wird das VOLLE Pseudonym,
 * getrimmt und ohne Rücksicht auf die Schreibweise: Hex ist Hex, und der Wert
 * kommt aus einer URL, die jemand von Hand zusammengesetzt haben kann.
 */
export function filtereNachPseudonym(
  eintraege: ProtokollEintrag[],
  pseudonym: string | null | undefined
): ProtokollEintrag[] {
  const gesucht = typeof pseudonym === "string" ? pseudonym.trim().toLowerCase() : "";
  if (!gesucht) return eintraege;
  return eintraege.filter(
    (e) => gueltigesPseudonym(e.pseudonym) === gesucht
  );
}

export type PseudonymZeile = {
  pseudonym: string;
  kurz: string;
  anzahl: number;
};

/**
 * Die Pseudonyme eines Zeitraums, damit die Seite daraus eine Auswahlliste
 * bauen kann. Absteigend nach Anzahl (wer viel gemacht hat, ist gesucht),
 * bei Gleichstand alphabetisch — sonst wechselte die Reihenfolge bei jedem
 * Aufruf und die Links sprängen unter dem Mauszeiger weg.
 *
 * Einträge ohne gültiges Pseudonym erscheinen nicht: ein Sammel-Eintrag
 * "unbekannt" wäre kein Nutzer, sondern ein Topf, in dem verschiedene Leute
 * liegen — als Filter also eine Falschaussage.
 */
export function pseudonymeImProtokoll(eintraege: ProtokollEintrag[]): PseudonymZeile[] {
  const nach = new Map<string, PseudonymZeile>();
  for (const e of eintraege) {
    const voll = gueltigesPseudonym(e.pseudonym);
    if (!voll) continue;
    const vorhanden = nach.get(voll);
    if (vorhanden) {
      vorhanden.anzahl += 1;
      continue;
    }
    nach.set(voll, { pseudonym: voll, kurz: voll.slice(0, PSEUDONYM_KURZ), anzahl: 1 });
  }
  return [...nach.values()].sort(
    (a, b) => b.anzahl - a.anzahl || a.pseudonym.localeCompare(b.pseudonym)
  );
}

/**
 * Eigen-Traffic aus dem Protokoll heraushalten (SPEC §5.5).
 *
 * Der Abo-Dienst schreibt seine Ereignisse aus Python heraus und kennt die
 * Adress-Ausschlussliste nicht — er trägt nur ein Pseudonym ein. Die Regel
 * greift deshalb erst hier, auf dem Leseweg, und dafür für JEDEN Schreiber
 * zugleich: was der Pipeline später an Ereignisarten noch einfällt, ist
 * automatisch mitgefiltert.
 *
 * Verglichen wird das VOLLE Pseudonym in derselben normierten Form wie beim
 * Nutzer-Filter; eine Kurzform darf nicht treffen, sonst nähme eine Kollision
 * in den ersten 8 Zeichen einem echten Redakteur seine Einträge weg.
 */
export function ohneAusgeschlossene(
  eintraege: ProtokollEintrag[],
  pseudonyme: ReadonlySet<string>
): ProtokollEintrag[] {
  if (pseudonyme.size === 0) return eintraege;
  return eintraege.filter((e) => {
    const voll = gueltigesPseudonym(e.pseudonym);
    return !voll || !pseudonyme.has(voll);
  });
}
