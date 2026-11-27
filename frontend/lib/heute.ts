// Reine Logik der Heute-Ansicht: Begrüßung, „neu seit deinem letzten Besuch",
// Gebiets-Beschreibung und anstehende Sitzungen.
//
// Kein React, kein fetch, kein localStorage — alles, was hier steht, ist mit
// Vitest prüfbar (Schwester-Muster zu lib/filter-sort.ts und lib/sitzungen.ts).
// Die Heute-Ansicht selbst baut daraus nur noch die Oberfläche.
//
// WICHTIG ZUR DATENLAGE: Die Ansicht erfindet nichts. Sie rechnet ausschließlich
// mit dem, was die Pipeline ohnehin liefert — `explorer.json` (Vorlagen mit
// Freigabedatum), `sitzungen.json` (Sitzungen samt Dokumenten) und den
// Nutzer-Einstellungen. Wo eine Angabe fehlt, fehlt sie auch in der Anzeige.

import { istPersonAbo } from "./abo-person";
import { istGremienAbo } from "./abo-gremien";
import { memberFacet, stadtFacet } from "./filter-sort";
import {
  kommuneZustandAuswahl,
  staedteWort,
  type Gebiet as GebietAuswahl,
} from "./gebiet";
import { formatDatum as deutschesDatum } from "./format-date";
import type { SitzungsDokFlat } from "./sitzungen";
import { DOKTYP_LABEL } from "./sitzungen";
// Das Etikett eines Dokuments („Protokoll", „Antrag", bei unbekanntem Doktyp
// das RIS-Label) entsteht an EINER Stelle — dieselbe Regel speist die
// Trefferliste des Explorers und die Fundstellen im Personen-Dossier.
import { dokumentLabel } from "./treffer-gruppen";
import { buildPdfHref } from "./pdf-nav";
import { sitzungPfad } from "./sitzung-detail";
import { vorlagePfad } from "./vorlage-detail";

/**
 * Die Felder einer Vorlage, die der Feed braucht — bewusst ein eigener,
 * schmaler Typ statt `Vorlage` aus explorer-data: so hängt diese reine Logik
 * nicht am Lade-Modul, und ein Test kommt mit einer Handvoll Felder aus.
 */
export type VorlageLike = {
  id: string;
  slug: string | null;
  stadt: string | null;
  kommune?: string | null;
  vorlagennummer: string | null;
  betreff: string | null;
  vorlagenart: string | null;
  freigabedatum: string | null;
  detail_url: string | null;
  pdf_view_url: string | null;
  dokumente?: { rolle?: string | null }[];
  beratungen?: { gremium: string | null; sitzungsdatum: string | null }[];
  kurzzusammenfassung?: string | null;
};

/** Ein Eintrag der Trefferliste auf der Heute-Ansicht. */
export type FeedEintrag = {
  /** Stabil über Neuladen hinweg — Schlüssel des Gelesen-Zustands. */
  id: string;
  /**
   * Die Id, unter der dieses Dokument in `explorer.json` bzw. `sitzungen.json`
   * steht — und damit auch beim Abo-Dienst (`AboTreffer.id`, s.
   * `lib/abo.trefferDokumentId`). Bei Vorlagen ist sie identisch mit `id`; bei
   * Sitzungsdokumenten NICHT: dort ist `id` die Dokument-URL, die der
   * Abo-Dienst gar nicht kennt.
   */
  quellId: string;
  art: "vorlage" | "sitzungsdokument";
  /** Kommunen-Slug des Portals (Dateiname des PDF-Downloads, Nutzungsstatistik). */
  slug: string;
  /** Doktyp/Vorlagenart, wird als farbiger Chip gezeigt. */
  doktyp: string;
  /**
   * Die rohe Vorlagenart (nur Vorlagen). `doktyp` ist das Anzeige-Label; "Neu
   * erstellen" braucht den Registry-Schlüssel, um Arten ohne Prompt zu
   * erkennen.
   */
  vorlagenart?: string | null;
  stadt: string;
  kommune: string;
  /**
   * Der Facetten-Wert der Kommune (`stadtFacet`) — Samtgemeinden sind hier
   * zusammengefasst. Genau dieser Wert steht in `hiddenStaedte`, deshalb reist
   * er mit: nur so kann die Ansicht das persönliche Gebiet anwenden, ohne den
   * ganzen Vorlagen-Index in den Browser zu schicken.
   */
  stadtFacet: string;
  /**
   * Die Mitgliedsgemeinde innerhalb einer Samtgemeinde (`memberFacet`), sonst
   * null. Reist aus demselben Grund mit wie `stadtFacet`: Das Gebiet lässt sich
   * bis auf die Gemeinde herunterbrechen, und die Auswahl wirkt im Browser.
   */
  gemeindeFacet: string | null;
  /** Freigabe- bzw. Sitzungsdatum (ISO), nach dem sortiert wird. */
  datum: string;
  titel: string;
  /** Zweite Metazeile: Vorlagennummer bzw. Gremium und Sitzungstermin. */
  kennung: string;
  pdfUrl: string;
  detailUrl: string;
  zusammenfassung?: string | null;
  anlagen: number;
  beratungen: { gremium: string | null; sitzungsdatum: string | null }[];
};

