// „In Google Kalender eintragen" für Sitzungen.
//
// **Warum ein Link und keine API.** Der Eintrag entsteht über die Vorlage-URL
// von Google Kalender (`action=TEMPLATE`): Google öffnet den Termin vorausgefüllt
// im Kalender des angemeldeten Kontos, gespeichert wird erst mit dem Klick der
// Redakteurin. Kein OAuth, kein Kalender-Scope, keine Verifizierung der App.
//
// **Eine Regel, drei Speisewege.** Sitzungsseite, Vorlagenseite (anstehende
// Beratung) und die Seitenspalte der Startseite bauen den Eintrag alle über
// dieses Modul: jede Oberfläche liefert eine flache `KalenderEingabe`, der Rest
// (Titel, Dauer, Beschreibung, URL) liegt nur hier.
//
// Rein und mit Vitest getestet; die Komponente ist
// app/components/KalenderEintragLink.tsx.

import { formatDatum } from "./format-date";
import { parseBold } from "./parse-bold";
import { einladungsDokumente, sitzungPfad, sortierteTops } from "./sitzung-detail";
import type { Sitzung, SitzungsTop } from "./sitzungen";
import type { AnstehendeSitzung } from "./heute";
import { buildSitzungenIndex, sitzungsSchluessel, type SitzungenIndex } from "./sitzungs-lookup";
import { vorlagePfad } from "./vorlage-detail";

const DAUER_RAT_MIN = 180;
const DAUER_SONST_MIN = 120;

// "Sitzung des Rates der Stadt Musterstadt" -> "Rates der Stadt Musterstadt",
// "Rat der Stadt Probetal, 4/2026" -> "Rat der Stadt Probetal". Dieselben
// beiden Angleichungen wie in lib/sitzungs-lookup.
const SITZUNG_PREFIX = /^\s*Sitzung\s+(?:des|der)\s+/i;
const SITZUNGSZAEHLER = /,\s*\d+\s*\/\s*\d{2,4}\s*$/;

// Das ERSTE Wort entscheidet: so fallen „Ortsrat", „Ältestenrat",
// „Aufsichtsrat", „Seniorenbeirat" und jeder „…ausschuss" von selbst heraus,
// ohne dass eine Ausschlussliste mitwachsen muss.
const RAT_WOERTER = new Set([
  "rat",
  "rates",
  "gemeinderat",
  "samtgemeinderat",
  "stadtrat",
  "kreistag",
  "kreistages",
  "kreistags",
  // Schleswig-Holstein: dort heißt der Rat Gemeinde- bzw. Stadtvertretung.
  "gemeindevertretung",
  "stadtvertretung",
]);

/**
 * Wie lange ein Termin im Kalender dauert.
 *
 * Die Quellen nennen keine Endzeit, nur den Beginn. Die Dauer ist deshalb eine
 * Schätzung nach dem Gremiumsnamen: Rats- und Kreistagssitzungen 3 Stunden,
 * alles andere (Ausschüsse, Ortsräte, Beiräte) 2 Stunden. Google zeigt die
 * Endzeit vor dem Speichern an, sie lässt sich dort korrigieren.
 */
export function dauerMinuten(gremium: string | null | undefined): number {
  const name = (gremium ?? "").replace(SITZUNG_PREFIX, "").replace(SITZUNGSZAEHLER, "");
  const erstesWort = name.trim().split(/[\s,]+/)[0]?.toLowerCase() ?? "";
  return RAT_WOERTER.has(erstesWort) ? DAUER_RAT_MIN : DAUER_SONST_MIN;
}

export type KalenderTop = { nummer: string | null; betreff: string | null };

/**
 * Was eine Oberfläche über den Termin weiß. Flach und RSC-tauglich: die
 * Vorlagenseite baut sie auf dem Server, die anderen im Client.
 */
