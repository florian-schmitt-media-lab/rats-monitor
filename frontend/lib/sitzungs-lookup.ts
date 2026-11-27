// Vom Beratungsschritt zur Sitzung im Ratsmonitor.
//
// **Warum es das gibt.** Seit die Beratungsfolge Termine trägt („steht am
// 27.08. im Ausschuss für Stadtentwicklung"), ist der Termin die interessanteste
// Angabe der Zeile — und eine Sackgasse: die Tagesordnung, das Protokoll und
// die Einladung derselben Sitzung liegen im Ratsmonitor schon, nur führt nichts
// dorthin. Dieses Modul baut die Brücke.
//
// **Warum über Name und Tag und nicht über eine Id.** Der Beratungsschritt im
// Index (`explorer.json`) trägt keine Sitzungs-Kennung; die internen
// OParl-Join-Schlüssel `_consultation`/`_meeting` hält `s3index` bewusst aus dem
// Index heraus, und die HTML-Familien haben nie eine. Bleibt der Join über
// (Kommune, Gremium, Tag) — derselbe Schlüssel, mit dem `beratungstermine.py`
// auf der Python-Seite die Termine auflöst.
//
// **Verlinkt wird nur, wo eine TAGESORDNUNG vorliegt** (bewusste Entscheidung,
// 2026-08-24). Der Termin verspricht die Tagesordnung, also muss er sie auch
// liefern; eine Sitzungsseite, die nur PDFs zeigt, ist das nicht. Der Preis ist
// hoch und war bekannt, als die Regel gesetzt wurde — gemessen am Live-Index:
//
//   Tagesordnung ODER Dokumente : 4.346 von 6.958 Terminen (62,5 %)
//   NUR Tagesordnung            :   170 von 6.958 Terminen ( 2,4 %)
//
// Der Grund für den Absturz ist NICHT der Namens-Join, sondern die Datenlage:
// `data/sitzungen.json` führt eine Tagesordnung nur, wo der Kalender-Job sie
// geholt hat, und der schaut ausschließlich nach VORN. Faktisch ist der Link
// damit ein Feature für **künftige** Sitzungen — genau der Fall „was steht am
// 27.08. an". Vergangene Sitzungen bleiben unverlinkt, bis die Tagesordnungen
// rückwirkend erfasst werden.
//
// Alles, was keinen eindeutigen Treffer hat, bleibt schlichter Text. Ein Link,
// der nirgendwohin führt, wäre schlimmer als keiner (dieselbe Haltung wie
// `sitzung-detail.linkFuerTop`).
//
// Rein und mit Vitest getestet; das Laden macht lib/sitzungen-data.ts.

import { sitzungPfad } from "./sitzung-detail";
import type { Sitzung } from "./sitzungen";

/** Kommune -> Gremium -> Tag, in einem Schlüssel. */
export type SitzungsLookup = Map<string, string>;

// "Sitzung des Kreisausschusses" -> "Kreisausschusses". Nur am Anfang und nur
// einmal: der Rest des Namens kann selbst ein "des" tragen. Zwilling von
// beratungstermine._SITZUNG_PREFIX auf der Python-Seite.
const SITZUNG_PREFIX = /^\s*Sitzung\s+(?:des|der)\s+/i;
// "Verwaltungsausschuss, 2/2026" -> "Verwaltungsausschuss". Manches RIS hängt an
// jeden Sitzungsnamen die laufende Nummer des Jahres; das ist kein anderes
// Gremium, sondern dieselbe Zählung, die andere Portale in Klammern schreiben.
const SITZUNGSZAEHLER = /,\s*\d+\s*\/\s*\d{2,4}\s*$/;

/**
 * Der Vergleichsschlüssel einer Sitzung: `<slug>|<gremium>|<tag>`.
 *
 * Angeglichen wird nur, was sicher dasselbe meint — Präfix und Sitzungszähler
 * weg, Kleinschreibung, Leerraum zusammengezogen. Bewusst KEINE Genitiv- oder
 * Fuzzy-Heuristik: was nicht sicher passt, bekommt lieber keinen Link.
 * Null, sobald ein Teil fehlt.
 */
export function sitzungsSchluessel(
  slug: string | null | undefined,
  gremium: string | null | undefined,
  datum: string | null | undefined
): string | null {
  if (!slug || !gremium || !datum) return null;
  const name = String(gremium).replace(SITZUNG_PREFIX, "").replace(SITZUNGSZAEHLER, "");
  const norm = name.split(/\s+/).filter(Boolean).join(" ").toLowerCase();
  const tag = String(datum).slice(0, 10);
  if (!norm || !tag) return null;
  return `${slug}|${norm}|${tag}`;
}

/**
 * Liegt zu dieser Sitzung eine erfasste Tagesordnung vor?
 *
 * Der Termin verspricht die Tagesordnung — also wird auch nur dann verlinkt.
 * Eine Sitzung, von der der Ratsmonitor bloß PDFs kennt (Protokoll, Einladung),
 * löst dieses Versprechen nicht ein; ihr Termin bleibt schlichter Text, genau
 * wie bei einer gar nicht erfassten Sitzung. Der Preis ist hoch und bewusst
 * bezahlt (s. Modul-Kopf): 170 statt 4.346 klickbare Termine.
 */
