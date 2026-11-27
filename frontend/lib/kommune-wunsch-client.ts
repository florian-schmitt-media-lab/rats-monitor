// Der Browser-Teil von „Kommune vorschlagen": Text bauen, Antwort deuten.
// Zwei Oberflächen senden an `/api/kommune-wunsch`: die Leiste „Fehlt dir eine
// Kommune?" (`KommuneWunsch.tsx`) und der Dialog auf der Gebietskarte
// (`gebiet/KommuneVorschlagDialog.tsx`). Die Sätze für Bremse und Doppelklick
// stehen deshalb hier und nicht zweimal in den Komponenten.

export type WunschAntwort = { ok: true } | { ok: false; fehler: string; melden: boolean };

/** Der Wunschtext: angeklickte Kommune mit Kreis, darunter die freie Nachricht. */
export function vorschlagText(
  ziel: { name: string; unter: string } | null,
  nachricht: string
): string {
  const n = nachricht.trim();
  if (!ziel) return n;
  const kopf = ziel.unter ? `${ziel.name} (${ziel.unter})` : ziel.name;
  return n ? `${kopf}\n\n${n}` : kopf;
}

/** Was eine Antwort der Route für den Nutzer bedeutet; `melden` = an das Fehler-Reporting. */
export function deuteWunschAntwort(status: number): WunschAntwort {
  if (status >= 200 && status < 300) return { ok: true };
  if (status === 429) {
    return {
      ok: false,
      fehler: "Du hast gerade schon mehrere Vorschläge geschickt. Versuch es in einer Stunde noch einmal.",
      melden: false,
    };
  }
  if (status === 409) {
    // Derselbe Vorschlag ist gerade noch unterwegs (zweiter Tab, Doppelklick).
    return {
      ok: false,
      fehler: "Dieser Vorschlag wird gerade schon gesendet. Warte kurz und schau dann, ob er angekommen ist.",
      melden: false,
    };
  }
  return { ok: false, fehler: "Das hat nicht geklappt. Bitte versuch es gleich noch einmal.", melden: true };
}
