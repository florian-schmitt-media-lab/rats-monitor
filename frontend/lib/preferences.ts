// Reine, testbare Nutzer-Einstellungen für die personalisierte Ansicht: das
// SCHEMA des gespeicherten Profils und das Härten des (unsicheren) GCS-Inhalts.
//
// Die REGELN des persönlichen Gebiets liegen seit dem Wechsel von der Ausblend-
// auf die Auswahl-Liste (2026-08) in `lib/gebiet.ts`. Hier steht nur noch, was
// gespeichert wird und wie es geparst wird — plus das `gemeinde:`-Präfix, das
// beide Seiten gemeinsam benutzen.
//
// Bewusst DOM-/Env-frei. Storage-I/O = lib/preferences-store.ts.

import { istGebietKey, type GebietKey } from "./regionen";
import { istThemePref } from "./darstellung";
import type { ThemePref } from "./theme";
import { istTextgroesse, type Textgroesse } from "./textgroesse";
import { istGebietAnsicht, type GebietAnsicht } from "./gebiet-ansicht";

export type UserPreferences = {
  /**
   * ALTFELD, wird nur noch GELESEN (für die einmalige Migration nach `gebiet`).
   * Es bleibt im gespeicherten Profil stehen, damit ein Rollback auf den Stand vor
   * der Gebiets-Umstellung ein intaktes Alt-Profil vorfindet.
   */
  hiddenStaedte: string[];
  /**
   * Das persönliche Gebiet als AUSWAHL-Liste. `null` = nie gewählt = alle
   * Kommunen; `[]` = bewusst alles abgewählt. Die Regeln dazu liegen in
   * `lib/gebiet.ts`.
   */
  gebiet: string[] | null;
  /**
   * Die Top-Facetten, die es beim letzten Speichern gab. Grundlage des
   * Nachrück-Hinweises („Neu erfasst: … ins Gebiet aufnehmen?").
   */
  gebietKommunenStand: string[];
  /**
   * Das GEBIET im Sinne des Umschalters (Osnabrück / Schleswig-Holstein /
   * Emsland) — nicht zu verwechseln mit `gebiet`, der Kommunen-Auswahl
   * INNERHALB dieses Gebiets.
   *
   * `null` heißt „noch nie beantwortet" und ist genau die Bedingung für die
   * einmalige Frage „In welchem Gebiet arbeitest du?". Bis zur Antwort gilt
   * `STANDARD_GEBIET`. Ein stiller Rückfall auf „osnabrueck" schon beim Parsen
   * wäre falsch: dann bekäme niemand die Frage jemals zu sehen.
   */
  region: GebietKey | null;
  /**
   * Die Ansicht (lib/darstellung): Farbschema und Textgröße. `null` heißt
   * „nie gewählt" — NICHT „auto"/„normal". Nur so darf ein leeres Konto beim
   * ersten Login die Wahl übernehmen, die dieses Gerät schon kennt, statt sie
   * still mit dem Standard zu überschreiben.
   */
  theme: ThemePref | null;
  textgroesse: Textgroesse | null;
  /**
   * Die Seitenspalte auf Heute (lib/heute-spalte): Reihenfolge der Kästen und
   * welche ausgeblendet sind. `null` heißt „nie angepasst"; „Standard
   * wiederherstellen" schreibt den Standard ausdrücklich. Hier stehen bewusst
   * nur bereinigte Listen, die Kasten-Ids prüft erst der Client
   * (`normalisiereSpalte`): ein Server, der sie hier schon aussiebte, löschte
   * nach einem Rollback still die Wahl, die eine neuere Fassung gespeichert hat.
   */
  heuteSpalte: { reihenfolge: string[]; ausgeblendet: string[]; offen?: string } | null;
  /**
   * Die Kacheln der Mandatsträger-Seite (lib/mandatstraeger-kacheln):
   * Reihenfolge, Ausgeblendetes und die zuletzt gewählte Kachel. `null` heißt
   * „nie angepasst"; wie bei `heuteSpalte` prüft erst der Client die Ids.
   */
  mandSeite: { reihenfolge: string[]; ausgeblendet: string[]; kachel: string | null } | null;
  /** „Zuletzt angesehen" auf der Mandatsträger-Seite, neueste zuerst. */
  mandZuletzt: ZuletztEintrag[];
  /** Gespeicherte Filter der Mandatsträger-Seite („Eigene Ansichten"). */
  mandAnsichten: EigeneAnsicht[];
  /**
   * Die zuletzt gewählte Kachel unter /abos (lib/abos-uebersicht `AboArt`).
   * Wer über die Navigation ohne `?art=` kommt, landet dort. `null` heißt
   * „nie gewählt"; die Art prüft erst der Client (`startArt`).
   */
  aboArt: string | null;
  /**
   * Die zuletzt gewählte Ansicht im Fenster „Mein Gebiet" (lib/gebiet-ansicht).
   * `null` heißt „nie gewählt", das Fenster startet dann mit der Liste.
   */
  gebietAnsicht: GebietAnsicht | null;
};

