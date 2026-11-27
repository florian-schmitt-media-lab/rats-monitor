// Zeit-Split des Explorer-Index: wann wird das Archiv nachgeladen, und wie
// werden beide Staende zusammengefuehrt.
//
// **Das Problem.** `/explorer` ist ISR-vorgerendert und schickt seinen
// kompletten Datenbestand als RSC-Payload an jeden Besucher — 10,2 MB bei
// 7.105 Vorlagen (gemessen 2026-08-26), dazu 5,1 MB Sitzungen. Ein Archiv
// ueber mehrere Jahre legt noch einmal Tausende Vorlagen und Hunderte Sitzungen obendrauf. Diese
// Eintraege sind Recherche-Material: wertvoll, wenn jemand einen Vorgang ueber
// Jahre verfolgt, aber nichts, was beim ersten Seitenaufruf ueber die Leitung
// gehen muss.
//
// **Die Loesung.** Die Pipeline schreibt zusaetzlich zwei Ableitungen
// (`s3split.py`): `explorer-aktuell.json` (die letzten `AKTUELL_MONATE`
// Monate, seit 2026-09-16 sechs statt zwoelf — die Zahl ist dort eine
// Kostengrenze, s. den Kommentar an der Konstante) und
// `explorer-archiv.json`. Die Seite laedt die erste, der Client die zweite —
// aber nur, wenn der Nutzer etwas tut, das ins Archiv reicht.
//
// **Der volle Index bleibt unangetastet.** `explorer.json` und `sitzungen.json`
// sind weiter die eine Wahrheit fuer alle Server-Leser (Detailseiten,
// Volltext-Bau, Abo-Korpus, Gebiets-Aggregation). Der Split ist eine
// Ableitung, kein Umzug — s. den Modul-Docstring von `s3split.py`.
//
// Rein & DOM-frei (Schwester-Modul zu `date-presets.ts` / `filter-sort.ts`).

import { teilVon } from "./teil-hash";

// Ein Eintrag des Archiv-Manifests aus `explorer-aktuell.json`. `von`/`bis`
// sind Monate ("JJJJ-MM"); eine LISTE, damit ein spaeteres Sharding je Jahrgang
// das Schema nicht bricht.
export type ArchivInfo = {
  key: string;
  von: string | null;
  bis: string | null;
  anzahl: number;
};

// In wie viele Teile `/api/explorer-archiv/[gebiet]/[teil]` das Archiv eines
// Gebiets zerlegt (seit 2026-09-23 je Gebiet, s. lib/explorer-teile.gebietsTeil).
//
// **Warum ueberhaupt Teile.** Vercel weist eine vorgerenderte (ISR-)Antwort
// ueber 19,07 MB beim Deploy ab (`FALLBACK_BODY_TOO_LARGE`, Build gruen,
// Scheitern erst bei "Deploying outputs"). Am 2026-09-23 wog der eine
// Archiv-Endpunkt nach der vierten Kommunen-Welle 21,31 MB. Seit demselben
// Tag kommt das Archiv je Gebiet; das größte wog da gut
// 11 MB roh, vier Teile also je ~3 MB. Waechst es mit dem
// 12-Jahres-Archiv ueber die Warngrenze der Groessenwache (12 MiB je Teil),
// ist die Zahl der Regler — sie zu aendern ist sicher.
export const ARCHIV_TEILE = 4;

/**
 * Der Teil (0 … ARCHIV_TEILE-1), in dem ein Archiv-Eintrag ausgeliefert wird.
 * Stabil je Id, s. `teil-hash.ts`.
 */
export function archivTeilVon(id: string): number {
  return teilVon(id, ARCHIV_TEILE);
}

/**
 * Ist der nachgeladene Archiv-Stand vollstaendig?
 *
 * Je Teil: `anzahl` (geliefert) und `gesamt` (Archiv-Vorlagen in der Datei,
 * aus der die Route den Teil gebaut hat). `manifestAnzahl` ist die Summe aus
 * dem Archiv-Manifest der Aktuell-Teile.
 *
 * - **Exakt gegen `gesamt`.** Nennen alle Teile dasselbe `gesamt`, stammen sie
 *   aus einer Dateifassung, und die Summe muss genau stimmen (die Teile sind
 *   per Hash disjunkt). Nennen sie verschiedene, liegen sie ein paar Minuten
 *   nach einem Pipeline-Lauf aus zwei Fassungen vor (ISR revalidiert jeden
 *   Teil einzeln); dann gilt die kleinere Fassung als Untergrenze.
 * - **Das Manifest nur grob.** Es kommt aus einem anderen ISR-Eintrag und kann
 *   um einen Monat danebenliegen; exakt verglichen gaebe das einmal im Monat
 *   einen Fehlalarm. Es faengt den Fall ab, den `gesamt` nicht sieht: eine
 *   fehlende Archiv-Datei (alle Teile leer, `gesamt` 0).
 * - Teile ohne `gesamt` (Client neuer als die Route) pruefen auf leere Teile:
 *   ab 20 Eintraegen je Teil ist ein leerer Teil per Hash ein Defekt.
 */