export type KalenderEingabe = {
  /** `<slug>:<source_id>` der Sitzung. */
  sitzungId: string;
  gremium: string;
  kommune: string;
  /** "YYYY-MM-DD" */
  datum: string;
  /** "HH:MM" oder null, wo die Quelle keine Anfangszeit nennt. */
  uhrzeit: string | null;
  ort: string | null;
  /** 0 = nichtöffentlich, 1 = öffentlich, null = unbekannt (wie im Index). */
  oeffentlich: number | null;
  /** „Worum es geht" aus der Einladung, mit **fett**. */
  vorschau?: string | null;
  /** Die Tagesordnung in Anzeige-Reihenfolge, wo sie im Payload liegt. */
  tops?: KalenderTop[];
  /** Ersatz für `tops`, wo nur die Zahl mitkommt (Startseite). */
  topsAnzahl?: number | null;
  /** ISO-Datum, an dem die Tagesordnung zuletzt nachgesehen wurde. */
  topsStand?: string | null;
  /** Öffentliche URL des Einladungs-PDFs. */
  einladungUrl?: string | null;
  /** Nur auf der Vorlagenseite: um welche Vorlage es in der Sitzung geht. */
  vorlage?: {
    id: string;
    betreff: string | null;
    vorlagennummer: string | null;
    topNummer: string | null;
  };
};

export type KalenderEintrag = { titel: string; beschreibung: string; url: string };

const ZEITZONE = "Europe/Berlin";
const GOOGLE_VORLAGE = "https://calendar.google.com/calendar/render";

const UHRZEIT = /^(\d{1,2}):(\d{2})$/;

/** Eine brauchbare Anfangszeit? "25:99" ist keine, sie wird nicht geraten. */
function istUhrzeit(uhrzeit: string | null | undefined): boolean {
  const u = UHRZEIT.exec(uhrzeit ?? "");
  return !!u && +u[1] <= 23 && +u[2] <= 59;
}

/** "YYYYMMDD" für einen UTC-Mitternachtszeitpunkt. */
function tagKompakt(d: Date): string {
  return d.toISOString().slice(0, 10).replaceAll("-", "");
}

/**
 * Der `dates`-Wert der Google-URL.
 *
 * Gerechnet wird mit `Date.UTC` nur als Kalender-Arithmetik (Tagesüberlauf),
 * nie als Zeitzonen-Umrechnung: die Zeiten im Index sind Wanduhr-Zeiten in
 * Berlin, und genau so gehen sie ohne `Z` an Google, das sie über `ctz` liest.
 * Ohne (gültige) Uhrzeit wird es ein ganztägiger Termin; das Ende ist dann
 * exklusiv, also der Folgetag.
 */
function zeitraum(datum: string, uhrzeit: string | null, dauerMin: number): string | null {
  const d = /^(\d{4})-(\d{2})-(\d{2})$/.exec(datum.slice(0, 10));
  if (!d) return null;
  const [j, m, t] = [+d[1], +d[2], +d[3]];
  const tag = new Date(Date.UTC(j, m - 1, t));
  if (tag.getUTCMonth() !== m - 1 || tag.getUTCDate() !== t) return null;

  if (!istUhrzeit(uhrzeit)) {
    const folgetag = new Date(Date.UTC(j, m - 1, t + 1));
    return `${tagKompakt(tag)}/${tagKompakt(folgetag)}`;
  }
  const [stunde, minute] = uhrzeit!.split(":").map(Number);
  const start = new Date(Date.UTC(j, m - 1, t, stunde, minute));
  const ende = new Date(start.getTime() + dauerMin * 60_000);
  const zeit = (x: Date) =>
    `${tagKompakt(x)}T${x.toISOString().slice(11, 19).replaceAll(":", "")}`;
  return `${zeit(start)}/${zeit(ende)}`;
}

/**
 * Die Google-URL. Von Hand kodiert statt über `URLSearchParams`: das schreibt
 * Leerzeichen als `+`, und nicht jeder Weg in den Kalender dekodiert das zurück.
 */
function googleUrl(felder: [string, string | null | undefined][]): string {
  const teile = felder
    .filter(([, wert]) => wert)
    .map(([name, wert]) => `${name}=${encodeURIComponent(wert!)}`);
  return `${GOOGLE_VORLAGE}?action=TEMPLATE&${teile.join("&")}`;
}

const MAX_TITEL = 140;
// "Samtgemeinde Bersenbrück" -> "Bersenbrück": der Kern, den ein Gremiumsname nennt,
// wenn er die Kommune überhaupt nennt („Rat der Gemeinde Bad Essen").
const KOMMUNE_ART = /^(?:stadt|gemeinde|samtgemeinde|landkreis|amt)\s+/i;

