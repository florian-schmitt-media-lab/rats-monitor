import type { PersonenJournal, RaeteDatei } from "./mandatstraeger";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { jsonMitLadezeit } from "./ladezeit";
import { modulCache } from "./modul-cache";
import { nachDerAntwort } from "./nach-der-antwort";

// Die zwei Artefakte, die nur die Mandatsträger-Seite liest, beide vom
// wöchentlichen Personen-Job geschrieben: `data/raete.json` (raete.py,
// Sitzverteilung je Rat) und `data/personen-journal.json` (person_changes.py,
// erkannte Änderungen der letzten 120 Tage). Muster wie lib/gremien-data.ts:
// nackter fetch (lib/loader-statisch.test.ts), modul-lokaler Cache.
//
// Beide sind optional: fehlt eine Datei (vor dem ersten Lauf des Jobs), liefert
// der Loader `null`, und die Seite sagt das, statt „0 Veränderungen" zu
// behaupten (lib/mandatstraeger-kacheln).

const BUCKET = process.env.GCS_BUCKET || "example-ratsmonitor-data";
const PUBLIC_BASE = process.env.GCS_PUBLIC_BASE || `https://storage.googleapis.com/${BUCKET}`;
const REVALIDATE = Number(process.env.EXPLORER_REVALIDATE || 300);

function loader<T>(datei: string, gueltig: (d: unknown) => d is T) {
  const url = `${PUBLIC_BASE}/data/${datei}`;
  async function laden(): Promise<T | null> {
    try {
      const seit = Date.now();
      const res = await fetch(url);
      // 404 vor dem ersten Lauf ist erwartet, kein Fehler.
      if (res.status === 404) return null;
      if (!res.ok) throw new Error(`${datei}: HTTP ${res.status}`);
      const data = await jsonMitLadezeit(res, seit);
      if (!gueltig(data)) throw new Error(`${datei}: unerwartetes Schema`);
      return data;
    } catch (err) {
      await reportServerError(err, {
        source: "server-manual",
        url,
        custom_context: { loader: "mandatstraeger-data", file: `data/${datei}` },
      });
      return null;
    }
  }
  return modulCache(laden, {
    ttlMs: REVALIDATE * 1000,
    hintergrund: nachDerAntwort,
    leer: (d) => d === null,
    fehler: (err) =>
      reportServerError(err, {
        source: "server-manual",
        custom_context: { loader: "mandatstraeger-data", file: `data/${datei}`, hintergrund: true },
      }),
  });
}

const istObjekt = (d: unknown): d is Record<string, unknown> => !!d && typeof d === "object";

const raete = loader<RaeteDatei>(
  "raete.json",
  (d): d is RaeteDatei => istObjekt(d) && istObjekt(d.raete),
);
const journal = loader<PersonenJournal>(
  "personen-journal.json",
  (d): d is PersonenJournal => istObjekt(d) && Array.isArray(d.ereignisse) && Array.isArray(d.laeufe),
);

export function getRaete(): Promise<RaeteDatei | null> {
  return raete.get();
}

export function getPersonenJournal(): Promise<PersonenJournal | null> {
  return journal.get();
}