export function archivVollstaendig(
  teile: { anzahl: number; gesamt?: number }[],
  manifestAnzahl: number,
): boolean {
  const summe = teile.reduce((a, t) => a + t.anzahl, 0);
  if (manifestAnzahl > 0 && summe === 0) return false;
  const gesamte = teile.map((t) => t.gesamt).filter((g): g is number => typeof g === "number");
  if (teile.length > 0 && gesamte.length === teile.length) {
    const min = Math.min(...gesamte);
    return min === Math.max(...gesamte) ? summe === min : summe >= min;
  }
  if (!(manifestAnzahl > 0)) return true;
  if (manifestAnzahl >= 20 * teile.length && teile.some((t) => t.anzahl === 0)) return false;
  return true;
}

/**
 * Die Manifest-Zahl, die `archivVollstaendig` fuer ein GEBIET bekommt.
 *
 * Seit 2026-09-23 kommt das Archiv je Gebiet
 * (`/api/explorer-archiv/[gebiet]/[teil]`), und `gesamt` je Teil zaehlt nur
 * das Gebiet. Das Manifest zaehlt dagegen alle Gebiete; gegen ein Gebiet ohne
 * einen einzigen Archiv-Eintrag gehalten, sähe es wie ein leeres, also
 * kaputtes Archiv aus. Es bleibt deshalb nur fuer seinen eigentlichen Fall
 * im Spiel, die fehlende Archiv-Datei: die erkennen die Teile selbst an
 * `datei` (Archiv-Vorlagen der ganzen Datei). Hat die Datei Eintraege, gibt
 * es 0 zurueck, und `gesamt` entscheidet allein.
 */
export function manifestFuerGebiet(teile: { datei?: number }[], manifestAnzahl: number): number {
  return teile.some((t) => (t.datei ?? 0) > 0) ? 0 : manifestAnzahl;
}

/**
 * Das Archiv-Manifest, zugeschnitten auf ein Gebiet.
 *
 * Die Pipeline schreibt EIN Manifest ueber alle Gebiete (`s3split.manifest`).
 * Seit 2026-09-23 laedt aber jeder nur das Archiv seines Gebiets — der Knopf
 * „Archiv laden (N Vorlagen)" nannte da einer Redakteurin aus einem
 * kleinen Gebiet die Zahl samt dem Backfill eines anderen Gebiets, und die Monatsauswahl reichte Jahre zurück, wo
 * ihr Gebiet gar kein Archiv hat. Die Aktuell-Route zaehlt deshalb selbst:
 * `archivImGebiet` sind die Archiv-Vorlagen des Gebiets, Spanne wie
 * `s3split._spanne` (Monate der vorhandenen Daten).
 *
 * Das Pipeline-Manifest bleibt unveraendert stehen,
 * - wenn die gelesene Archiv-Datei leer ist (`dateiAnzahl` 0), obwohl es
 *   Eintraege verspricht: dann fehlt die Datei (404). Ein leeres Manifest
 *   liesse den Knopf still verschwinden; so bleibt er, und das Laden scheitert
 *   sichtbar (`manifestFuerGebiet`);
 * - bei mehreren Archiv-Dateien (Sharding je Jahrgang): ein Eintrag nennt
 *   seine Datei nicht — lieber die bisherige Gesamtzahl als eine geratene
 *   Aufteilung.
 */
