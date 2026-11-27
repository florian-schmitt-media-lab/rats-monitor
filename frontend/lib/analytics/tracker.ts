// Client-Tracker v2 (Modul-Singleton, Stil von breadcrumbs.ts). Sammelt
// Roh-Events in einer Queue und schickt sie best-effort an `/api/nutzung`.
//
// **Was sich gegenüber v1 geändert hat.**
//
// 1. **Offene Welt.** Der Tracker kennt keine Enums mehr. `trackSeite(pfad)`
//    meldet jeden Pfad, `trackFeature(name, detail)` jeden Namen. Was das
//    bedeutet, entscheidet die Registry bei der ANZEIGE, nicht der Client beim
//    Senden — ein neues Feature zählt damit ab dem ersten Deploy.
//
// 2. **Verweildauer als Differenz-Segmente statt als Latch.** v1 schickte die
//    Verweildauer genau einmal, beim ersten Wechsel in den Hintergrund, und
//    liess alles danach unter den Tisch fallen: wer nach der Mittagspause
//    zurückkam, war für die Statistik den ganzen Nachmittag nicht mehr da. Jetzt
//    schliesst jeder Wechsel auf `hidden` ein Segment ab, jedes `visible` öffnet
//    ein neues, und jeder Pfadwechsel schneidet ebenfalls. Jedes Segment trägt
//    genau eine Seite — sonst liesse sich „Verweildauer nur auf
//    Vorlagen-Detailseiten" nie beantworten.
//
// 3. **Rohe Millisekunden.** v1 warf die Dauer clientseitig in vier Buckets. Die
//    Verteilung rechnet jetzt der Rollup; eine Bucketgrenze, die sich als falsch
//    erweist, ist damit nachträglich korrigierbar.
//
// **Akzeptierte Ungenauigkeiten** (gehören wörtlich in `docs/analytics.md`):
// - Zwei nebeneinander gestellte FENSTER zählen doppelt. Zwei Tabs im selben
//   Fenster nicht — die sind nie gleichzeitig sichtbar.
// - Ein zugeklappter Laptop feuert `hidden` nicht zuverlässig; beim Aufwachen
//   entsteht ein Riesen-Segment. Der Client sendet es roh, der Rollup deckelt
//   auf 60 min je Segment.
// - Ein Absturz kostet höchstens das offene Segment plus die ungeflushte Queue
//   (max. ~30 s). Das ist der Preis des Beacon-Modells.
//
// Der Endpunkt-Pfad heisst weiterhin neutral `/api/nutzung`: Adblock-Filter
// blocken Pfade mit „analytics"/„collect"/„track"/„beacon" — diese Wörter dürfen
// im Pfad nicht vorkommen. Dass die App hinter dem Login liegt, ändert daran
// nichts; Filterlisten wirken pfadbasiert, nicht login-basiert.
//
// Testbarkeit: alle Nebenwirkungs-Nähte (Uhr, Transport, Opt-out, Umgebung)
// hängen an einem `seams`-Objekt mit Produktions-Defaults.

import { isOptedOut as realIsOptedOut } from "./opt-out";
import { sendenErlaubt as realSendenErlaubt } from "./umgebung";
import { MAX_EVENTS_PER_BATCH, type NutzungsEvent, type WireBatch } from "./types";

const ENDPOINT = "/api/nutzung";
const FLUSH_BASE_MS = 20_000;
const FLUSH_JITTER_MS = 10_000;

function reportBug(err: unknown): void {
  // Genuine Bugs melden; Transportfehler laufen NICHT hier durch. Dynamischer
  // Import, damit tracker importierbar bleibt, ohne den @/-Alias aufzulösen.
  void import("../error-reporting/reporter")
    .then(({ reportError }) => reportError(err, { action: "usage-tracker" }))
    .catch(() => {});
}

function realSend(batch: WireBatch): void {
  const body = JSON.stringify(batch);
  try {
    if (typeof navigator !== "undefined" && typeof navigator.sendBeacon === "function") {
      const blob = new Blob([body], { type: "application/json" });
      if (navigator.sendBeacon(ENDPOINT, blob)) return;
    }
    // Fallback: keepalive-fetch, damit der Request auch beim Seitenschluss
    // durchgeht. Liefert er den Batch ein zweites Mal aus, überschreibt er
    // dank der Batch-Id sein eigenes Journal-Objekt.
    void fetch(ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      keepalive: true,
    }).catch(() => {
      // Transport-Fehler sind bei Best-Effort-Telemetrie kein Bug -> nie melden.
      // Ein 401 (abgelaufene Session) läuft hier ebenfalls still durch.
    });
  } catch {
    // dito — Transportprobleme bleiben still
  }
}