function hatTagesordnung(s: Sitzung): boolean {
  return (s.tops?.length ?? 0) > 0;
}

/**
 * Lookup-Map aus dem Sitzungs-Index.
 *
 * Zwei Regeln:
 * - **Nur Sitzungen mit erfasster Tagesordnung** (s. `hatTagesordnung`).
 * - **Bei Mehrdeutigkeit kein Treffer.** Zwei Sitzungen desselben Gremiums am
 *   selben Tag fallen ganz heraus, statt dass die Reihenfolge im Index
 *   entschiede, wohin der Link zeigt (gleiche Regel wie `verknuepfe_tops` und
 *   `termine_aus_tagesordnung`).
 */
export function buildSitzungsLookup(sitzungen: readonly Sitzung[]): SitzungsLookup {
  const map = new Map<string, string>();
  const mehrdeutig = new Set<string>();
  for (const s of sitzungen) {
    if (!s?.id || !hatTagesordnung(s)) continue;
    const key = sitzungsSchluessel(s.slug, s.gremium, s.sitzungsdatum);
    if (!key) continue;
    const vorhanden = map.get(key);
    if (vorhanden && vorhanden !== s.id) {
      mehrdeutig.add(key);
      continue;
    }
    map.set(key, s.id);
  }
  for (const key of mehrdeutig) map.delete(key);
  return map;
}

/** Schlüssel -> Sitzung, über ALLE Sitzungen. */
export type SitzungenIndex = Map<string, Sitzung>;

/**
 * Index über alle bekannten Sitzungen, auch die ohne Tagesordnung.
 *
 * Anders als `buildSitzungsLookup` (Link auf die Tagesordnung) zählt hier jede
 * Sitzung: für Kalender und Sitzungs-Abo reichen Gremium und Tag. Die Regel
 * „bei Mehrdeutigkeit kein Treffer" gilt genauso; dieselbe Sitzung zweimal
 * (Archiv und Aktuell überlappen) ist keine Mehrdeutigkeit. Ein Index statt
 * eines Scans je Vorlage, weil der Explorer bis zu 400 Karten zeigt.
 */
export function buildSitzungenIndex(sitzungen: readonly Sitzung[]): SitzungenIndex {
  const map: SitzungenIndex = new Map();
  const mehrdeutig = new Set<string>();
  for (const s of sitzungen) {
    if (!s?.id) continue;
    const key = sitzungsSchluessel(s.slug, s.gremium, s.sitzungsdatum);
    if (!key) continue;
    const vorhanden = map.get(key);
    if (vorhanden && vorhanden.id !== s.id) {
      mehrdeutig.add(key);
      continue;
    }
    map.set(key, s);
  }
  for (const key of mehrdeutig) map.delete(key);
  return map;
}

/**
 * Der Ausschnitt der Karte, den EINE Vorlage braucht — als schlichtes Objekt.
 *
 * Für die Detailseite: der Sitzungs-Index ist knapp 1 MB und wächst mit jedem
 * Archiv-Jahr, er hat im Client-Payload nichts verloren (gleiche Regel wie beim
 * 6-MB-Vorlagen-Index). Der Server löst deshalb nur die paar Schritte DIESER
 * Vorlage auf. Ein Objekt und keine Map, weil eine Map die RSC-Grenze nicht
 * überlebt — der Client macht daraus wieder eine.
 */
export function sitzungsTermineFuer(
  lookup: SitzungsLookup,
  slug: string | null | undefined,
  beratungen: readonly { gremium: string | null; sitzungsdatum: string | null }[] | undefined
): Record<string, string> {
  const out: Record<string, string> = {};
  for (const b of beratungen ?? []) {
    const key = sitzungsSchluessel(slug, b.gremium, b.sitzungsdatum);
    const id = key ? lookup.get(key) : undefined;
    if (key && id) out[key] = id;
  }
  return out;
}

/**
 * Der Weg von einem Beratungsschritt auf die Sitzungsseite — oder null.
 *
 * Null heißt „hier gibt es keine Tagesordnung zu zeigen": kein Termin
 * (ein nichtöffentlicher Verwaltungsausschuss trägt in manchen Portalen strukturell keinen),
 * keine erfasste Sitzung, eine ohne erfasste Tagesordnung, oder eine
 * mehrdeutige. Die Anzeige zeigt das Datum dann unverlinkt.
 */
export function sitzungPfadFuerBeratung(
  lookup: SitzungsLookup,
  slug: string | null | undefined,
  beratung: { gremium: string | null; sitzungsdatum: string | null }
): string | null {
  const key = sitzungsSchluessel(slug, beratung.gremium, beratung.sitzungsdatum);
  const id = key ? lookup.get(key) : undefined;
  return id ? sitzungPfad(id) : null;
}