export function manifestImGebiet(
  manifest: ArchivInfo[],
  archivImGebiet: { freigabedatum?: string | null }[],
  dateiAnzahl: number,
): ArchivInfo[] {
  if (manifest.length !== 1) return manifest.length === 0 ? [] : manifest;
  if (dateiAnzahl === 0) return manifest;
  if (archivImGebiet.length === 0) return [];
  const monate = archivImGebiet
    .map((v) => (v.freigabedatum ?? "").slice(0, 7))
    .filter(Boolean)
    .sort();
  return [
    {
      key: manifest[0].key,
      von: monate[0] ?? null,
      bis: monate[monate.length - 1] ?? null,
      anzahl: archivImGebiet.length,
    },
  ];
}

// Die Filterwerte, an denen sich das Nachladen entscheidet.
export type ArchivFilter = { q: string; mfrom: string; mto: string };

/**
 * Braucht die aktuelle Filterlage den Archiv-Teil?
 *
 * Drei Ausloeser, jeder mit eigenem Grund:
 *
 * 1. **Eine Volltextsuche.** Die Suche laeuft server-seitig gegen die FTS-DB,
 *    und die deckt den GANZEN Bestand ab (`build_fulltext_db` liest den vollen
 *    Index). Ohne die Archiv-Daten faende ein Treffer auf eine Vorlage von 2022
 *    im Explorer keine Karte und fiele STILL aus der Trefferliste — das waere
 *    schlimmer als ein Download.
 * 2. **Eine Untergrenze vor dem Schnitt.** Deckt die Zeitraum-Pillen (auch das
 *    3-Jahres-Preset), die Monats-Selects, den Datepicker und geteilte Links
 *    ab, die der Client nach dem Mount aus der URL uebernimmt.
 * 3. **Eine Obergrenze ohne Untergrenze** ("ab Beginn bis X") reicht per
 *    Definition ins Archiv.
 *
 * `schnitt === null` heisst: die Pipeline liefert (noch) keine geteilte
 * Fassung, das Frontend hat ohnehin den vollen Index -> nie nachladen.
 */
export function brauchtArchiv(f: ArchivFilter, schnitt: string | null): boolean {
  if (!schnitt) return false;
  if ((f.q ?? "").trim() !== "") return true;
  const von = (f.mfrom ?? "").trim();
  const bis = (f.mto ?? "").trim();
  if (von) return von < schnitt;
  return bis !== "";
}

/**
 * Aktuell + Archiv zu einer Liste, Duplikate per `id` entfernt.
 *
 * Der aktuelle Stand gewinnt: der Grenzmonat liegt mit Absicht in BEIDEN
 * Dateien (das ist die Lueckenfreiheits-Garantie beim Monatswechsel, s.
 * `s3split.teile`), und von zwei Fassungen desselben Eintrags ist die aus der
 * Aktuell-Datei die frischere.
 *
 * Sortiert wird neueste zuerst — dieselbe Ordnung, in der die Pipeline den
 * Index schreibt (`s3index._sorted`) und in der der Explorer per Default
 * anzeigt. Eintraege ohne Datum landen hinten, verschwinden aber nie.
 */
export function mergeNachId<T extends { id: string }>(
  aktuell: T[],
  archiv: T[],
  datum: (r: T) => string | null | undefined,
): T[] {
  const nachId = new Map<string, T>();
  for (const r of archiv ?? []) if (r?.id) nachId.set(r.id, r);
  for (const r of aktuell ?? []) if (r?.id) nachId.set(r.id, r);
  return [...nachId.values()].sort((a, b) =>
    (datum(b) ?? "").localeCompare(datum(a) ?? ""),
  );
}

/**
 * Die Monate der Archiv-Spanne ("JJJJ-MM"), aelteste zuerst.
 *
 * Sie muessen in den Zeitraum-Selects stehen, sonst kann niemand einen
 * Archiv-Monat auswaehlen — und ohne Auswahl loest auch niemand das Nachladen
 * aus. Ein Manifest ohne Spanne (leeres Archiv) liefert nichts.
 */
export function archivMonate(info: ArchivInfo[]): string[] {
  const out: string[] = [];
  for (const eintrag of info ?? []) {
    const von = eintrag?.von;
    const bis = eintrag?.bis;
    if (!von || !bis || bis < von) continue;
    let [jahr, monat] = von.split("-").map(Number);
    for (let i = 0; i < 12 * 100; i++) {
      const m = `${jahr}-${String(monat).padStart(2, "0")}`;
      if (m > bis) break;
      out.push(m);
      monat += 1;
      if (monat > 12) {
        monat = 1;
        jahr += 1;
      }
    }
  }
  return [...new Set(out)].sort();
}