/** Vornamen aus einem Anzeigenamen ziehen („Alex Muster" → „Alex"). */
function vorname(name: string): string {
  return name.trim().split(/\s+/)[0] ?? "";
}

/**
 * Tageszeit-Gruß. `stunde` ist die lokale Stunde (0–23) — hereingereicht statt
 * hier aus `new Date()` gelesen, damit die Funktion testbar bleibt und die
 * Ansicht die Zeitzone bestimmt (Europe/Berlin).
 */
export function begruessung(stunde: number, name?: string | null): string {
  const tageszeit =
    stunde < 11 ? "Guten Morgen" : stunde < 18 ? "Guten Tag" : "Guten Abend";
  const v = name ? vorname(name) : "";
  return v ? `${tageszeit}, ${v}` : tageszeit;
}

/**
 * Doktypen, zu denen die Sitzungsvorschau passt: die, die die Sitzung
 * ANKÜNDIGEN. Steht hier oben, damit ein neuer Doktyp die Entscheidung an
 * einer Stelle trifft statt in der Schleife.
 */
const KUENDIGT_AN = new Set(["einladung", "tagesordnung"]);

/**
 * Baut die gemeinsame Trefferliste aus Vorlagen und Sitzungsdokumenten,
 * neueste zuerst.
 *
 * Beide Quellen liegen im Explorer in getrennten Sektionen — auf der
 * Heute-Ansicht gehören sie in EINE Liste: Ein Redakteur, der morgens
 * nachsieht, was neu ist, unterscheidet nicht zwischen „Vorlage" und
 * „Protokoll", er will wissen, was seit gestern dazugekommen ist.
 */
