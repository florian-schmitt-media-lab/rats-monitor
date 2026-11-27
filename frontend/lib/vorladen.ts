// Den Explorer-Bestand vorladen, sobald die Startseite oder der Explorer
// AUFGERUFEN wird — nicht erst, wenn das JavaScript fertig hydratisiert ist.
//
// ── Das Problem
//
// Seit 2026-09-23 holt der Explorer seinen Bestand im Browser aus
// `/api/explorer-aktuell/[gebiet]/[teil]` (lib/explorer-teile.ts). Der Lader
// (lib/explorer-aktuell-laden.ts) startet aber erst nach der Hydration —
// gemessen am 2026-08-25 lag die auf der Produktion bei ~1,4 s nach dem
// Aufruf. Diese Zeit liegt die Leitung brach.
//
// ── Die Loesung: Uebergabe statt Browser-Cache
//
// Ein Inline-Skript im Wurzel-Layout startet die Downloads schon beim
// HTML-Parsen, mit niedriger Prioritaet (das App-Bundle geht vor), und legt
// die laufenden Abrufe am `window` ab. Der Lader nimmt sie dort ab
// (`nimmVorgeladen`), jeden genau einmal, und laedt selbst nur, was fehlt
// oder gescheitert ist.
//
// Bewusst NICHT ueber den Browser-Cache: dessen Frist fuer vorgerenderte
// Antworten setzt auf Vercel die Plattform (`max-age=0`), nicht
// `next.config.ts` — der Lader luede alles ein zweites Mal, still. Und eine
// Browser-Frist liesse eine eben neu erzeugte Zusammenfassung nach einem
// Reload fuenf Minuten lang wieder verschwinden. Die frühere Fassung (bis
// 2026-09-23) waermte den RSC-Prefetch von `/explorer` vor, mit nachgebautem
// Next-Cache-Buster; die Seite traegt heute keine Daten mehr.
//
// Preis: wer die Startseite oeffnet und nie den Explorer, haelt den Bestand
// bis zum naechsten vollen Seitenaufruf im Speicher. Ein Abruf, der aelter
// ist als die Frist, wird verworfen statt verwendet.
//
// ── Fehler
//
// Vor der Hydration gibt es kein `reportError`. Der Fehler wartet deshalb als
// `window.__vorladenFehler`; sobald die App-Schale gemountet ist, meldet sie
// ihn und stellt `window.__vorladenMelde` bereit, das spaetere Fehler direkt
// meldet (die Downloads enden meist erst nach dem Mount).

import { AKTUELL_TEILE } from "./explorer-teile";
import { GEBIETE, STANDARD_GEBIET, type GebietKey } from "./regionen";
import { REGION_STORAGE_KEY } from "./region-spiegel";
import { SEARCH_URL } from "./search-url";
import { SUCH_WARTEZEIT_HEADER } from "./analytics/ladezeit-regeln";

/** Wo vorgeladen wird: beim Oeffnen der App und beim direkten Aufruf des Explorers. */
export const VORLADE_QUELLEN = ["/", "/explorer"];

/** Die Adressen, die der Lader fuer dieses Gebiet abruft (lib/explorer-aktuell-laden.ts). */
export function vorladeAdressen(gebiet: GebietKey): string[] {
  return Array.from({ length: AKTUELL_TEILE }, (_, i) => `/api/explorer-aktuell/${gebiet}/${i}`);
}

/**
 * Das Inline-Skript. Es holt das Gebiet, das dieses Geraet gespiegelt hat
 * (lib/region-spiegel.ts), sonst das Standard-Gebiet — dieselbe Wahl, mit der
 * der Explorer vor dem Profil startet. Das innere leere `catch` ist die
 * Ausnahme wie in lib/darstellung.kopfScript: ein gesperrter Speicher heisst
 * nur „kein Spiegel"; das zweite leere `catch` gilt dem Weckruf des
 * Such-Dienstes, den der Explorer beim Mount wiederholt und dort meldet.
 * Der Weckruf hält Start, Ende und DB-Wartezeit in `window.__suchWecken` fest:
 * er trifft den kalten Dienst am häufigsten, und die Ladezeit-Messung
 * (lib/analytics/ladezeit.ts) sähe sonst nur den warmen Folgeruf.
 */