export type ZuletztEintrag = { id: string; am: string };
export type EigeneAnsicht = { id: string; name: string; query: string; erstellt: string };

export const MAX_ZULETZT = 12;
export const MAX_ANSICHTEN = 20;

export const EMPTY_PREFERENCES: UserPreferences = {
  hiddenStaedte: [],
  gebiet: null,
  gebietKommunenStand: [],
  region: null,
  theme: null,
  textgroesse: null,
  heuteSpalte: null,
  mandSeite: null,
  mandZuletzt: [],
  mandAnsichten: [],
  aboArt: null,
  gebietAnsicht: null,
};

// Obergrenze gegen aufgeblähte Payloads — es gibt nur eine Handvoll Kommunen.
const MAX_HIDDEN = 100;

/** Bereinigt eine beliebige Eingabe zu einer sauberen String-Liste. */
function sanitizeStringList(input: unknown): string[] {
  if (!Array.isArray(input)) return [];
  const out: string[] = [];
  const seen = new Set<string>();
  for (const item of input) {
    if (typeof item !== "string") continue;
    const trimmed = item.trim();
    if (!trimmed || seen.has(trimmed)) continue;
    seen.add(trimmed);
    out.push(trimmed);
    if (out.length >= MAX_HIDDEN) break;
  }
  return out;
}

/**
 * Parst das (nicht vertrauenswürdige) gespeicherte JSON zu gültigen Prefs.
 * Alles Unerwartete fällt auf die leeren Prefs bzw. leere Listen zurück.
 */
export function parsePreferences(raw: unknown): UserPreferences {
  if (!raw || typeof raw !== "object") return EMPTY_PREFERENCES;
  const obj = raw as Record<string, unknown>;
  // Ein gespeichertes Gebiet, das es nicht (mehr) gibt,
  // nimmt seine Kommunen-Auswahl mit: sie gehört zu dieser Landkarte und
  // zählte im Standard-Gebiet als „bewusst alles abgewählt", die App stünde
  // leer da. Ohne beides gilt „nie gewählt" im Standard-Gebiet.
  const gebietEntfernt =
    typeof obj.region === "string" && obj.region !== "" && !istGebietKey(obj.region);
  return {
    hiddenStaedte: sanitizeStringList(obj.hiddenStaedte),
    // Nur ein echtes Array wird zur Auswahl. Alles andere (fehlt, null, Müll)
    // heißt „nie gewählt" — die leere AUSWAHL bleibt davon unterscheidbar.
    gebiet: Array.isArray(obj.gebiet) && !gebietEntfernt ? sanitizeStringList(obj.gebiet) : null,
    gebietKommunenStand: sanitizeStringList(obj.gebietKommunenStand),
    // Nur ein BEKANNTER Schlüssel zählt als Antwort. Ein Tippfehler im
    // gespeicherten Profil darf die App nicht auf ein Gebiet stellen, das es
    // nicht gibt — dann stünde die Oberfläche leer da.
    region: istGebietKey(obj.region) ? obj.region : null,
    theme: istThemePref(obj.theme) ? obj.theme : null,
    textgroesse: istTextgroesse(obj.textgroesse) ? obj.textgroesse : null,
    heuteSpalte: parseHeuteSpalte(obj.heuteSpalte),
    mandSeite: parseMandSeite(obj.mandSeite),
    mandZuletzt: parseZuletzt(obj.mandZuletzt),
    mandAnsichten: parseAnsichten(obj.mandAnsichten),
    aboArt: kurzerText(obj.aboArt, 40),
    gebietAnsicht: istGebietAnsicht(obj.gebietAnsicht) ? obj.gebietAnsicht : null,
  };
}

