// Was der Browser über eine abgesetzte Volltextsuche melden darf.
//
// Der Endpunkt (/api/suchbegriff) liegt seit dem Login-Zwang hinter der
// Anmeldung, behält aber dieselbe Härtung wie /api/nutzung: geschlossene Welt,
// nur die hier definierten Felder überleben, alles andere fällt weg, bevor es
// je in den privaten Bucket kommt.
//
// **Die Besucher-Kennung ist 2026-08 entfallen.** Sie beantwortete die Frage
// „zehnmal eine Person oder zehn Personen je einmal", solange es keinen Login
// gab. Seit der Anmeldepflicht beantwortet das Pseudonym dieselbe Frage besser,
// und der Server rechnet es aus der Session aus — der Client kann und soll
// seine Identität nicht mehr selbst behaupten.
//
// Zwei Abwägungen, die man dem Code nicht ansieht:
//
// * **Kürzen statt Verwerfen.** Ein 10.000-Zeichen-Begriff ist fast immer ein
//   versehentlicher Paste. Die Beobachtung "jemand hat einen ganzen Absatz in
//   die Suche geworfen" ist selbst wertvoll (sie erklärt eine Suche ohne
//   Treffer), also wird gekürzt und nicht weggeworfen.
// * **Unsinnige Trefferzahl wird 0, nicht Fehler.** Die Zahl ist Beiwerk; sie
//   darf nie der Grund sein, warum ein Begriff nicht protokolliert wird.

export const MAX_BEGRIFF = 500;

export type Suchmeldung = {
  begriff: string;
  treffer: number;
};

function text(wert: unknown, grenze: number): string {
  if (typeof wert !== "string") return "";
  const sauber = wert.trim();
  return sauber.length > grenze ? sauber.slice(0, grenze) : sauber;
}

export function parseSuchmeldung(raw: unknown): Suchmeldung | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const daten = raw as Record<string, unknown>;
  const begriff = text(daten.begriff, MAX_BEGRIFF);
  if (!begriff) return null;
  const roh = daten.treffer;
  const treffer =
    typeof roh === "number" && Number.isFinite(roh) && roh > 0 ? Math.floor(roh) : 0;
  return { begriff, treffer };
}