export function vorladeSkript(): string {
  const adressen = Object.fromEntries(GEBIETE.map((g) => [g, vorladeAdressen(g)]));
  return (
    `(function(){try{` +
    `if(${JSON.stringify(VORLADE_QUELLEN)}.indexOf(location.pathname)<0)return;` +
    `var a=${JSON.stringify(adressen)},g=null;` +
    `try{g=localStorage.getItem(${JSON.stringify(REGION_STORAGE_KEY)})}catch(e){}` +
    `if(!Object.prototype.hasOwnProperty.call(a,g))g=${JSON.stringify(STANDARD_GEBIET)};` +
    `var m=function(e){var s=String((e&&e.message)||e);` +
    `if(window.__vorladenMelde)window.__vorladenMelde(s);else window.__vorladenFehler=s};` +
    `var v=window.__explorerTeile={t:Date.now(),p:{}};` +
    `a[g].forEach(function(u){` +
    `var p=fetch(u,{priority:"low"}).then(function(r){` +
    `if(!r.ok)throw new Error(u+" HTTP "+r.status);return r.json()});` +
    `p.catch(m);v.p[u]=p;` +
    `});` +
    // Den Such-Dienst wecken (Kaltstart ~15 s, docs/infra.md), solange der
    // Nutzer noch liest. Einfaches GET ohne eigene Header, also ohne
    // CORS-Preflight; der Dienst gibt die DB-Wartezeit per CORS frei.
    // Scheitert es, weckt der Explorer beim Mount noch einmal und meldet dort
    // (explorer-client).
    `try{var s=window.__suchWecken={t0:performance.now()};` +
    `s.p=fetch(${JSON.stringify(`${SEARCH_URL}/warmup`)},{cache:"no-store"}).then(function(r){` +
    `s.t1=performance.now();s.ok=r.ok;s.wartezeit=r.headers.get(${JSON.stringify(SUCH_WARTEZEIT_HEADER)})},` +
    `function(){s.t1=performance.now();s.ok=false})}catch(e){}` +
    `}catch(e){window.__vorladenFehler=String((e&&e.message)||e)}})()`
  );
}

type Vorgeladen = { __explorerTeile?: { t: number; p: Record<string, Promise<unknown>> } };

/**
 * Gibt den vorgeladenen Abruf fuer `url` heraus — genau einmal und nur, wenn
 * er juenger ist als `ttlMs`; sonst `null`.
 */
export function nimmVorgeladen(
  url: string,
  ttlMs: number,
  jetzt: number = Date.now(),
  w: Vorgeladen = (typeof window === "undefined" ? {} : window) as Vorgeladen,
): Promise<unknown> | null {
  const v = w.__explorerTeile;
  if (!v) return null;
  if (jetzt - v.t > ttlMs) {
    delete w.__explorerTeile;
    return null;
  }
  const p = v.p[url];
  if (!p) return null;
  delete v.p[url];
  return p;
}

/**
 * Liegen für `gebiet` noch vorgeladene Abrufe bereit? Nur für die
 * Ladezeit-Messung (`cache: "vorgeladen"` in explorer-laden.tsx): das Vorladen
 * holt das gespiegelte Gebiet, das nicht das des Profils sein muss.
 */
export function hatVorgeladen(
  gebiet: string,
  w: Vorgeladen = (typeof window === "undefined" ? {} : window) as Vorgeladen,
): boolean {
  const praefix = `/api/explorer-aktuell/${gebiet}/`;
  return Object.keys(w.__explorerTeile?.p ?? {}).some((u) => u.startsWith(praefix));
}

/**
 * Wirft alle noch nicht abgenommenen Abrufe weg. Nach einer neu erzeugten
 * Zusammenfassung ist ihr Stand veraltet (s. aktuellLader.verwerfen).
 */
export function verwirfVorgeladen(
  w: Vorgeladen = (typeof window === "undefined" ? {} : window) as Vorgeladen,
): void {
  delete w.__explorerTeile;
}