/** Text auf `max` Zeichen, an einer Wortgrenze gekappt und mit „…" markiert. */
function kappe(text: string, max: number): string {
  if (text.length <= max) return text;
  const schnitt = text.slice(0, max);
  const grenze = schnitt.lastIndexOf(" ");
  return `${(grenze > max / 2 ? schnitt.slice(0, grenze) : schnitt).replace(/[\s,.;:–-]+$/, "")}…`;
}

/**
 * Der Titel im Kalenderraster: Gremium, Kommune (wo der Name sie nicht nennt;
 * „Rat" allein sagt im Kalender nichts), auf der Vorlagenseite die Vorlage
 * samt Tagesordnungspunkt, und „nichtöffentlich", weil davon abhängt, ob man
 * überhaupt hingehen kann.
 */
function kalenderTitel(e: KalenderEingabe): string {
  const gremium = e.gremium.trim() || "Sitzung";
  const kern = e.kommune.trim().replace(KOMMUNE_ART, "").toLowerCase();
  let titel =
    kern && !gremium.toLowerCase().includes(kern) ? `${gremium} (${e.kommune.trim()})` : gremium;
  if (e.vorlage) {
    const was =
      e.vorlage.betreff?.trim() ||
      (e.vorlage.vorlagennummer ? `Vorlage ${e.vorlage.vorlagennummer}` : "Vorlage");
    const top = e.vorlage.topNummer?.trim().replace(/\.$/, "");
    titel = `${titel}: ${was}${top ? ` (TOP ${top})` : ""}`;
  }
  const zusatz = e.oeffentlich === 0 ? ", nichtöffentlich" : "";
  return kappe(titel, MAX_TITEL - zusatz.length) + zusatz;
}

const MAX_VORSCHAU = 700;
const MAX_TOP_ZEILE = 120;
const MAX_URL = 6000;

const punkte = (n: number) => `${n} ${n === 1 ? "Punkt" : "Punkte"}`;

/**
 * Die Beschreibung des Termins, als schlichter Text mit Zeilenumbrüchen
 * (Google macht aus den Adressen selbst Links).
 *
 * Oben steht, was die Planung ändert (nichtöffentlich, Uhrzeit unbekannt),
 * dann die Wege in den Ratsmonitor, dann der Inhalt. Die Tagesordnung ist eine
 * Momentaufnahme: der Stand steht dabei, die aktuelle Fassung hinter dem Link.
 * `maxTops` begrenzt die Liste; was fehlt, wird gezählt statt verschwiegen.
 */
function kalenderBeschreibung(
  e: KalenderEingabe,
  sitzungUrl: string,
  vorlageUrl: string | null,
  maxTops: number
): string {
  const kopf: string[] = [];
  if (e.oeffentlich === 0) kopf.push("Nichtöffentliche Sitzung.");
  if (!istUhrzeit(e.uhrzeit)) kopf.push("Uhrzeit noch nicht bekannt, deshalb ganztägig eingetragen.");

  const bloecke: string[][] = [kopf];
  if (e.vorlage && vorlageUrl) {
    const vnr = e.vorlage.vorlagennummer ? ` ${e.vorlage.vorlagennummer}` : "";
    const betreff = e.vorlage.betreff?.trim();
    bloecke.push([`Vorlage${vnr}${betreff ? `: ${betreff}` : ""}`, vorlageUrl]);
  }
  bloecke.push([`Sitzung im Ratsmonitor: ${sitzungUrl}`]);

  const vorschau = e.vorschau
    ? parseBold(e.vorschau).map((seg) => seg.text).join("").replace(/\s+/g, " ").trim()
    : "";
  if (vorschau) bloecke.push(["Worum es geht:", kappe(vorschau, MAX_VORSCHAU)]);

  const stand = e.topsStand ? `, Stand ${formatDatum(e.topsStand)}` : "";
  if (e.tops && e.tops.length > 0) {
    const zeilen = e.tops.slice(0, maxTops).map((t) => {
      const betreff = kappe(t.betreff?.trim() || "(ohne Betreff)", MAX_TOP_ZEILE);
      return t.nummer?.trim() ? `${t.nummer.trim()} ${betreff}` : betreff;
    });
    const weitere = e.tops.length - zeilen.length;
    if (weitere > 0) {
      const rest = weitere === 1 ? "1 weiterer Punkt" : `${weitere} weitere Punkte`;
      zeilen.push(`… und ${rest}, vollständig im Ratsmonitor`);
    }
    bloecke.push([`Tagesordnung${stand}:`, ...zeilen]);
  } else if (e.topsAnzahl && e.topsAnzahl > 0) {
    bloecke.push([`Tagesordnung: ${punkte(e.topsAnzahl)}${stand}, vollständig im Ratsmonitor`]);
  }

  if (e.einladungUrl) bloecke.push([`Einladung (PDF): ${e.einladungUrl}`]);
  if (istUhrzeit(e.uhrzeit)) {
    bloecke.push(["Ende geschätzt: die Quelle nennt nur den Beginn."]);
  }
  return bloecke
    .filter((b) => b.length > 0)
    .map((b) => b.join("\n"))
    .join("\n\n");
}