export function baueFeed({
  vorlagen,
  sitzungsdokumente,
  sitzungsVorschauen,
  limit = 60,
}: {
  vorlagen: VorlageLike[];
  sitzungsdokumente: SitzungsDokFlat[];
  /**
   * Sitzungs-Id -> Vorschautext aus `data/sitzungs-summaries.json`. Optional:
   * ohne sie sieht der Feed aus wie bisher.
   */
  sitzungsVorschauen?: Record<string, string>;
  limit?: number;
}): FeedEintrag[] {
  const eintraege: FeedEintrag[] = [];

  for (const v of vorlagen) {
    if (!v.freigabedatum) continue;
    eintraege.push({
      id: v.id,
      quellId: v.id,
      art: "vorlage",
      slug: v.slug || "",
      doktyp: dokumentLabel({ familie: "vorlage", vorlagenart: v.vorlagenart }),
      vorlagenart: v.vorlagenart,
      stadt: v.stadt || "",
      kommune: v.kommune || v.stadt || "",
      stadtFacet: stadtFacet(v),
      gemeindeFacet: memberFacet(v),
      datum: v.freigabedatum,
      titel: v.betreff || "(ohne Titel)",
      kennung: v.vorlagennummer || "",
      pdfUrl: v.pdf_view_url || "",
      detailUrl: v.detail_url || "",
      zusammenfassung: v.kurzzusammenfassung,
      // Das erste Dokument ist die Vorlage selbst, alles Weitere sind Anlagen.
      anlagen: Math.max(0, (v.dokumente?.length ?? 0) - 1),
      beratungen: v.beratungen ?? [],
    });
  }

  for (const d of sitzungsdokumente) {
    // Protokollauszüge bleiben draußen. Eine einzige Ratssitzung eines großen
    // Stadtrats bringt Dutzende davon mit, alle am selben Tag freigegeben und alle mit
    // demselben Gremium als Titel — sie würden den Feed fluten und alles
    // andere verdrängen. Der Beschluss erreicht die Redaktion über die neu
    // erzeugte Kurzzusammenfassung der Vorlage, die ohnehin im Feed steht;
    // auffindbar bleiben die Auszüge über die Explorer-Pille, die
    // Sitzungsseite und die Volltextsuche.
    if (d.bucket === "protokollauszug") continue;
    // Maßgeblich ist, wann das Dokument ERSCHIENEN ist, nicht wann die Sitzung
    // war: Niederschriften kommen regelmäßig Wochen später (bei Melle gemessen
    // 54 Tage). Nach Sitzungsdatum sortiert stünde ein frisches Protokoll ganz
    // unten — genau dann unsichtbar, wenn es neu ist. Wo das Freigabedatum
    // fehlt (ALLRIS classic, regisafe), bleibt das Sitzungsdatum der beste
    // verfügbare Anhaltspunkt.
    const datum = d.freigabedatum || d.sitzungsdatum;
    if (!datum) continue;
    const sitzungsterminText = d.sitzungsdatum
      ? `Sitzung vom ${deutschesDatum(d.sitzungsdatum)}`
      : "";
    // Die Vorschau entsteht aus der EINLADUNG und kündigt an, was ansteht
    // („steht im Mittelpunkt"). Sie gehört deshalb an die Dokumente, die die
    // Sitzung ankündigen — über einer Niederschrift oder Beschlussübersicht
    // behauptete derselbe Satz etwas Falsches über eine gelaufene Sitzung.
    const vorschau = KUENDIGT_AN.has(d.bucket)
      ? sitzungsVorschauen?.[d.sitzungId]
      : undefined;
    eintraege.push({
      id: d.key,
      quellId: d.sitzungId,
      art: "sitzungsdokument",
      slug: d.slug || "",
      doktyp: dokumentLabel({ familie: "sitzung", doktyp: d.bucket, label: d.label }),
      stadt: d.stadt || "",
      kommune: d.kommune || d.stadt || "",
      stadtFacet: stadtFacet(d),
      gemeindeFacet: memberFacet(d),
      datum,
      // Titel ist das GREMIUM: „Niederschrift" steht schon als Chip daneben
      // und sagt für sich genommen nichts darüber, worum es ging. Das Gremium
      // ist die Information, an der ein Redakteur entscheidet, ob er
      // hineinsieht.
      titel: d.gremium || d.label || DOKTYP_LABEL[d.bucket] || "Sitzungsdokument",
      kennung: sitzungsterminText,
      pdfUrl: d.url,
      detailUrl: d.detailUrl || "",
      ...(vorschau?.trim() ? { zusammenfassung: vorschau } : {}),
      anlagen: 0,
      beratungen: [],
    });
  }

  eintraege.sort((a, b) => (a.datum < b.datum ? 1 : a.datum > b.datum ? -1 : 0));
  return eintraege.slice(0, limit);
}

/**
 * Die Themen-Abos, die in der Karte „Deine Themen" stehen dürfen.
 *
 * `GET /abos` liefert mehr, als die Karte behaupten darf: das kuratierte
 * Beispiel-Abo bekommt JEDER mit, und Abbestellen ist ein
 * Soft-Delete (das Abo bleibt mit `aktiv: false` in der Antwort). Beides unter
 * der Überschrift „Deine Themen" wäre falsch — und der Leerzustand („Noch kein
 * Thema im Blick") wäre unerreichbar, solange das Beispiel mitzählt.
 *
 * Dieselbe Regel wie bei den beobachteten Personen
 * (`lib/beobachtet.sortiereBeobachtete`); die Verwaltungsseite trennt
 * Beispiele und Eigene sichtbar in zwei Abschnitte, die Seitenspalte hat dafür
 * keinen Platz und zeigt deshalb nur die eigenen.
 */
export function eigeneThemenAbos<
  T extends { typ?: string | null; person?: unknown; aktiv?: boolean; beispiel?: boolean },
