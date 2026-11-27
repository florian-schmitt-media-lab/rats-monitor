// Das Storyalarm-Abo (`typ: "storyalarm"`): Typ, Normalisierung und die Sätze
// des Abo-Dialogs und der /abos-Kachel. Vertrag: docs/storyalarm.md § Abo,
// Entwurf: Variante 6, Bildschirme 4 und 4b (mockups/src/storyalarm/variante-6.html).
//
// Was ein Abo liefert (Fälligkeit, neue Funde, Abdeckung), entscheidet der
// Abo-Dienst bzw. der Zustell-Lauf in Python (`abo_storyalarm.py`). Hier steht
// nur, wie es heißt und was der Dialog schickt. Die Abdeckung (welches Gebiet
// schon Funde hat) kommt aus dem erzeugten Katalog (lib/storyalarm `ABDECKUNG`),
// nie aus einer zweiten Liste; Tests geben ihre eigene als Parameter mit.
//
// Rein, ohne I/O.

import { ABDECKUNG, KATEGORIEN, abgedeckteGebiete, kategorieName, type Abdeckung, type Kategorie } from "./storyalarm";
import { GEBIETE, GEBIETS_LABEL, istGebietKey, type GebietKey } from "./regionen";

export type StoryalarmTakt = { art: "sofort" } | { art: "woche"; wochentag: number; stunde: number };

export type StoryalarmAboDaten = {
  gebiete: GebietKey[];
  kategorien: Kategorie[];
  nurStark: boolean;
  takt: StoryalarmTakt;
  /** ISO-Zeit der letzten Mail, `null` vor der ersten. */
  letzteZustellung: string | null;
};

/** Was der Dialog bearbeitet (ohne Betriebsfelder). */
export type StoryalarmDialogStand = Omit<StoryalarmAboDaten, "letzteZustellung">;

export const STUNDE_MIN = 6;
export const STUNDE_MAX = 20;
export const STUNDE_STANDARD = 8;
export const WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"];

// ------------------------------------------------------------ Normalisierung

function alsTakt(raw: unknown): StoryalarmTakt {
  const t = (raw ?? {}) as Record<string, unknown>;
  if (t.art === "woche") {
    const tag = t.wochentag;
    const stunde = t.stunde;
    if (
      Number.isInteger(tag) &&
      (tag as number) >= 1 &&
      (tag as number) <= 7 &&
      Number.isInteger(stunde) &&
      (stunde as number) >= STUNDE_MIN &&
      (stunde as number) <= STUNDE_MAX
    ) {
      return { art: "woche", wochentag: tag as number, stunde: stunde as number };
    }
  }
  return { art: "sofort" };
}

/** Die Felder eines Storyalarm-Abos aus der Antwort des Dienstes, defensiv. */
export function normalisiereStoryalarmDaten(raw: unknown): StoryalarmAboDaten {
  const a = (raw ?? {}) as Record<string, unknown>;
  const gebiete = Array.isArray(a.gebiete) ? a.gebiete.filter(istGebietKey) : [];
  const kats = Array.isArray(a.kategorien)
    ? a.kategorien.filter((k): k is Kategorie => (KATEGORIEN as unknown[]).includes(k))
    : [];
  const z = (a.zustellung ?? {}) as Record<string, unknown>;
  return {
    gebiete: [...new Set(gebiete)],
    kategorien: kats.length ? KATEGORIEN.filter((k) => kats.includes(k)) : [...KATEGORIEN],
    nurStark: a.nur_stark === true,
    takt: alsTakt(a.takt),
    letzteZustellung: typeof z.letzte_zustellung === "string" ? z.letzte_zustellung : null,
  };
}

// ------------------------------------------------------------------ Gebiete

/** Läuft der Storyalarm in diesem Gebiet schon (`ABDECKUNG` im Katalog)? */
export function gebietVerfuegbar(g: GebietKey, abdeckung: Abdeckung = ABDECKUNG): boolean {
  return (abdeckung[g] ?? []).length > 0;
}

