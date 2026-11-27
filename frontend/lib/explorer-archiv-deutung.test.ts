import { describe, expect, it } from "vitest";
import { deuteAktuell } from "./explorer-archiv";

/**
 * Nur die reine Deutung der Rohantwort — die Netz-/Cache-Schale bleibt
 * ungetestet (Repo-Konvention). Sie entscheidet den Rueckfall: erkennt sie
 * einen Stand nicht, laedt die Seite den vollen Index und verhaelt sich wie
 * vor dem Split. Ein falsches `null` kostet also nur den Split, ein falsches
 * `true` liefert dem Explorer eine leere Liste.
 */
describe("deuteAktuell", () => {
  it("nimmt einen vollstaendigen Stand an", () => {
    const s = deuteAktuell<{ id: string }>({
      v: 1, schnitt: "2025-08-01", records: [{ id: "a" }],
      archiv: [{ key: "k", von: "2022-01", bis: "2023-01", anzahl: 2 }],
    });
    expect(s?.schnitt).toBe("2025-08-01");
    expect(s?.records).toHaveLength(1);
    expect(s?.archiv).toHaveLength(1);
  });

  it("vertraegt ein fehlendes Archiv-Manifest", () => {
    // Der heutige Normalfall: 12-Monats-Bestand, es gibt nichts nachzuladen.
    expect(deuteAktuell({ v: 1, schnitt: "2025-08-01", records: [] })?.archiv).toEqual([]);
  });

  it("weist ein blankes Array zurueck", () => {
    // Genau das liegt unter `data/explorer.json` — wer die Keys verwechselt,
    // soll den Rueckfall bekommen und nicht einen Stand ohne Schnitt.
    expect(deuteAktuell([{ id: "a" }])).toBeNull();
  });

  it("weist Unvollstaendiges zurueck", () => {
    expect(deuteAktuell({ records: [] })).toBeNull();
    expect(deuteAktuell({ schnitt: "2025-08-01" })).toBeNull();
    expect(deuteAktuell(null)).toBeNull();
  });
});