>(abos: T[]): T[] {
  // `istPersonAbo` statt `typ === "person"`: Ein Personen-Abo ohne verwertbare
  // Personendaten fällt aus der Personen-Karte heraus (s. dort) — es soll
  // deshalb hier stehen bleiben, statt aus der Ansicht zu verschwinden.
  // Gremien- und Sitzungs-Abos sind keine Themen: sie haben keine Regel, und
  // ihre Treffer ordnet die Seitenspalte nicht zu.
  return abos.filter(
    (a) =>
      !istPersonAbo(a) && !istGremienAbo(a) && a.typ !== "storyalarm" && a.aktiv !== false && !a.beispiel,
  );
}

/**
 * Was eine Karte der Heute-Ansicht anzeigen soll: den Ladezustand, den
 * Leerzustand oder ihre Einträge.
 *
 * Klingt nach einem Dreizeiler in der Oberfläche, war aber ein echter Fehler:
 * `/heute` rechnete mit `abos ?? []` und prüfte dann nur `länge > 0`. Solange
 * `GET /abos` lief, war die Liste damit leer und die Karte behauptete „Noch
 * kein Thema im Blick" — einem Redakteur mit drei Themen gegenüber. Mit der
 * immer-warmen Instanz dauerte das 0,1 s und fiel niemandem auf. Seit der
 * Abo-Dienst scale-to-zero läuft (2026-08-20), sind es bei einem Kaltstart
 * ~2,5 s, und das reicht, um den Satz zu lesen und ihm zu glauben.
 *
 * `null` heißt „noch nicht geladen", `[]` heißt „geladen und wirklich leer".
 * Genau diese Unterscheidung geht verloren, sobald jemand `?? []` schreibt;
 * deshalb nimmt die Funktion die Quelle roh entgegen und nicht die schon
 * gefaltete Liste.
 *
 * `eintraege` ist die daraus abgeleitete Liste DIESER Karte — auf `/heute`
 * teilen sich Themen und beobachtete Personen dieselbe Quelle, zeigen aber
 * verschiedene Ausschnitte davon.
 *
 * `wirdGeladen` ist bewusst ein PFLICHT-Parameter und hat keinen Vorgabewert.
 * `/heute` fragt den Abo-Dienst nur, wenn jemand angemeldet UND der Dienst
 * konfiguriert ist; sonst bleibt die Quelle für immer `null`. Ein Vorgabewert
 * `true` machte aus dem Ladezustand in genau diesen Fällen einen Dauerzustand
 * — schlimmer als der Leerzustand, den die Funktion beheben soll. Wer sie
 * aufruft, muss also beantworten, ob überhaupt geladen wird.
 */
export type KartenZustand = "laedt" | "leer" | "gefuellt";

export function kartenZustand(
  quelle: readonly unknown[] | null | undefined,
  eintraege: readonly unknown[],
  wirdGeladen: boolean
): KartenZustand {
  if (wirdGeladen && quelle == null) return "laedt";
  if (eintraege.length === 0) return "leer";
  return "gefuellt";
}

/**
 * Werden die Abos geladen? Der `wirdGeladen`-Wert für `kartenZustand`.
 *
 * Solange das Profil noch nicht feststeht, ist `email` die Vorbelegung `null`,
 * nicht „niemand angemeldet". Diese Phase zählt deshalb als Laden: sonst
 * zeigten die Karten erst den mehrzeiligen Leerzustand, dann die einzeilige
 * Ladezeile, dann den echten Stand, und jeder Wechsel schob die Karten
 * darunter (Layout Shift, gemessen 2026-10-01). Erst wenn das Profil ohne
 * Anmeldung geladen ist, steht fest, dass nie geladen wird.
 */
export function abosWerdenGeladen({
  dienstKonfiguriert,
  profilGeladen,
  email,
}: {
  dienstKonfiguriert: boolean;
  profilGeladen: boolean;
  email: string | null | undefined;
}): boolean {
  if (!dienstKonfiguriert) return false;
  return !profilGeladen || Boolean(email);
}

/** Wohin der Titel eines Feed-Eintrags führt. */
export type FeedZiel = {
  href: string;
  /** PDF-Ziele öffnen einen neuen Tab, App-Seiten nicht. */
  neuerTab: boolean;
};