export function fehlendeGebiete(gebiete: readonly GebietKey[], abdeckung: Abdeckung = ABDECKUNG): GebietKey[] {
  return gebiete.filter((g) => !gebietVerfuegbar(g, abdeckung));
}

/** Name eines Gebiets im Satz. */
export function gebietSatzName(g: GebietKey): string {
  return GEBIETS_LABEL[g];
}

/** Die Zeile unter einem Gebiet in der Auswahl. */
export function gebietZusatz(g: GebietKey, aktuell: GebietKey | null, abdeckung: Abdeckung = ABDECKUNG): string {
  const teile = [];
  if (g === aktuell) teile.push("dein aktuelles Gebiet");
  if (!gebietVerfuegbar(g, abdeckung)) teile.push("noch nicht verfügbar, du bekommst Funde, sobald es dort startet");
  return teile.join(" · ");
}

/** Alle Gebiete für die Auswahl, das aktuelle zuerst. */
export function gebieteFuerAuswahl(aktuell: GebietKey | null): GebietKey[] {
  return aktuell ? [aktuell, ...GEBIETE.filter((g) => g !== aktuell)] : [...GEBIETE];
}

export type GiltSatz = { teile: { name: string; zusatz: string }[]; nachsatz: string };

/** „Gilt für: Emsland, dein aktuelles Gebiet." als Bausteine (das Gebiet fett). */
export function giltSatz(
  gebiete: readonly GebietKey[],
  aktuell: GebietKey | null,
  abdeckung: Abdeckung = ABDECKUNG,
): GiltSatz {
  const teile = gebiete.map((g) => {
    const zus = [];
    if (g === aktuell) zus.push("dein aktuelles Gebiet");
    if (!gebietVerfuegbar(g, abdeckung)) zus.push("noch nicht verfügbar");
    return { name: gebietSatzName(g), zusatz: zus.join(", ") };
  });
  const keinesDa = gebiete.length > 0 && !gebiete.some((g) => gebietVerfuegbar(g, abdeckung));
  return { teile, nachsatz: keinesDa ? "Du bekommst Funde, sobald es dort startet." : "" };
}

/** „a", „a und b", „a, b und c". */
export function und(teile: readonly string[], wort = "und"): string {
  if (teile.length < 2) return teile[0] ?? "";
  return `${teile.slice(0, -1).join(", ")} ${wort} ${teile[teile.length - 1]}`;
}

export function wunschCheckText(fehlende: readonly GebietKey[]): string {
  return `Informiere mich, wenn es für ${und(fehlende.map(gebietSatzName))} startet`;
}

// ------------------------------------------------------------------- Sätze

/** „sofort" oder „montags, 8 Uhr" (Knopf-Etikett, Kachel). */
export function taktSatz(takt: StoryalarmTakt): string {
  if (takt.art === "sofort") return "sofort";
  return `${WOCHENTAGE[takt.wochentag - 1].toLowerCase()}s, ${takt.stunde} Uhr`;
}

export const TAKT_HILFE = {
  sofort: "Morgens gegen 7 Uhr nach dem Nachtlauf, nur an Tagen mit neuen Funden.",
  woche: "Eine Mail mit allen neuen Funden seit der letzten. Ohne neue Funde kommt keine Mail.",
} as const;

export const NUR_STARK_HILFE =
  "Ohne den Schalter kommen auch mittlere Funde: Sie tragen, aber ein Beleg ist nur zitiert oder ein Teil offen.";

export const VORAB_SATZ = "Morgens eine Mail, wenn der Nachtlauf neue Funde hat.";

export const FEHLER_MIN_GEBIET = "Mindestens ein Gebiet bleibt gewählt.";
export const FEHLER_MIN_KATEGORIE = "Mindestens eine Kategorie bleibt an, sonst käme nie eine Mail.";
export const FEHLER_WUNSCH =
  "Das Abo ist gespeichert, der Wunsch für dein Gebiet aber nicht. Versuch es über die Leiste oben noch einmal.";

