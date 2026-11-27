// Ladezeiten echter Nutzer nach PostHog (Modul-Singleton, Stil von tracker.ts).
//
// **Wozu.** Die Laborwerte aus `.claude/skills/kaltstart-messen` sind
// Einzelmessungen auf einer gezielt kalten Instanz. Ob eine Änderung bei der
// Redaktion ankommt (Redaktions-WLAN, VPN, wie oft trifft sie eine kalte
// Instanz), zeigt nur p75/p90 der echten Aufrufe, je Weg und je Deploy.
//
// **Ein Ereignis `ladezeit`, der Weg steht in `art`.** In PostHog ist dann ein
// Insight „p75 von `dauer_ms`, Breakdown `art`" eine Kurve je Weg, und ein
// neuer Weg braucht keinen neuen Insight. Web Vitals (LCP, INP, CLS, FCP)
// schickt posthog-js selbst als `$web_vitals` (`posthog-config.ts`).
//
// **Nur PostHog, nicht das Journal.** Ladezeiten sind Betriebsdaten, keine
// Nutzung: im Journal stünden sie auf /statistik als unbekanntes Ereignis, und
// der nächtliche Export schickte sie ein zweites Mal zu PostHog.
//
// **`art: "suche"` zählt keine Suchen.** Sie feuert je Anfrage, auch bei
// „Mehr laden" und beim Weitertippen; die Zahl der Suchen zählt allein der
// Such-Dienst. Der Suchbegriff geht nie mit.
//
// Vor dem Start von PostHog (asynchron nach `/api/auth/me`) puffert das Modul
// bis zu 50 Messungen mit ihrem Zeitstempel. Startet PostHog nie (nicht
// angemeldet, Opt-out, Ausschlussliste), bleiben sie im Speicher und gehen mit
// dem Tab unter.
import { sendenErlaubt as realSendenErlaubt } from "./umgebung";
import {
  deployKurz, dokumentMesswerte, gueltigeDauer, klickZiel, routeVon, rscDauer, sucheLage,
  type KlickLink, type KlickTasten, type NavigationsMesswerte, type RessourcenEintrag,
} from "./ladezeit-regeln";

export type LadezeitArt =
  | "dokument" | "seitenwechsel" | "suche" | "suche_wecken" | "explorer_liste" | "pdf_erste_seite"
  | "anlagen" | "gebiet_modal" | "gebiet_vorladen";
export type LadezeitProps = Record<string, string | number | boolean>;

type PosthogZiel = {
  capture(name: string, props: LadezeitProps, o?: { timestamp?: Date }): void;
  register(props: LadezeitProps): void;
};

const EREIGNIS = "ladezeit";
const PUFFER_MAX = 50;

function reportBug(err: unknown): void {
  void import("../error-reporting/reporter")
    .then(({ reportError }) => reportError(err, { action: "ladezeit" }))
    .catch((e) => console.warn("ladezeit: Fehler-Melder nicht ladbar", e));
}

function realNetz(): string | undefined {
  const conn = (navigator as unknown as { connection?: { effectiveType?: string } }).connection;
  return conn?.effectiveType || undefined;
}

type Seams = {
  now: () => number;
  epoch: () => number;
  sichtbar: () => boolean;
  sendenErlaubt: () => boolean;
  pfad: () => string;
  deploy: () => string | undefined;
  netz: () => string | undefined;
  origin: () => string;
  ressourcen: () => RessourcenEintrag[];
  navigation: () => NavigationsMesswerte | null;
  /** Erzeugungszeit des HTML (`<meta name="rm-erzeugt">` im Wurzel-Layout). */
  erzeugt: () => string | null;
  zeitUrsprung: () => number;
  /** Der Weckruf des Vorlade-Skripts (`lib/vorladen.ts`), falls es lief. */
  vorladeWecken: () => VorladeWecken | null;
};

type VorladeWecken = { t0: number; t1?: number; ok?: boolean; wartezeit?: string | null; p: Promise<unknown> };