/**
 * Das Klickziel eines Feed-Eintrags.
 *
 * Bis 2026-08-13 führte JEDER Titel auf `/pdf?src=…`, also am Ratsmonitor
 * vorbei ins nackte Dokument — dieselbe Sackgasse, die schon in der
 * Abo-Benachrichtigung gemeldet wurde: Wer auf einen Vorlagentitel klickt,
 * will weiterrecherchieren (Kurzzusammenfassung, Anlagen, Beratungsfolge),
 * nicht nur Seite 1 des PDFs sehen. Also führt der Titel jetzt überall auf die
 * Detailseite der Entität; ins PDF geht es von dort.
 *
 * Maßgeblich ist `quellId`, nicht `id`: Bei einem Sitzungsdokument ist `id` die
 * Dokument-URL, `quellId` dagegen die Sitzungs-Id — nur aus ihr lässt sich der
 * Pfad `/sitzung/<slug>/<source_id>` bilden.
 *
 * Der PDF-Weg bleibt als RÜCKFALL: Ein Alt-Eintrag ohne verwertbare Id (die
 * Id-Form `<slug>:<source_id>` ist erst seit dem Umbau garantiert) hätte sonst
 * gar kein Ziel mehr, und ein toter Titel wäre schlechter als der alte Weg.
 */
export function feedZiel(e: {
  art: FeedEintrag["art"];
  quellId: string;
  pdfUrl: string;
}): FeedZiel | null {
  const pfad =
    e.art === "vorlage" ? vorlagePfad(e.quellId) : sitzungPfad(e.quellId);
  if (pfad) return { href: pfad, neuerTab: false };
  if (e.pdfUrl) return { href: buildPdfHref(e.pdfUrl, "", { newTab: true }), neuerTab: true };
  return null;
}

/** Beschreibung des persönlichen Gebiets für die Zeile über dem Feed. */
export type GebietsUebersicht = {
  /** Kommunen, die dieser Nutzer sieht — alphabetisch. */
  gewaehlt: string[];
  /** Wie viele Kommunen es insgesamt gibt. */
  gesamt: number;
  /** Kurzfassung für die Zeile: „7 von 28 Kommunen". */
  text: string;
  /**
   * Namen, die die Zeile hinter der Zahl nennt. Bei einer Teilauswahl die
   * gewählten; bei voller Auswahl nur die teilweise gewählten (sonst leer).
   * Hinter „alle 24" sähe eine abgeschnittene Liste der ersten drei aus wie
   * eine Auswahl.
   */
  namen: string[];
};

/**
 * Beschreibt das persönliche Gebiet für die Zeile über dem Feed.
 *
 * Es gibt bewusst KEINE zweite Einstellung: dieselbe Auswahl, die der Explorer
 * und die Seite /gebiet führen (`gebiet` im Profil, s. lib/gebiet.ts), trägt
 * auch diese Zeile. Eine zweite, getrennt gepflegte Liste würde sofort
 * auseinanderlaufen.
 *
 * Samtgemeinden lassen sich bis auf die Mitgliedsgemeinde herunterbrechen. Eine
 * teilweise gewählte Samtgemeinde zählt als DABEI (es kommen ja Dokumente von
 * dort), wird aber ausdrücklich als „teilweise" ausgewiesen — sonst stünde in
 * der Zeile eine Kommune, von der man nur einen Teil sieht, ohne dass das
 * irgendwo steht. Sind alle ihre Gemeinden abgewählt, ist sie raus.
 */
export function gebietsUebersicht(
  alleStaedte: string[],
  auswahl: GebietAuswahl,
  mitgliederVon: (top: string) => readonly string[] = () => []
): GebietsUebersicht {
  const gewaehlt: string[] = [];
  const teilweiseNamen: string[] = [];
  for (const s of [...alleStaedte].sort((a, b) => a.localeCompare(b, "de"))) {
    const zustand = kommuneZustandAuswahl(s, mitgliederVon(s), auswahl);
    if (zustand === "aus") continue;
    if (zustand === "teilweise") {
      teilweiseNamen.push(`${s} (teilweise)`);
      gewaehlt.push(`${s} (teilweise)`);
    } else {
      gewaehlt.push(s);
    }
  }
  const gesamt = alleStaedte.length;
  const teilweise = teilweiseNamen.length;
  const zusatz = teilweise > 0 ? `, davon ${teilweise} teilweise` : "";
  // Nicht „Kommunen": Gewählt wird über Städte und Samtgemeinden (24), gezählt
  // werden im Bestand Kommunen (39) — die Samtgemeinde Bersenbrück ist EIN
  // Eintrag dieser Liste, aber sechs Kommunen. Solange beides „Kommunen" hieß,
  // widersprachen sich die Zahlen der App scheinbar (s. lib/gebiet.staedteWort).
  const text =
    gewaehlt.length === gesamt
      ? `alle ${gesamt} ${staedteWort(gesamt)}${zusatz}`
      : `${gewaehlt.length} von ${gesamt} ${staedteWort(gesamt, "dativ")}${zusatz}`;
  const namen = gewaehlt.length === gesamt ? teilweiseNamen : gewaehlt;
  return { gewaehlt, gesamt, text, namen };
}

