// Regeln der Ladezeit-Messung (reine Logik, ohne DOM, getestet). Verschickt
// wird in `ladezeit.ts`; hier steht, was als Messung zählt und wie sie heißt.
import { SEITEN_REGISTRY } from "./registry";

function ohneQuery(pfad: string): string {
  const ende = pfad.search(/[?#]/);
  return ende >= 0 ? pfad.slice(0, ende) : pfad;
}

/** Seiten-Vorlage eines Pfads (`/vorlage/melle/1` → `vorlage`). Ohne Vorlage
 *  zerfiele der Breakdown in PostHog in eine Zeile je Dokument. */
export function routeVon(pathname: string): string {
  const pfad = ohneQuery(pathname);
  if (pfad === "/" || pfad === "") return "heute";
  const segment = pfad.split("/")[1] ?? "";
  return segment in SEITEN_REGISTRY && segment !== "unbekannt" ? segment : "andere";
}

export type KlickTasten = {
  button: number; metaKey: boolean; ctrlKey: boolean; shiftKey: boolean; altKey: boolean;
};
export type KlickLink = { href: string; target: string; download: boolean };

/** Zielpfad eines Klicks, der einen Seitenwechsel im Router auslöst, sonst
 *  null. Was in einem neuen Tab aufgeht (Mittelklick, Modifier, `_blank`),
 *  läuft dort als `dokument`; ein Sprung auf derselben Seite ändert den Pfad
 *  nicht, die Messung bliebe offen. */
export function klickZiel(
  tasten: KlickTasten, link: KlickLink, origin: string, aktuellerPfad: string,
): string | null {
  if (tasten.button !== 0 || tasten.metaKey || tasten.ctrlKey || tasten.shiftKey || tasten.altKey) {
    return null;
  }
  if (link.download || (link.target && link.target !== "_self")) return null;
  let url: URL;
  try {
    url = new URL(link.href, origin);
  } catch {
    return null; // kaputtes href: kein Seitenwechsel, den man messen könnte
  }
  if (url.origin !== origin) return null;
  if (url.pathname.startsWith("/api/")) return null;
  if (url.pathname === ohneQuery(aktuellerPfad)) return null;
  return url.pathname;
}

/** Über zwei Minuten war der Tab eingeschlafen oder der Laptop zu: keine
 *  Ladezeit mehr, die jedes p90 verzöge. */
export const MAX_DAUER_MS = 120_000;

export function gueltigeDauer(ms: number): number | null {
  if (!Number.isFinite(ms) || ms < 0 || ms > MAX_DAUER_MS) return null;
  return Math.round(ms);
}

/** Wie lange eine Anfrage auf das Laden der Such-DB gewartet hat, in ms.
 *  Der Such-Dienst gibt ihn per CORS frei (search_service.py). */
export const SUCH_WARTEZEIT_HEADER = "X-Such-Db-Wartezeit-Ms";

/** Ab dieser Wartezeit auf die Such-DB hat die Anfrage den Kaltstart
 *  getroffen (warm liegt die Wartezeit bei 0). */
const KALT_AB_MS = 500;

export type SucheLage = { lage: "kalt" | "warm" | "unbekannt"; db_wartezeit_ms?: number };

/** Kalt/warm aus dem Header `X-Such-Db-Wartezeit-Ms` des Such-Dienstes. Eine
 *  Schwelle auf die gemessene Dauer wäre zirkulär: die Messung soll ja gerade
 *  zeigen, wo die Kaltstart-Dauer liegt. */
export function sucheLage(header: string | null): SucheLage {
  if (header == null || !/^\d+$/.test(header.trim())) return { lage: "unbekannt" };
  const ms = Number(header.trim());
  return { lage: ms >= KALT_AB_MS ? "kalt" : "warm", db_wartezeit_ms: ms };
}

/** Der Server stempelt die Erzeugungszeit beim Rendern des Layouts, die
 *  Antwort kommt erst nach dem Rendern an: eine kalte Detailseite braucht bis
 *  ~8 s. Bis 20 s Abstand gilt die Seite als für diesen Aufruf gerechnet. Ein
 *  anderer Nutzer, der dieselbe Seite Sekunden vorher neu erzeugen ließ, fällt
 *  dabei unter „frisch", bei der Redaktion ein seltener Fall. */
const FRISCH_BIS_MS = 20_000;
/** Erzeugt deutlich NACH der Ankunft heißt: die Uhr des Rechners geht falsch. */
const UHR_TOLERANZ_MS = 10_000;

export type NavigationsMesswerte = {
  responseStart: number; domContentLoadedEventEnd: number; loadEventEnd: number;
  transferSize: number; type: string;
};

export type DokumentProps = {
  dauer_ms: number; dom_bereit_ms?: number; geladen_ms?: number; groesse_kb: number;
  navigation: string; cache: "frisch" | "cache" | "unbekannt";
};

/** Messwerte des vollen Seitenaufrufs. `dauer_ms` ist die Zeit bis zum ersten
 *  Byte (TTFB); `cache` sagt, ob der Server die Seite für diesen Aufruf
 *  gerechnet hat (`frisch`) oder sie schon fertig vorlag (`cache`). Den
 *  CDN-Status sieht der Browser nicht, deshalb der Umweg über den
 *  Erzeugungs-Stempel im HTML (`<meta name="rm-erzeugt">`). */
export function dokumentMesswerte(
  nav: NavigationsMesswerte, erzeugtIso: string | null, zeitUrsprung: number,
): DokumentProps {
  const props: DokumentProps = {
    dauer_ms: Math.round(nav.responseStart),
    groesse_kb: Math.round(nav.transferSize / 1024),
    navigation: nav.type,
    cache: "unbekannt",
  };
  if (nav.domContentLoadedEventEnd > 0) props.dom_bereit_ms = Math.round(nav.domContentLoadedEventEnd);
  if (nav.loadEventEnd > 0) props.geladen_ms = Math.round(nav.loadEventEnd);
  const erzeugt = erzeugtIso ? Date.parse(erzeugtIso) : Number.NaN;
  if (Number.isFinite(erzeugt)) {
    const alter = zeitUrsprung + nav.responseStart - erzeugt;
    if (alter >= -UHR_TOLERANZ_MS) props.cache = alter <= FRISCH_BIS_MS ? "frisch" : "cache";
  }
  return props;
}

export type RessourcenEintrag = { name: string; startTime: number; duration: number };

/** Dauer des RSC-Abrufs (`?_rsc=`) eines Seitenwechsels nach `zielPfad`: der
 *  Server-Anteil am Klick. Fehlt der Eintrag (Resource-Timing-Puffer voll,
 *  Client-Cache), bleibt das Feld leer statt geschätzt. */
export function rscDauer(eintraege: RessourcenEintrag[], abZeit: number, zielPfad: string): number | null {
  for (let i = eintraege.length - 1; i >= 0; i--) {
    const e = eintraege[i];
    if (e.startTime < abZeit || !e.name.includes("_rsc=")) continue;
    const pfad = e.name.replace(/^[a-z]+:\/\/[^/]+/i, "").split(/[?#]/)[0];
    if (pfad === zielPfad) return Math.round(e.duration);
  }
  return null;
}

/** Commit des laufenden Deploys, gekürzt: macht Vorher/Nachher je Deploy
 *  in PostHog filterbar. */
export function deployKurz(sha: string | undefined): string | undefined {
  return sha ? sha.slice(0, 7) : undefined;
}

/** Zeitmarken des PdfViewers (ms, `performance.now()`), in Ablauf-Reihenfolge. */
export type PdfMarken = { start: number; pdfjs: number; dokument: number; seiten: number; gerendert: number };

/** Woraus die Zeit bis zur ersten PDF-Seite besteht: pdf.js samt Modul laden
 *  (`pdfjs_ms`), Dokument öffnen bis zur Seitenzahl, inkl. Worker-Start und
 *  erster Bytes (`dokument_ms`), alle Seiten vermessen für die Platzhalter
 *  (`seiten_ms`), erste Seite zeichnen (`render_ms`). `geladen_prozent` ist der
 *  Anteil der Datei, der beim ersten Render schon im Worker lag. pdf.js 6
 *  streamt die Datei auch bei Range-Support vollständig weiter; der Wert
 *  sagt also nur, ob die erste Seite vor dem Ende des Downloads stand, nicht
 *  ob Range-Requests liefen. Ohne Längenangabe des Servers bleiben Größe und
 *  Anteil leer. */
export function pdfEtappen(
  m: PdfMarken,
  info: { seiten: number; fortschritt: { loaded: number; total: number } | null; workerNeu: boolean },
): Record<string, string | number> {
  const props: Record<string, string | number> = { seiten: info.seiten, worker: info.workerNeu ? "neu" : "warm" };
  const etappen: [string, number, number][] = [
    ["pdfjs_ms", m.start, m.pdfjs], ["dokument_ms", m.pdfjs, m.dokument],
    ["seiten_ms", m.dokument, m.seiten], ["render_ms", m.seiten, m.gerendert],
  ];
  for (const [name, von, bis] of etappen) {
    const d = gueltigeDauer(bis - von);
    if (d != null) props[name] = d;
  }
  const { loaded = 0, total = 0 } = info.fortschritt ?? {};
  if (total > 0) {
    props.pdf_kb = Math.round(total / 1024);
    props.geladen_prozent = Math.min(100, Math.max(0, Math.round((loaded / total) * 100)));
  }
  return props;
}