// Der geteilte Stand, wie ihn `data/explorer-aktuell.json` traegt.
export type GeteilterStand<T> = {
  records: T[];
  schnitt: string | null;
  archiv: ArchivInfo[];
};

/**
 * Rohantwort -> geteilter Stand, oder `null`, wenn sie unbrauchbar ist.
 *
 * Der Rueckfall haengt daran: erkennt der Loader keinen Stand, laedt die Seite
 * den vollen Index mit `schnitt: null` und verhaelt sich exakt wie vor dem
 * Split. Das ist der Normalfall waehrend eines halben Rollouts (Frontend
 * deployt, Pipeline noch nicht — oder Pipeline zurueckgerollt) und darf die
 * Seite nie leeren. Ein blankes Array wird deshalb ausdruecklich abgelehnt:
 * genau das liegt unter `data/explorer.json`, und ein vertauschter Key soll
 * den Rueckfall ausloesen, nicht einen Stand ohne Schnitt vortaeuschen.
 */
export function deuteAktuell<T>(data: unknown): GeteilterStand<T> | null {
  if (!data || typeof data !== "object" || Array.isArray(data)) return null;
  const o = data as Record<string, unknown>;
  if (!Array.isArray(o.records) || typeof o.schnitt !== "string") return null;
  return {
    records: o.records as T[],
    schnitt: o.schnitt,
    archiv: Array.isArray(o.archiv) ? (o.archiv as ArchivInfo[]) : [],
  };
}

/**
 * Der Monat ("JJJJ-MM"), ab dem die Seite ohne Nachladen ausliefert.
 *
 * Die Hinweiszeile im Explorer nannte das Fenster bis zum 2026-09-16 als
 * FESTEN TEXT ("die letzten 12 Monate") und log ab dem Tag, an dem
 * `s3split.AKTUELL_MONATE` auf 6 fiel. Die Zeile ist der einzige Ort, an dem
 * ein Nutzer erfaehrt, dass die Trefferzahl nicht ueber dem ganzen Bestand
 * steht — sie darf deshalb keine Zahl behaupten, die in der Pipeline gepflegt
 * wird. `null` heisst: nichts sagen. Das deckt beides ab, den fehlenden
 * Schnitt (dann liegt ohnehin der volle Index vor) und einen unerwarteten
 * Wert; eine falsche Monatsangabe waere schlimmer als keine.
 */
export function schnittMonat(schnitt: string | null | undefined): string | null {
  if (!schnitt || !/^\d{4}-\d{2}-\d{2}$/.test(schnitt)) return null;
  return schnitt.slice(0, 7);
}

// Der Ladezustand des Archiv-Teils, wie ihn `explorer-client` fuehrt.
export type ArchivStatus = "idle" | "laedt" | "da" | "fehler";

/**
 * Was die Hinweiszeile unter der Kommunen-Ueberschrift sagen soll.
 *
 * Die Zeile ist der einzige Ort, an dem ein Nutzer erfaehrt, dass er gerade
 * NICHT den ganzen Bestand vor sich hat. Ohne sie liest sich eine Trefferzahl
 * ueber dem Aktuell-Fenster wie ein endgueltiges Ergebnis — das waere
 * schlimmer als ein langsamer Erstaufruf.
 *
 * `anzahl` steht mit im Knopf: „Archiv laden" allein verschweigt, ob dahinter
 * zwanzig oder dreitausend Vorlagen liegen (dieselbe Regel wie beim
 * „N weitere Mitglieder anzeigen" der Sitzungs-Seitenspalte).
 */
export function archivHinweis(
  info: ArchivInfo[],
  status: ArchivStatus,
): { art: "keins" | "ladbar" | "laedt" | "geladen" | "fehler";
     von: string | null; bis: string | null; anzahl: number } {
  const eintraege = info ?? [];
  const anzahl = eintraege.reduce((n, e) => n + (e?.anzahl ?? 0), 0);
  const monate = archivMonate(eintraege);
  const von = monate[0] ?? null;
  const bis = monate[monate.length - 1] ?? null;
  // Kein Manifest heisst: es gibt nichts nachzuladen. Dann darf die Zeile auch
  // keinen Knopf zeigen — er liefe ins Leere.
  const art = anzahl === 0 ? "keins"
    : status === "laedt" ? "laedt"
    : status === "da" ? "geladen"
    : status === "fehler" ? "fehler"
    : "ladbar";
  return { art, von, bis, anzahl };
}