/**
 * Wie viele Einträge eine Karte der Seitenspalte zeigt, bevor aufgeklappt wird.
 *
 * Die Seitenspalte ist eine Übersicht, keine Liste: Drei Einträge passen neben
 * den Feed, ohne ihn nach unten zu drücken. Wer mehr will, klappt auf; die
 * vollständige Verwaltung steht ohnehin in den eigenen Bereichen
 * (/themen-monitoring, /personen).
 */
export const SEITENSPALTE_DECKEL = 3;

/**
 * Der sichtbare Ausschnitt einer Karten-Liste und die Zahl dahinter.
 *
 * `versteckt` bleibt auch im aufgeklappten Zustand gefüllt — der Knopf muss
 * sagen können, wie viele wieder verschwinden („Weniger anzeigen").
 */
export function ausschnitt<T>(
  liste: T[],
  offen: boolean,
  deckel: number = SEITENSPALTE_DECKEL
): { sichtbar: T[]; versteckt: number } {
  const versteckt = Math.max(0, liste.length - deckel);
  return { sichtbar: offen ? liste : liste.slice(0, deckel), versteckt };
}

/** Eine anstehende Sitzung, wie sie in der Seitenspalte steht. */
export type AnstehendeSitzung = {
  id: string;
  gremium: string;
  kommune: string;
  /** Facetten-Wert der Kommune — Grundlage fürs persönliche Gebiet. */
  stadtFacet: string;
  /** Mitgliedsgemeinde innerhalb einer Samtgemeinde, sonst null. */
  gemeindeFacet: string | null;
  /** ISO-Datum des Sitzungstermins. */
  datum: string;
  /**
   * Anfangszeit als "HH:MM" — oder `null`, wo die Quelle keine hergibt.
   *
   * Sie steht nur an Sitzungen, die über den Kalender-Lauf in den Index kamen
   * (dort liest die Pipeline sie aus dem Kalender-Listing). Eine erfundene
   * Anfangszeit wäre schlimmer als gar keine: nach ihr plant jemand seinen Tag.
   */
  uhrzeit: string | null;
  /**
   * „Tagesordnung liegt vor" / „noch keine Unterlagen".
   *
   * Die Tagesordnung zählt dabei auch, wenn sie nur als TOP-Liste (`tops`)
   * vorliegt und gar kein PDF da ist — s. anstehendeSitzungen.
   */
  unterlagen: string;
  /**
   * Liegt schon irgendeine Unterlage vor?
   *
   * Bedingung des Filters „nur mit Unterlagen" in der Seitenspalte. Bewusst
   * ein eigenes Feld neben dem Satz `unterlagen`: der Satz ist Anzeige und
   * darf umformuliert werden, das Flag ist die Bedingung.
   */
  hatUnterlagen: boolean;
  /**
   * Die Vorschau aus der Einladung (`data/sitzungs-summaries.json`), dieselbe
   * wie unter „Worum es geht" auf der Sitzungsseite. Fehlt, wo es keine gibt.
   */
  vorschau?: string;
  /** Sitzungsort, wo die Quelle einen nennt — für den Kalendereintrag. */
  ort?: string;
  /** 0 = nichtöffentlich, 1 = öffentlich, null = unbekannt (wie im Index). */
  oeffentlich: number | null;
  /**
   * Zahl der Tagesordnungspunkte, für den Kalendereintrag. Bewusst nur die
   * Zahl: die Spalte filtert im Client über ALLE anstehenden Sitzungen, eine
   * TOP-Liste je Zeile ginge an jeden Besucher der Startseite.
   */
  topsAnzahl: number;
  /** ISO-Datum, an dem die Tagesordnung zuletzt nachgesehen wurde. */
  topsStand?: string;
};