/**
 * Der Kalendereintrag zu einer Eingabe, oder null ohne gültiges Datum.
 *
 * `basisUrl` ist die Adresse des Ratsmonitors (im Browser `location.origin`),
 * `authuser` die Mailadresse des angemeldeten Kontos: damit landet der Termin
 * im Redaktionskalender, auch wenn im Browser daneben ein privates
 * Google-Konto angemeldet ist.
 */
export function baueKalenderEintrag(
  e: KalenderEingabe,
  opts: { basisUrl: string; authuser?: string | null }
): KalenderEintrag | null {
  const dates = zeitraum(e.datum, e.uhrzeit, dauerMinuten(e.gremium));
  const pfad = sitzungPfad(e.sitzungId);
  if (!dates || !pfad) return null;
  const basis = opts.basisUrl.replace(/\/+$/, "");
  const vorlagenPfad = e.vorlage ? vorlagePfad(e.vorlage.id) : null;
  const titel = kalenderTitel(e);

  // Die Tagesordnung wird so lange gekürzt, bis die ganze URL passt. Gemessen
  // wird die KODIERTE URL: ein Umlaut kostet dort sechs Zeichen, ein reines
  // Zeichenbudget auf den Text läge daneben.
  let maxTops = e.tops?.length ?? 0;
  for (;;) {
    const beschreibung = kalenderBeschreibung(
      e,
      `${basis}${pfad}`,
      vorlagenPfad ? `${basis}${vorlagenPfad}` : null,
      maxTops
    );
    const url = googleUrl([
      ["text", titel],
      ["dates", dates],
      ["ctz", ZEITZONE],
      ["location", e.ort],
      ["details", beschreibung],
      ["authuser", opts.authuser],
    ]);
    if (url.length <= MAX_URL || maxTops === 0) return { titel, beschreibung, url };
    maxTops--;
  }
}

/** Findet die Sitzung heute oder später statt? `heuteIso` in Berliner Zeit. */
export function istAnstehend(datum: string | null | undefined, heuteIso: string): boolean {
  return !!datum && datum.slice(0, 10) >= heuteIso;
}

/** Die Eingabe aus einem Eintrag von `sitzungen.json` (Sitzungs- und Vorlagenseite). */
export function eingabeAusSitzung(s: Sitzung, vorschau: string | null | undefined): KalenderEingabe | null {
  if (!s.sitzungsdatum) return null;
  return {
    sitzungId: s.id,
    gremium: s.gremium || "Sitzung",
    kommune: s.kommune || s.stadt || "",
    datum: s.sitzungsdatum.slice(0, 10),
    uhrzeit: s.uhrzeit ?? null,
    ort: s.ort ?? null,
    oeffentlich: s.oeffentlich,
    vorschau: vorschau ?? null,
    tops: sortierteTops(s.tops).map((t) => ({ nummer: t.nummer, betreff: t.betreff })),
    topsStand: s.tops_stand ?? null,
    einladungUrl: einladungsDokumente(s.dokumente)[0]?.url ?? null,
  };
}

