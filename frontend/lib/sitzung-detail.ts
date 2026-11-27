// Reine Logik der Sitzungsseite (/sitzung/<slug>/<source_id>).
//
// Die Id-Kodierung (zwei Pfadsegmente statt eines Doppelpunkts) liegt seit der
// Vorlagen-Detailseite in lib/id-pfad.ts, weil beide Seiten dieselbe Id-Form
// tragen. Das Warum steht dort.

import { formatDatum } from "./format-date";
import { idAusPfad, idZuPfad } from "./id-pfad";
import { DOKTYP_LABEL, type SitzungsTop } from "./sitzungen";
import { vorlagePfad } from "./vorlage-detail";

/** `<slug>:<source_id>` → `/sitzung/<slug>/<source_id>`; null bei kaputter Id. */
export function sitzungPfad(id: string): string | null {
  return idZuPfad("/sitzung", id);
}

/** Der Rückweg: die beiden Segmente wieder zur Id. */
export function sitzungAusPfad(slug: string, sourceId: string): string {
  return idAusPfad(slug, sourceId);
}

/** Ein Sitzungsdokument, so wie es in `sitzungen.json` steht. */
export type SitzungsDokument = {
  doktyp?: string | null;
  label?: string | null;
  url?: string | null;
  status?: string | null;
};

/**
 * Wie ein Dokument in der Unterlagen-Liste heisst.
 *
 * Normalerweise das Doktyp-Label: „Niederschrift öffentlich" und „Protokoll
 * (öffentlicher Teil)" meinen dasselbe, und ein einheitliches Wort liest sich
 * besser als die Beschriftung der jeweiligen Quelle.
 *
 * Beim PROTOKOLLAUSZUG ist es umgekehrt. Er deckt genau einen
 * Tagesordnungspunkt ab, und eine große Ratssitzung bringt Dutzende
 * davon mit — dutzendfach „Protokollauszug" untereinander sagt nichts. Die
 * Information steht im Label, das `adapter_oparl.auszug_docs` aus TOP-Nummer
 * und Betreff baut („TOP 2.1 · Einrichtung einer Kinderbibliothek").
 */
/**
 * Die Einladungs-/Bekanntmachungs-PDFs einer Sitzung, in Quell-Reihenfolge.
 *
 * Aus ihnen entsteht die Sitzungsvorschau (`build_sitzungs_summaries.py`); die
 * Ansicht braucht sie, um unter der Vorschau auf die Quelle zu verlinken. Die
 * Doktyp-Regel liegt deshalb HIER und nicht in der Seite — sonst erbt sie nur
 * der zuerst gebaute Ausgabeweg.
 */
export function einladungsDokumente<T extends SitzungsDokument>(
  dokumente: readonly T[] | undefined | null,
): T[] {
  return (dokumente ?? []).filter((d) => d.doktyp === "einladung" && Boolean(d.url));
}


export function dokumentName(d: SitzungsDokument): string {
  const doktyp = d.doktyp ?? "";
  if (doktyp === "protokollauszug") {
    return d.label || DOKTYP_LABEL[doktyp] || "Dokument";
  }
  return DOKTYP_LABEL[doktyp] ?? d.label ?? "Dokument";
}

/**
 * Die Unterlagen in Anzeige-Reihenfolge: erst die sitzungsweiten Dokumente in
 * der Reihenfolge der Quelle, dann die Protokollauszüge.
 *
 * Stünden die Auszüge dazwischen, wäre die Niederschrift zwischen dutzenden
 * TOP-Zeilen nicht mehr zu finden — und genau sie sucht jemand, der die
 * Unterlagen einer Sitzung aufschlägt.
 */
export function sortierteDokumente<T extends SitzungsDokument>(
  dokumente: readonly T[] | undefined,
): T[] {
  const alle = [...(dokumente ?? [])];
  const auszug = (d: SitzungsDokument) => (d.doktyp === "protokollauszug" ? 1 : 0);
  return alle.sort((a, b) => auszug(a) - auszug(b));
}