const defaultSeams: Seams = {
  now: () => performance.now(),
  epoch: () => Date.now(),
  sichtbar: () => typeof document !== "undefined" && document.visibilityState === "visible",
  sendenErlaubt: realSendenErlaubt,
  pfad: () => (typeof window === "undefined" ? "" : window.location.pathname),
  deploy: () => deployKurz(process.env.NEXT_PUBLIC_VERCEL_GIT_COMMIT_SHA),
  netz: () => (typeof navigator === "undefined" ? undefined : realNetz()),
  origin: () => (typeof window === "undefined" ? "" : window.location.origin),
  ressourcen: () => performance.getEntriesByType("resource"),
  navigation: () =>
    (performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming | undefined) ?? null,
  erzeugt: () => document.querySelector('meta[name="rm-erzeugt"]')?.getAttribute("content") ?? null,
  zeitUrsprung: () => performance.timeOrigin,
  vorladeWecken: () =>
    (window as unknown as { __suchWecken?: VorladeWecken }).__suchWecken ?? null,
};
let seams: Seams = defaultSeams;

let ziel: PosthogZiel | null = null;
let puffer: { props: LadezeitProps; timestamp: Date }[] = [];

function sende(props: LadezeitProps): void {
  const timestamp = new Date(seams.epoch());
  if (ziel) {
    ziel.capture(EREIGNIS, props, { timestamp });
    return;
  }
  puffer.push({ props, timestamp });
  if (puffer.length > PUFFER_MAX) puffer.shift();
}

/** Meldet eine fertig gemessene Dauer. Wirft nie. */
export function meldeLadezeit(art: LadezeitArt, dauerMs: number, props: LadezeitProps = {}): void {
  try {
    if (!seams.sendenErlaubt()) return;
    const dauer = gueltigeDauer(dauerMs);
    if (dauer == null) return;
    const pfad = seams.pfad();
    const alle: LadezeitProps = {
      art, dauer_ms: dauer, ...props, route: routeVon(pfad),
      // Ohne Query: posthog-js hängt sonst `$current_url` samt `?q=<Begriff>` an.
      $current_url: seams.origin() + pfad,
    };
    const deploy = seams.deploy();
    if (deploy) alle.deploy = deploy;
    const netz = seams.netz();
    if (netz) alle.netz = netz;
    sende(alle);
  } catch (err) {
    reportBug(err);
  }
}

type Offen = { t0: number; props: LadezeitProps };
const offen = new Map<string, Offen>();
const schluesselVon = (art: LadezeitArt, schluessel: string) => `${art}\u0000${schluessel}`;

/** Startet eine Messung, deren Ende woanders liegt (Aufklappen in der
 *  Knopfleiste, erste Seite im PDF-Viewer). Ein neuer Start mit demselben
 *  Schlüssel ersetzt den alten. Im Hintergrund-Tab startet nichts: dort
 *  drosselt der Browser Timer und Rendern. */
export function starteMessung(art: LadezeitArt, schluessel: string, props: LadezeitProps = {}): void {
  try {
    if (!seams.sendenErlaubt() || !seams.sichtbar()) return;
    offen.set(schluesselVon(art, schluessel), { t0: seams.now(), props });
  } catch (err) {
    reportBug(err);
  }
}

/** Beendet eine Messung und meldet sie. `false` heißt: es lief keine
 *  (nie gestartet, schon gemeldet, verworfen). */
export function beendeMessung(art: LadezeitArt, schluessel: string, props: LadezeitProps = {}): boolean {
  try {
    const k = schluesselVon(art, schluessel);
    const m = offen.get(k);
    if (!m) return false;
    offen.delete(k);
    meldeLadezeit(art, seams.now() - m.t0, { ...m.props, ...props });
    return true;
  } catch (err) {
    reportBug(err);
    return false;
  }
}

export function verwirfMessung(art: LadezeitArt, schluessel: string): void {
  offen.delete(schluesselVon(art, schluessel));
}

/** Geht der Tab in den Hintergrund, sagt keine laufende Messung mehr etwas
 *  über die Ladezeit. */
function aufSichtbarkeit(sichtbar: boolean): void {
  if (sichtbar) return;
  offen.clear();
  offenerKlick = null;
  jeVerborgen = true;
  hintergrundWechsel++;
}

