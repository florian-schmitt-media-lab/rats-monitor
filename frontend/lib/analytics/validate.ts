// Strukturelle Validierung des Draht-Batches (v2).
//
// **Was hier NICHT mehr passiert:** v1 prüfte gegen geschlossene Enums und warf
// alles weg, was es nicht kannte. Ein neues Feature zählte damit erst nach dem
// nächsten Deploy — und was einmal nicht gezählt wurde, war für immer weg.
// Seit v2 ist die Welt offen: unbekannte `art`- und `name`-Werte passieren und
// erscheinen auf `/statistik` als „unbekannt: X" (der Registry-Test erinnert
// daran, das Label nachzuziehen).
//
// **Was hier passiert:** Größen und Typen. Das ist der Missbrauchsschutz, und
// er ist bewusst großzügig — die Route liegt hinter dem Login, der Gegner ist
// eine Endlosschleife, kein Angreifer.
//
// **Kürzen statt verwerfen** (Regel von `lib/protokoll/suche.ts`): ein zu
// langer Pfad soll ein gezähltes Ereignis bleiben, kein verlorenes. Verworfen
// wird nur, was strukturell keinen Sinn ergibt — und dann einzeln, nie der
// ganze Batch: ein kaputtes Event darf die 99 gesunden nicht mitreißen.

import {
  MAX_DAUER_MS,
  MAX_DETAIL_KEYS,
  MAX_EVENTS_PER_BATCH,
  MAX_STRING,
  type NutzungsEvent,
  type WireBatch,
} from "./types";

const MAX_ART = 40;
/** Grob UUID-förmig. Nicht als Sicherheitsmerkmal gedacht (die Id kommt vom
 *  Client), sondern als Formprüfung: der Wert wird Teil eines GCS-Objektnamens. */
const UUID = /^[0-9a-fA-F-]{8,64}$/;
/** Eine PostHog-Session-Id: strikt UUID-förmig, sonst hinge das Ereignis an einer
 *  erfundenen Sitzung. */
const SITZUNG = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;

function kurz(v: unknown): string | undefined {
  if (typeof v !== "string" || !v) return undefined;
  return v.slice(0, MAX_STRING);
}

/** Query abschneiden — doppelter Boden zum Client-Guard.
 *
 *  Der Tracker sendet Pfade grundsätzlich ohne Query; käme über einen Bug
 *  trotzdem `/pdf?q=Windpark` an, stünde der Suchbegriff nutzerbezogen im
 *  Journal, und genau das schließt das Recherchegeheimnis aus. Ein Fehler an
 *  einer Stelle darf keine Datenschutz-Zusage brechen. */
function pfadOhneQuery(v: unknown): string | undefined {
  const s = kurz(v);
  if (!s) return undefined;
  const schnitt = Math.min(
    ...[s.indexOf("?"), s.indexOf("#")].filter((i) => i >= 0).concat([s.length]),
  );
  return s.slice(0, schnitt) || undefined;
}

function detailOk(v: unknown): NutzungsEvent["detail"] | undefined {
  if (!v || typeof v !== "object" || Array.isArray(v)) return undefined;
  const raus: Record<string, string | number | boolean> = {};
  for (const [k, wert] of Object.entries(v as Record<string, unknown>)) {
    if (Object.keys(raus).length >= MAX_DETAIL_KEYS) break;
    if (typeof wert === "string") raus[k.slice(0, MAX_STRING)] = wert.slice(0, MAX_STRING);
    else if (typeof wert === "number" && Number.isFinite(wert)) raus[k.slice(0, MAX_STRING)] = wert;
    else if (typeof wert === "boolean") raus[k.slice(0, MAX_STRING)] = wert;
    // Objekte, Arrays, null: still übergangen. `detail` ist flach, damit der
    // Rollup nie in unbekannte Tiefe absteigen muss.
  }
  return Object.keys(raus).length ? raus : undefined;
}

function eventOk(roh: unknown): NutzungsEvent | null {
  if (!roh || typeof roh !== "object" || Array.isArray(roh)) return null;
  const e = roh as Record<string, unknown>;
  if (typeof e.art !== "string" || !e.art) return null;

  const raus: NutzungsEvent = {
    art: e.art.slice(0, MAX_ART),
    zeit: kurz(e.zeit) ?? "",
  };
  const pfad = pfadOhneQuery(e.pfad);
  if (pfad) raus.pfad = pfad;
  const name = kurz(e.name);
  if (name) raus.name = name;
  if (typeof e.dauerMs === "number" && Number.isFinite(e.dauerMs) && e.dauerMs >= 0) {
    raus.dauerMs = Math.min(Math.round(e.dauerMs), MAX_DAUER_MS);
  }
  const detail = detailOk(e.detail);
  if (detail) raus.detail = detail;
  if (typeof e.sitzung === "string" && SITZUNG.test(e.sitzung)) raus.sitzung = e.sitzung;
  return raus;
}

/** Der geprüfte Batch — oder null, wenn schon der Rahmen nicht stimmt.
 *
 *  Ein leerer `events`-Array ist gültig (die Route schreibt dann nichts); nur
 *  ein fehlender oder unförmiger Rahmen führt zu null. */
export function parseWireBatch(roh: unknown): WireBatch | null {
  if (!roh || typeof roh !== "object" || Array.isArray(roh)) return null;
  const b = roh as Record<string, unknown>;
  if (typeof b.batch !== "string" || !UUID.test(b.batch)) return null;
  if (!Array.isArray(b.events)) return null;

  const events: NutzungsEvent[] = [];
  for (const roheEvent of b.events) {
    if (events.length >= MAX_EVENTS_PER_BATCH) break;
    const e = eventOk(roheEvent);
    if (e) events.push(e);
  }
  return { batch: b.batch, erstellt: kurz(b.erstellt) ?? "", events };
}