/**
 * Die Tagesordnung in Anzeige-Reihenfolge.
 *
 * Sortiert wird nach `reihenfolge` (Position im Quell-Listing), NICHT nach der
 * Nummer: „Ö 10" stünde als Zeichenkette vor „Ö 2".
 */
export function sortierteTops(tops: readonly SitzungsTop[] | undefined): SitzungsTop[] {
  return [...(tops ?? [])].sort((a, b) => a.reihenfolge - b.reihenfolge);
}

/**
 * Zeigt die Seite den ehrlichen Leerzustand?
 *
 * Beide Fälle führen dorthin, und beide sind kein Fehler: Das Feld FEHLT (nie
 * nachgesehen — eine vergangene Sitzung, von der nur die Dokumente erfasst
 * sind), oder es ist LEER (nachgesehen, die Quelle gibt nichts her). Die Seite
 * sagt das offen, statt eine leere Liste als Tagesordnung auszugeben.
 */
export function zeigtLeerzustand(tops: readonly SitzungsTop[] | undefined): boolean {
  return !tops || tops.length === 0;
}

export type TopLink = { art: "vorlage" | "extern"; href: string };

/**
 * Wohin führt ein Klick auf einen Tagesordnungspunkt?
 *
 * Erste Wahl ist die aufgelöste Vorlage im Ratsmonitor. Gibt es die nicht,
 * bleibt der gekennzeichnete Weg ins Ratsinformationssystem. Gibt es auch den
 * nicht, ist der Punkt schlicht kein Link — ein Link, der nirgendwohin führt,
 * wäre schlimmer als keiner.
 */
export function linkFuerTop(top: SitzungsTop, risUrl: string | null): TopLink | null {
  const pfad = top.vorlage_id ? vorlagePfad(top.vorlage_id) : null;
  if (pfad) return { art: "vorlage", href: pfad };
  if (risUrl) return { art: "extern", href: risUrl };
  return null;
}

/**
 * Das Etikett am Punkt. Nur „nichtöffentlich" wird ausgewiesen: öffentlich ist
 * der Normalfall, und wo die Quelle nichts hergibt (`null`, z.B. regisafe),
 * wäre jede Aussage geraten.
 */
export function topKennzeichen(top: SitzungsTop): string | null {
  return top.oeffentlich === false ? "nichtöffentlich" : null;
}

/**
 * Der Stand-Satz über der Tagesordnung.
 *
 * Zwei Formulierungen, weil derselbe Satz sonst der Anzeige widerspricht: über
 * einer gefüllten Liste heißt der Stand „so sieht die Tagesordnung heute aus",
 * über dem Leerzustand dagegen „wir haben nachgesehen und nichts gefunden".
 * „Tagesordnung, Stand 11.08." direkt über „liegt keine Tagesordnung vor" las
 * sich wie ein Widerspruch.
 */
export function standSatz(
  stand: string | null | undefined,
  leer = false
): string | null {
  if (!stand) return null;
  return leer
    ? `Zuletzt nachgesehen am ${formatDatum(stand)}`
    : `Tagesordnung, Stand ${formatDatum(stand)}`;
}

/**
 * Datum und Anfangszeit einer Sitzung als EIN Satz.
 *
 * Die Uhrzeit steht im Index als "HH:MM" (gehärtet in `s3sitzungen.norm_uhrzeit`
 * — dort fällt auch der Platzhalter "00:00" heraus, den Quellen ohne gepflegte
 * Anfangszeit schreiben). Fehlt sie, nennt die Zeile nur das Datum: eine
 * erfundene Anfangszeit wäre schlimmer als gar keine.
 */
export function terminSatz(
  sitzungsdatum: string | null | undefined,
  uhrzeit: string | null | undefined
): string {
  if (!sitzungsdatum) return "Termin unbekannt";
  const datum = formatDatum(sitzungsdatum);
  return uhrzeit ? `${datum}, ${uhrzeit} Uhr` : datum;
}