// Welche Unterlage ist die aussagekräftigste, wenn mehrere vorliegen? Vor einer
// Sitzung ist die Tagesordnung wertvoller als die Einladung — sie sagt, WORÜBER
// beraten wird. Reihenfolge = absteigende Aussagekraft.
const UNTERLAGEN_RANG = ["tagesordnung", "einladung"] as const;

/**
 * Die nächsten Sitzungstermine, frühester zuerst.
 *
 * `heuteIso` wird hereingereicht (statt hier `new Date()` zu lesen), damit die
 * Auswahl testbar bleibt und die Ansicht die Zeitzone bestimmt. Eine Sitzung am
 * heutigen Tag zählt noch als anstehend — sie findet ja erst statt.
 */
export function anstehendeSitzungen(
  sitzungen: {
    id: string;
    stadt: string | null;
    kommune?: string | null;
    gremium: string | null;
    sitzungsdatum: string | null;
    uhrzeit?: string | null;
    ort?: string | null;
    oeffentlich?: number | null;
    dokumente?: { doktyp: string | null; url?: string | null }[];
    tops?: unknown[];
    tops_stand?: string | null;
  }[],
  heuteIso: string,
  limit = 6,
  /** Sitzungs-Id -> Vorschautext. Optional wie in `baueFeed`. */
  vorschauen?: Record<string, string>
): AnstehendeSitzung[] {
  return sitzungen
    .filter((s) => s.sitzungsdatum && s.sitzungsdatum.slice(0, 10) >= heuteIso)
    .sort((a, b) => (a.sitzungsdatum! < b.sitzungsdatum! ? -1 : 1))
    .slice(0, limit)
    .map((s) => {
      // Gezählt wird nur, was sich auch öffnen lässt: ein Eintrag ohne URL ist
      // im Index eine angekündigte, aber noch nicht veröffentlichte Unterlage.
      const vorhanden = (s.dokumente ?? []).filter((d) => d.url);
      const doktypen = new Set(
        vorhanden.map((d) => (d.doktyp ?? "").toLowerCase())
      );
      // Die TOP-Liste IST die Tagesordnung — nur eben als Liste auf der
      // Sitzungsseite statt als PDF. Sie schlaegt deshalb jedes Dokument:
      // sie sagt, WORUEBER beraten wird, und genau dafuer liest ein
      // Redakteur die Zeile.
      const hatTops = (s.tops ?? []).length > 0;
      const beste = hatTops
        ? "tagesordnung"
        : UNTERLAGEN_RANG.find((r) => doktypen.has(r));
      const zahl = vorhanden.length;
      const vorschau = vorschauen?.[s.id]?.trim();
      return {
        id: s.id,
        gremium: s.gremium || "Sitzung",
        kommune: s.kommune || s.stadt || "",
        stadtFacet: stadtFacet(s),
        gemeindeFacet: memberFacet(s),
        datum: s.sitzungsdatum!.slice(0, 10),
        uhrzeit: s.uhrzeit ?? null,
        unterlagen: beste
          ? `${DOKTYP_LABEL[beste] ?? beste} liegt vor`
          : zahl > 0
            ? "Unterlagen liegen vor"
            : "noch keine Unterlagen",
        hatUnterlagen: hatTops || zahl > 0,
        ...(vorschau ? { vorschau } : {}),
        ...(s.ort ? { ort: s.ort } : {}),
        oeffentlich: s.oeffentlich ?? null,
        topsAnzahl: (s.tops ?? []).length,
        ...(s.tops_stand ? { topsStand: s.tops_stand } : {}),
      };
    });
}

// Stundenformatierer für Europe/Berlin. `hourCycle: "h23"` statt `hour12:false`
// und `en-GB` statt `de-DE`: de-DE hängt ein „ Uhr" an, aus dem ein naives
// Number() ein NaN macht — und mit NaN ist JEDER Vergleich false, die
// Begrüßung fiele damit immer in den letzten Zweig („Guten Abend", auch
// mittags). Genau das ist im ersten Durchlauf passiert.
const STUNDE_BERLIN = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit",
  hourCycle: "h23",
  timeZone: "Europe/Berlin",
});

/** Die Stunde (0–23) in der Zeitzone der Redaktion. */
export function stundeInBerlin(zeitpunkt: Date): number {
  return Number(STUNDE_BERLIN.format(zeitpunkt));
}