type Seams = {
  now: () => number;
  send: (batch: WireBatch) => void;
  optedOut: () => boolean;
  sendenErlaubt: () => boolean;
  sichtbar: () => boolean;
  /** Die PostHog-Sitzung, sobald das Browser-Skript läuft (sonst null). */
  sitzung: () => string | null;
};

/** Ist der Tab GERADE sichtbar?
 *
 *  Ausserhalb des Browsers (SSR, Tests ohne DOM) gilt „nicht sichtbar": eine
 *  Uhr, die niemand sieht, darf keine Arbeitszeit erzeugen. */
function realSichtbar(): boolean {
  return typeof document !== "undefined" && document.visibilityState === "visible";
}

const defaultSeams: Seams = {
  now: () => Date.now(),
  send: realSend,
  optedOut: realIsOptedOut,
  sendenErlaubt: realSendenErlaubt,
  sichtbar: realSichtbar,
  sitzung: () => null,
};
let seams: Seams = defaultSeams;

let queue: NutzungsEvent[] = [];
let started = false;

// Segment-Uhr: `sichtbarSeit === null` heisst „läuft nicht" (Tab im
// Hintergrund oder noch nicht gestartet).
let sichtbarSeit: number | null = null;
let aktuellerPfad = "";

function zeitJetzt(): string {
  try {
    return new Date(seams.now()).toISOString();
  } catch {
    return "";
  }
}

function stillDurchreichen(): boolean {
  return seams.optedOut() || !seams.sendenErlaubt();
}

function enqueue(ev: NutzungsEvent): void {
  const sitzung = seams.sitzung();
  if (sitzung) ev.sitzung = sitzung;
  queue.push(ev);
  if (queue.length >= MAX_EVENTS_PER_BATCH) flush();
}

/** Schliesst das laufende Segment ab und reiht es ein (ohne Flush). */
function schliesseSegment(): void {
  if (sichtbarSeit == null || !aktuellerPfad) return;
  const dauerMs = seams.now() - sichtbarSeit;
  sichtbarSeit = null;
  if (dauerMs <= 0) return;
  enqueue({ art: "dauer", zeit: zeitJetzt(), pfad: aktuellerPfad, dauerMs });
}

/**
 * Merkt sich den Pfad und startet die Uhr — aber NUR, wenn der Tab sichtbar ist.
 *
 * Der Sichtbarkeits-Guard ist kein Detail. Ein per Mittelklick im Hintergrund
 * geöffneter Treffer ist die normale Arbeitsweise einer Redakteurin; dort
 * mountet der Tracker sofort. Ohne den Guard liefe die Uhr ab dem Mount, und
 * wird der Tab geschlossen, ohne je sichtbar gewesen zu sein, meldete
 * `pagehide` die gesamte Hintergrund-Lebenszeit als SICHTBARE Zeit. Der Rollup
 * kappt erst über 60 min, 25 Phantom-Minuten kämen also ungekappt durch — und
 * im Journal wäre ein Phantom-Segment von echter Arbeit nicht mehr zu
 * unterscheiden, also auch nicht nachträglich zu reparieren.
 *
 * Kommt der Tab später nach vorn, nimmt `applyVisibility(false)` die Uhr auf.
 */
function starteSegment(pfad: string): void {
  aktuellerPfad = pfad;
  sichtbarSeit = seams.sichtbar() ? seams.now() : null;
}

/** Query abschneiden: der Suchbegriff darf nie über die URL ins nutzerbezogene
 *  Journal geraten (Recherchegeheimnis). Der Server schneidet zusätzlich ab. */
function ohneQuery(pfad: string): string {
  const s = String(pfad ?? "");
  const frage = s.indexOf("?");
  const raute = s.indexOf("#");
  const enden = [frage, raute].filter((i) => i >= 0);
  return enden.length ? s.slice(0, Math.min(...enden)) : s;
}

/**
 * Meldet einen Seitenaufruf. Ruft `UsageTracker` bei JEDEM Pfadwechsel auf —
 * es gibt keine Allowlist mehr, jede Route zählt ab dem ersten Deploy.
 */
export function trackSeite(pfad: string): void {
  try {
    if (stillDurchreichen()) return;
    const sauber = ohneQuery(pfad);
    if (sauber === aktuellerPfad) return; // derselbe Pfad, kein neuer Aufruf
    schliesseSegment();
    enqueue({ art: "seite", zeit: zeitJetzt(), pfad: sauber });
    starteSegment(sauber);
  } catch (err) {
    reportBug(err);
  }
}