// --- Seitenwechsel im Router -------------------------------------------------
// Start ist der Klick (Listener in der Capture-Phase am `document`, deckt jeden
// Link der App ohne Eingriff in die Karten), Ende der Pfadwechsel, den
// `LadezeitTracker` nach dem Commit der neuen Seite meldet. Zurück, Vor und
// Direktaufrufe haben keinen Klick und bleiben ungemessen. Zwei Grenzen:
// `/explorer` hat eine `loading.tsx`, der Wechsel endet dort beim Platzhalter
// (den Rest misst `explorer_liste`); ein Personen-Link aus dem Explorer öffnet
// das abgefangene Modal (`@modal/(.)person`) und zählt doch als `ziel: person`.

let offenerKlick: { ziel: string; t0: number; quelle: string } | null = null;
let aktuellerPfad: string | null = null;
let ersteSeite = true;
/** War der Tab seit dem Seitenaufruf je im Hintergrund? Dann sagt die Zeit
 *  seit Navigationsbeginn nichts mehr (`seitDokumentStart`). */
let jeVerborgen = false;

function aufKlick(tasten: KlickTasten, link: KlickLink): void {
  if (!seams.sendenErlaubt() || !seams.sichtbar()) return;
  const von = aktuellerPfad ?? seams.pfad();
  const ziel = klickZiel(tasten, link, seams.origin(), von);
  if (ziel) offenerKlick = { ziel, t0: seams.now(), quelle: routeVon(von) };
}

/** Jeder Pfadwechsel (`LadezeitTracker`): schließt eine Klick-Messung ab und
 *  gibt allen weiteren PostHog-Ereignissen die Seiten-Vorlage mit. */
export function meldePfadwechsel(pathname: string): void {
  try {
    const klick = offenerKlick;
    offenerKlick = null;
    if (klick && klick.ziel === pathname) {
      const props: LadezeitProps = { quelle: klick.quelle, ziel: routeVon(pathname) };
      const rsc = rscDauer(seams.ressourcen(), klick.t0, pathname);
      if (rsc != null) props.rsc_ms = rsc;
      meldeLadezeit("seitenwechsel", seams.now() - klick.t0, props);
    }
    if (aktuellerPfad != null && aktuellerPfad !== pathname) ersteSeite = false;
    aktuellerPfad = pathname;
    ziel?.register({ route: routeVon(pathname) });
  } catch (err) {
    reportBug(err);
  }
}

/** Zeit seit Navigationsbeginn, solange der Nutzer noch auf der zuerst
 *  aufgerufenen Seite steht, sonst null. Für Wege, deren Start der
 *  Seitenaufruf selbst ist (die PDF-Seite `/pdf`). */
export function seitDokumentStart(): number | null {
  return ersteSeite && !jeVerborgen ? seams.now() : null;
}

/** Der volle Seitenaufruf: TTFB, Etappen, frisch gerechnet oder aus dem
 *  Cache. Auch im Hintergrund-Tab, dort mit `sichtbar: false`: TTFB hängt am
 *  Netz und am Server, nicht am Rendern. */
function messeDokument(): void {
  try {
    const nav = seams.navigation();
    if (!nav) return;
    const { dauer_ms, ...props } = dokumentMesswerte(nav, seams.erzeugt(), seams.zeitUrsprung());
    meldeLadezeit("dokument", dauer_ms, { ...props, sichtbar: seams.sichtbar() });
  } catch (err) {
    reportBug(err);
  }
}

let installiert = false;

/** Einmalige Installation (aus `LadezeitTracker` beim Mount). */
export function initLadezeit(): () => void {
  if (typeof window === "undefined" || installiert) return () => {};
  installiert = true;

  const onClick = (e: MouseEvent) => {
    try {
      const a = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!a) return;
      aufKlick(e, { href: a.href, target: a.target, download: a.hasAttribute("download") });
    } catch (err) {
      reportBug(err);
    }
  };
  const onVisibility = () => aufSichtbarkeit(document.visibilityState === "visible");
  // `loadEventEnd` steht erst nach dem load-Handler fest, daher ein Takt später.
  const nachLoad = () => window.setTimeout(messeDokument, 0);

  if (document.visibilityState !== "visible") jeVerborgen = true;
  document.addEventListener("click", onClick, true);
  document.addEventListener("visibilitychange", onVisibility);
  void meldeVorladeWecken();
  if (document.readyState === "complete") nachLoad();
  else window.addEventListener("load", nachLoad, { once: true });

  return () => {
    installiert = false;
    document.removeEventListener("click", onClick, true);
    document.removeEventListener("visibilitychange", onVisibility);
    window.removeEventListener("load", nachLoad);
  };
}