/** „Per Mail: alle Kategorien · nur starke Funde · Emsland". */
export function aboSatz(d: Pick<StoryalarmAboDaten, "gebiete" | "kategorien" | "nurStark">): string {
  const kats = KATEGORIEN.filter((k) => d.kategorien.includes(k));
  const teile = [kats.length === KATEGORIEN.length ? "alle Kategorien" : und(kats.map(kategorieName), "sowie")];
  if (d.nurStark) teile.push("nur starke Funde");
  teile.push(und(d.gebiete.map(gebietSatzName)));
  return `Per Mail: ${teile.join(" · ")}`;
}

/**
 * Die Quittung nach „Abo anlegen". Der Wunsch steht nur drin, wenn er
 * angekommen ist; ein gescheiterter Wunsch meldet sich getrennt
 * (`FEHLER_WUNSCH`), denn das Abo selbst ist ja da.
 */
export function anlegeQuittung(
  gebiete: readonly GebietKey[],
  opts: { wunsch: "ok" | "fehler" | null; vorschlag: string },
  abdeckung: Abdeckung = ABDECKUNG,
): string {
  const fehlt = fehlendeGebiete(gebiete, abdeckung).map(gebietSatzName);
  let satz = gebiete.some((g) => gebietVerfuegbar(g, abdeckung))
    ? "Abonniert. Die erste Mail kommt am nächsten Morgen, an dem der Nachtlauf etwas findet."
    : `Abo vorgemerkt. Die erste Mail kommt, sobald der Storyalarm für ${und(fehlt)} startet.`;
  if (opts.wunsch === "ok" && fehlt.length) satz += ` Wunsch gespeichert: Wir melden uns, wenn es für ${und(fehlt)} losgeht.`;
  const vorschlag = opts.vorschlag.trim();
  if (opts.wunsch === "ok" && vorschlag) satz += ` Dein Vorschlag „${vorschlag}“ ist angekommen.`;
  return satz;
}

// --------------------------------------------------------------- Nutzlasten

/** Ohne aktuelles Gebiet gilt ein neues Abo dem ersten abgedeckten. */
export function dialogStandNeu(aktuell: GebietKey | null, abdeckung: Abdeckung = ABDECKUNG): StoryalarmDialogStand {
  return {
    gebiete: [aktuell ?? abgedeckteGebiete(abdeckung)[0] ?? GEBIETE[0]],
    kategorien: [...KATEGORIEN],
    nurStark: false,
    takt: { art: "sofort" },
  };
}

export function dialogStandAusAbo(d: StoryalarmAboDaten): StoryalarmDialogStand {
  return { gebiete: [...d.gebiete], kategorien: [...d.kategorien], nurStark: d.nurStark, takt: d.takt };
}

/** Body für `POST /abo-storyalarm` bzw. `POST /abo/<id>/storyalarm`. */
export function storyalarmNutzlast(s: StoryalarmDialogStand) {
  return { gebiete: [...s.gebiete], kategorien: [...s.kategorien], nur_stark: s.nurStark, takt: s.takt };
}

/**
 * Body für `POST /api/kommune-wunsch`: Häkchen „Informiere mich" und/oder ein
 * Vorschlag. `null`, wenn es nichts zu melden gibt. Die Gebietsliste trägt den
 * Wunsch (`quelle: "storyalarm"`), `text` ist nur der Vorschlag und darf leer
 * sein (lib/kommune-wunsch `parseKommuneWunschBody`).
 */
export function wunschNutzlast(
  fehlende: readonly GebietKey[],
  opts: { benachrichtigen: boolean; vorschlag: string },
): {
  quelle: "storyalarm";
  gebiete: GebietKey[];
  gebiet: string;
  benachrichtigen: boolean;
  text: string;
} | null {
  const vorschlag = opts.vorschlag.trim();
  if (!opts.benachrichtigen && !vorschlag) return null;
  return {
    quelle: "storyalarm",
    gebiete: [...fehlende],
    gebiet: "Storyalarm",
    benachrichtigen: opts.benachrichtigen,
    text: vorschlag,
  };
}