function parseMandSeite(raw: unknown): UserPreferences["mandSeite"] {
  const basis = parseListen(raw);
  if (!basis) return null;
  const kachel = (raw as Record<string, unknown>).kachel;
  return { ...basis, kachel: typeof kachel === "string" && kachel.trim() ? kachel.trim() : null };
}

const kurzerText = (v: unknown, max: number): string | null =>
  typeof v === "string" && v.trim() && v.length <= max ? v.trim() : null;

function parseZuletzt(raw: unknown): ZuletztEintrag[] {
  if (!Array.isArray(raw)) return [];
  const out: ZuletztEintrag[] = [];
  for (const x of raw) {
    if (!x || typeof x !== "object") continue;
    const { id, am } = x as Record<string, unknown>;
    // Dieselbe Form wie lib/personen.isValidPersonId (dort ohne Import-Zyklus).
    if (typeof id !== "string" || !/^p-[0-9a-f]{6,}$/.test(id)) continue;
    if (typeof am !== "string" || Number.isNaN(Date.parse(am))) continue;
    if (out.some((e) => e.id === id)) continue;
    out.push({ id, am });
    if (out.length >= MAX_ZULETZT) break;
  }
  return out;
}

function parseAnsichten(raw: unknown): EigeneAnsicht[] {
  if (!Array.isArray(raw)) return [];
  const out: EigeneAnsicht[] = [];
  for (const x of raw) {
    if (!x || typeof x !== "object") continue;
    const o = x as Record<string, unknown>;
    const id = kurzerText(o.id, 40);
    const name = kurzerText(o.name, 120);
    const query = kurzerText(o.query, 1000);
    const erstellt = kurzerText(o.erstellt, 40);
    if (!id || !name || !query || !erstellt || out.some((e) => e.id === id)) continue;
    out.push({ id, name, query, erstellt });
    if (out.length >= MAX_ANSICHTEN) break;
  }
  return out;
}

/** Reihenfolge und Ausgeblendetes, gemeinsam für Heute-Spalte und Mandatsträger-Kacheln. */
function parseListen(raw: unknown): { reihenfolge: string[]; ausgeblendet: string[] } | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;
  if (!Array.isArray(obj.reihenfolge)) return null;
  return {
    reihenfolge: sanitizeStringList(obj.reihenfolge),
    ausgeblendet: sanitizeStringList(obj.ausgeblendet),
  };
}

/**
 * Wie `parseListen`, dazu der offene Kasten des Akkordeons. Ohne diese Zeile
 * siebte der Server `offen` bei jedem Speichern still aus.
 */
function parseHeuteSpalte(raw: unknown): UserPreferences["heuteSpalte"] {
  const basis = parseListen(raw);
  if (!basis) return null;
  const offen = kurzerText((raw as Record<string, unknown>).offen, 40);
  return offen ? { ...basis, offen } : basis;
}

/**
 * Was beim Speichern aus Bestand und Request wird (lib/preferences-store).
 * `gesendet` sind die Schlüssel, die der Request tatsächlich enthielt: Der
 * Client schickt nur die Feldgruppe, die sich geändert hat (Gebiet ODER
 * Ansicht). Ein Feld, das nicht im Request stand, behält seinen Bestand. Sonst
 * überschriebe eine Textgrößen-Wahl — vor dem Laden des Profils oder in einem
 * seit Stunden offenen Tab — die Kommunen-Auswahl mit einem veralteten Stand.
 *
 * - `hiddenStaedte` kommt IMMER aus dem Bestand. Das Feld ist seit der
 *   Gebiets-Umstellung (2026-08) nur noch Migrationsquelle und bleibt stehen,
 *   damit ein Rollback ein intaktes Alt-Profil vorfindet.
 * - `gebiet`/`gebietKommunenStand` kommen aus dem Request, wenn sie dort
 *   stehen — `gebiet: null` ist dann ein echter Wert („nie gewählt", etwa nach
 *   einem Gebietswechsel).
 * - `region`, `theme`, `textgroesse` und `heuteSpalte` wandern nur von „nie
 *   gewählt" zu einem Wert oder von Wert zu Wert, nie zurück auf `null`: auch
 *   ein mitgeschicktes `null` lässt den Bestand stehen.
 *
 * Zwei Geräte, die DASSELBE Feld ändern: der letzte Schreiber gewinnt (kein
 * CAS, wie bisher).
 */