// --- Stoppuhr ------------------------------------------------------------------
// Für Wege, die Start und Ende an derselben Stelle haben (Suche, Anlagen,
// Explorer-Liste, Gebiet-Fenster). Wie `starteMessung` zählt nur, was ganz im
// sichtbaren Tab lief: jeder Wechsel in den Hintergrund erhöht einen Zähler,
// und eine Uhr, die einen Wechsel erlebt hat, meldet nichts.

let hintergrundWechsel = 0;

export type Stoppuhr = { t0: number; wechsel: number; sichtbar: boolean };

export function stoppuhr(): Stoppuhr {
  try {
    return { t0: seams.now(), wechsel: hintergrundWechsel, sichtbar: seams.sichtbar() };
  } catch (err) {
    reportBug(err);
    return { t0: 0, wechsel: -1, sichtbar: false };
  }
}

export function meldeGestoppt(art: LadezeitArt, uhr: Stoppuhr, props: LadezeitProps = {}): void {
  try {
    if (!uhr.sichtbar || uhr.wechsel !== hintergrundWechsel) return;
    meldeLadezeit(art, seams.now() - uhr.t0, props);
  } catch (err) {
    reportBug(err);
  }
}

/** Der erste Weckruf an den Such-Dienst läuft im Vorlade-Skript, noch vor
 *  React, und trifft den kalten Dienst am häufigsten. Netzgebunden wie
 *  `dokument`, deshalb auch im Hintergrund-Tab gemeldet. */
async function meldeVorladeWecken(): Promise<void> {
  try {
    const w = seams.vorladeWecken();
    if (!w) return;
    await w.p;
    if (w.t1 == null) return;
    const lage = w.ok ? sucheLage(w.wartezeit ?? null) : { lage: "unbekannt" as const };
    meldeLadezeit("suche_wecken", w.t1 - w.t0, {
      ...lage, ergebnis: w.ok ? "ok" : "fehler", weg: "vorladen",
    });
  } catch (err) {
    reportBug(err);
  }
}

/** PostHog läuft (`posthog-client.ts`, `loaded`): Puffer nachliefern. */
export function verbindePosthog(ph: PosthogZiel): void {
  try {
    ziel = ph;
    // Als Super-Property tragen auch `$web_vitals` und Autocapture den Deploy:
    // sonst ginge Vorher/Nachher dort nur nach Datum.
    const deploy = seams.deploy();
    ph.register({ route: routeVon(aktuellerPfad ?? seams.pfad()), ...(deploy ? { deploy } : {}) });
    const alt = puffer;
    puffer = [];
    for (const e of alt) ph.capture(EREIGNIS, e.props, { timestamp: e.timestamp });
  } catch (err) {
    reportBug(err);
  }
}

/** Abmelden (`beendePosthog`): ab jetzt wieder nur puffern. */
export function trennePosthog(): void {
  ziel = null;
}

// --- Test-Nähte (nur für Vitest; kein Produktionscode ruft das) --------------
export const __ladezeitTestApi = {
  reset(overrides: Partial<Seams> = {}): void {
    ziel = null;
    puffer = [];
    offen.clear();
    offenerKlick = null;
    aktuellerPfad = null;
    ersteSeite = true;
    jeVerborgen = false;
    hintergrundWechsel = 0;
    seams = { ...defaultSeams, ...overrides };
  },
  sichtbarkeit: aufSichtbarkeit,
  klick: aufKlick,
  messeDokument,
  meldeVorladeWecken,
  puffer: (): number => puffer.length,
};