/**
 * Meldet eine Nutzer-Aktion.
 *
 * `detail` nimmt NUR IDs und feste Wörter (Dokument-Key, Kommune-Slug,
 * Personen-Id). Freitext und Suchbegriffe gehören ins Protokoll
 * (`lib/protokoll/store.ts`), nie hierher — die Trennung ist Absicht.
 */
export function trackFeature(
  name: string,
  detail?: Record<string, string | number | boolean>,
): void {
  try {
    if (stillDurchreichen()) return;
    const ev: NutzungsEvent = { art: "feature", zeit: zeitJetzt(), name };
    if (detail && Object.keys(detail).length) ev.detail = detail;
    enqueue(ev);
  } catch (err) {
    reportBug(err);
  }
}

/**
 * Das PostHog-Skript meldet seine Sitzung an (`posthog-client.ts`). Ab jetzt
 * trägt jedes Ereignis sie; die noch wartende Queue wird nachgestempelt, denn
 * der erste Seitenaufruf liegt beim Start des Skripts meist noch dort (Flush
 * erst nach 20-30 s).
 */
export function registriereSitzungsquelle(quelle: () => string | null): void {
  try {
    seams = { ...seams, sitzung: quelle };
    const sitzung = quelle();
    if (!sitzung) return;
    for (const ev of queue) if (!ev.sitzung) ev.sitzung = sitzung;
  } catch (err) {
    reportBug(err);
  }
}

function flush(): void {
  try {
    // Belt-and-suspenders: ein Schluss-Flush aus visibilitychange/pagehide
    // läuft, ohne dass je etwas enqueued wurde. Ohne diesen Guard sendete er
    // trotzdem — nach einem Opt-out mitten in der Sitzung.
    if (stillDurchreichen()) {
      queue = [];
      return;
    }
    if (queue.length === 0) return;
    const events = queue;
    queue = [];
    seams.send({ batch: batchId(), erstellt: zeitJetzt(), events });
  } catch (err) {
    reportBug(err);
  }
}

function batchId(): string {
  try {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return crypto.randomUUID();
    }
  } catch {
    // Ältere Browser ohne randomUUID: die Id muss nur je Flush verschieden
    // sein, sie ist ein Idempotenz-Schlüssel und kein Geheimnis.
  }
  return `${seams.now().toString(16)}-${Math.random().toString(16).slice(2, 12)}`;
}

/**
 * Sichtbarkeits-Übergang (rein testbar).
 *
 * `hidden` schliesst das Segment und flusht SOFORT — der Beacon muss raus,
 * bevor der Tab einschläft. `visible` startet die Uhr neu; es gibt keinen Latch
 * mehr, wer zurückkommt, zählt weiter.
 */
function applyVisibility(hidden: boolean): void {
  if (hidden) {
    schliesseSegment();
    flush();
  } else if (aktuellerPfad) {
    // Hier ist die Sichtbarkeit gerade erst eingetreten; die Uhr darf laufen,
    // auch wenn `document.visibilityState` in einer Testumgebung nichts sagt.
    sichtbarSeit = seams.now();
  }
}

function onVisibilityChange(): void {
  try {
    applyVisibility(document.visibilityState === "hidden");
  } catch (err) {
    reportBug(err);
  }
}

/** Einmalige Installation der Timer und Listener (aus `UsageTracker` beim Mount). */
export function initTracker(): () => void {
  if (typeof window === "undefined") return () => {};
  if (started) return () => {};
  started = true;

  if (typeof document !== "undefined") {
    document.addEventListener("visibilitychange", onVisibilityChange);
  }
  const onPageHide = () => {
    schliesseSegment();
    flush();
  };
  window.addEventListener("pagehide", onPageHide);

  const interval = FLUSH_BASE_MS + Math.floor(Math.random() * FLUSH_JITTER_MS);
  const timer = window.setInterval(() => flush(), interval);

  return () => {
    started = false;
    if (typeof document !== "undefined") {
      document.removeEventListener("visibilitychange", onVisibilityChange);
    }
    window.removeEventListener("pagehide", onPageHide);
    window.clearInterval(timer);
  };
}

// --- Test-Nähte (nur für Vitest; kein Produktionscode ruft das) --------------
export const __trackerTestApi = {
  reset(overrides: Partial<Seams> = {}): void {
    queue = [];
    started = false;
    sichtbarSeit = null;
    aktuellerPfad = "";
    seams = { ...defaultSeams, ...overrides };
  },
  setSeams(overrides: Partial<Seams>): void {
    seams = { ...seams, ...overrides };
  },
  applyVisibility,
  starteSegment,
  flush,
  queueSize: (): number => queue.length,
};