export function mergePreferences(
  bestand: UserPreferences,
  neu: UserPreferences,
  gesendet: readonly string[],
): UserPreferences {
  const hat = (k: keyof UserPreferences) => gesendet.includes(k);
  return {
    hiddenStaedte: bestand.hiddenStaedte,
    gebiet: hat("gebiet") ? neu.gebiet : bestand.gebiet,
    gebietKommunenStand: hat("gebietKommunenStand")
      ? neu.gebietKommunenStand
      : bestand.gebietKommunenStand,
    region: neu.region ?? bestand.region,
    theme: neu.theme ?? bestand.theme,
    textgroesse: neu.textgroesse ?? bestand.textgroesse,
    heuteSpalte: neu.heuteSpalte ?? bestand.heuteSpalte,
    mandSeite: neu.mandSeite ?? bestand.mandSeite,
    // Listen: ein gesendetes `[]` ist ein Wert (alles gelöscht), ein
    // fehlendes Feld lässt den Bestand stehen.
    // „Zuletzt angesehen" wird vereinigt statt ersetzt: ein seit Stunden
    // offener Tab, der ein Dossier öffnet, kennt die Einträge der anderen
    // Geräte nicht und löschte sie sonst. Je Person gilt die jüngere Zeit.
    mandZuletzt: hat("mandZuletzt") ? vereinigeZuletzt(neu.mandZuletzt, bestand.mandZuletzt) : bestand.mandZuletzt,
    mandAnsichten: hat("mandAnsichten") ? neu.mandAnsichten : bestand.mandAnsichten,
    aboArt: neu.aboArt ?? bestand.aboArt,
    gebietAnsicht: neu.gebietAnsicht ?? bestand.gebietAnsicht,
  };
}

function vereinigeZuletzt(a: ZuletztEintrag[], b: ZuletztEintrag[]): ZuletztEintrag[] {
  const je = new Map<string, ZuletztEintrag>();
  for (const e of [...a, ...b]) {
    const bisher = je.get(e.id);
    if (!bisher || Date.parse(e.am) > Date.parse(bisher.am)) je.set(e.id, e);
  }
  return [...je.values()].sort((x, y) => Date.parse(y.am) - Date.parse(x.am)).slice(0, MAX_ZULETZT);
}

/**
 * Präfix für ausgeblendete MITGLIEDSGEMEINDEN einer Samtgemeinde.
 *
 * Warum überhaupt ein Präfix: Die Samtgemeinde-Ebene trägt in den Daten
 * denselben Namen wie die Samtgemeinde als Ganzes — „Samtgemeinde Lindental" ist
 * sowohl die Top-Facette (alle Dokumente der SG samt Mitgliedsgemeinden) als
 * auch eine ihrer Mitglieds-Facetten (nur die Dokumente der SG-Verwaltung).
 * In einem gemeinsamen Namensraum wäre beides nicht auseinanderzuhalten: Wer
 * die Verwaltungs-Dokumente ausblendet, verlöre die ganze Samtgemeinde.
 *
 * Der Doppelpunkt kann in keinem Kommunennamen vorkommen, das Präfix also auch
 * nicht versehentlich mit einer echten Facette kollidieren. Alte gespeicherte
 * Auswahlen (nur Top-Facetten) bleiben unverändert gültig.
 */
export const GEMEINDE_PRAEFIX = "gemeinde:";

/** Speicher-Schlüssel für eine ausgeblendete Mitgliedsgemeinde. */
export function gemeindeSchluessel(gemeinde: string): string {
  return `${GEMEINDE_PRAEFIX}${gemeinde}`;
}

/** Anzeigezustand einer Kommune in der Gebiets-Auswahl. */
export type KommuneZustand = "an" | "aus" | "teilweise";