/**
 * Die Eingabe aus einer Zeile der Startseite. Dort liegt nur die ZAHL der
 * Tagesordnungspunkte im Payload: die Spalte filtert im Client über alle
 * anstehenden Sitzungen, eine TOP-Liste je Zeile ginge an jeden Besucher.
 */
export function eingabeAusAnstehender(s: AnstehendeSitzung): KalenderEingabe {
  return {
    sitzungId: s.id,
    gremium: s.gremium,
    kommune: s.kommune,
    datum: s.datum,
    uhrzeit: s.uhrzeit,
    ort: s.ort ?? null,
    oeffentlich: s.oeffentlich,
    vorschau: s.vorschau ?? null,
    topsAnzahl: s.topsAnzahl,
    topsStand: s.topsStand ?? null,
  };
}

/**
 * Unter welcher Nummer die Vorlage auf der Tagesordnung steht, oder null.
 * Steht sie unter zwei verschiedenen (öffentlicher und nichtöffentlicher
 * Teil), wäre jede Wahl geraten.
 */
function topNummerFuer(tops: readonly SitzungsTop[] | undefined, vorlageId: string): string | null {
  const nummern = new Set(
    (tops ?? []).filter((t) => t.vorlage_id === vorlageId).map((t) => t.nummer?.trim() || null)
  );
  if (nummern.size !== 1) return null;
  return [...nummern][0];
}

/**
 * Die Kalendertermine der anstehenden Beratungen EINER Vorlage, als Objekt
 * unter dem Schlüssel von `sitzungsSchluessel` (daran findet die Beratungszeile
 * ihren Termin).
 *
 * Läuft auf dem Server: an den Client geht nur, was diese Vorlage braucht.
 * Anders als der Link auf die Sitzungsseite (`buildSitzungsLookup`) zählt hier
 * JEDE bekannte Sitzung, nicht nur die mit erfasster Tagesordnung: für den
 * Kalender reichen Tag und Gremium, und der Link im Eintrag führt auf die
 * Sitzungsseite, die es für jede Sitzung gibt. Die Regel „bei Mehrdeutigkeit
 * kein Treffer" gilt genauso.
 */
export function kalenderTermineFuerVorlage(args: {
  sitzungen: readonly Sitzung[];
  vorlage: KalenderVorlage;
  vorschauen: Record<string, string>;
  heuteIso: string;
}): Record<string, KalenderEingabe> {
  return kalenderTermineAusIndex({
    index: buildSitzungenIndex(args.sitzungen),
    vorlage: args.vorlage,
    vorschauen: args.vorschauen,
    heuteIso: args.heuteIso,
  });
}

type KalenderVorlage = {
  id: string;
  slug: string;
  betreff: string | null;
  vorlagennummer: string | null;
  beratungen?: readonly { gremium: string | null; sitzungsdatum: string | null }[] | null;
};

/**
 * Dasselbe über einen fertigen Index (lib/sitzungs-lookup.buildSitzungenIndex):
 * der Explorer baut ihn einmal und fragt je Karte nur deren Stationen ab, statt
 * für jede der bis zu 400 Karten alle Sitzungen zu durchlaufen. Ohne
 * `vorschauen` bleibt die Vorschau leer (im Explorer liegt sie nicht vor).
 */
export function kalenderTermineAusIndex(args: {
  index: SitzungenIndex;
  vorlage: KalenderVorlage;
  vorschauen?: Record<string, string>;
  heuteIso: string;
}): Record<string, KalenderEingabe> {
  const { vorlage, heuteIso } = args;
  const out: Record<string, KalenderEingabe> = {};
  for (const b of vorlage.beratungen ?? []) {
    const key = istAnstehend(b.sitzungsdatum, heuteIso)
      ? sitzungsSchluessel(vorlage.slug, b.gremium, b.sitzungsdatum)
      : null;
    const s = key ? args.index.get(key) : undefined;
    const e = s ? eingabeAusSitzung(s, args.vorschauen?.[s.id]) : null;
    if (!key || !s || !e) continue;
    out[key] = {
      ...e,
      vorlage: {
        id: vorlage.id,
        betreff: vorlage.betreff,
        vorlagennummer: vorlage.vorlagennummer,
        topNummer: topNummerFuer(s.tops, vorlage.id),
      },
    };
  }
  return out;
}
