import { describe, it, expect } from "vitest";
import type { AboTreffer, Rueckblick } from "./abo";
import {
  kartenLaufText,
  loeschfrageText,
  rueckblickAktionText,
  rueckblickStandText,
  sortiereNeuesteZuerst,
  trefferzeile,
} from "./themen-karte";

const rb = (treffer: number, extra: Partial<Rueckblick> = {}): Rueckblick => ({
  status: "fertig", tage: 90, kandidaten: 0, geprueft: 0, stand: "",
  treffer: Array.from({ length: treffer }, () => ({}) as AboTreffer),
  ...extra,
});

describe("trefferzeile", () => {
  it("macht die Trefferzahl zum Aufklapper der Karte", () => {
    // Zugeklappt beantwortet die Zahl „lohnt das Aufklappen?"; sie ist
    // zugleich der Knopf, der die Dokumente zeigt (Variante D).
    expect(trefferzeile(rb(7))).toEqual({ art: "treffer", text: "7 Treffer in 90 Tagen" });
    expect(trefferzeile(rb(1, { tage: 30 }))).toEqual({ art: "treffer", text: "1 Treffer in 30 Tagen" });
  });

  it("fällt ohne Zeitraum auf 90 Tage zurück", () => {
    expect(trefferzeile(rb(2, { tage: 0 }))).toEqual({ art: "treffer", text: "2 Treffer in 90 Tagen" });
  });

  it("unterscheidet 'nichts gefunden' von 'nie gerechnet'", () => {
    // Beides ist eine leere Liste, aber fachlich das Gegenteil voneinander:
    // ohne Rückblick ist der nächste Schritt das Rechnen.
    expect(trefferzeile(rb(0))).toEqual({ art: "leer", text: "Keine Treffer in 90 Tagen" });
    expect(trefferzeile(null)).toEqual({ art: "ohne" });
    expect(trefferzeile(undefined)).toEqual({ art: "ohne" });
  });
});

describe("rueckblickStandText", () => {
  it("nennt über der Liste, von wann der Rückblick ist", () => {
    // Stand stand bisher in der Fußzeile unter der Liste, weit weg von den
    // Dokumenten, die er datiert.
    expect(rueckblickStandText(rb(3, { stand: "2026-10-06T08:12:00+00:00" }))).toBe(
      "Rückblick vom 06.10.2026 über 90 Tage, neueste zuerst"
    );
    expect(rueckblickStandText(rb(3, { stand: "2026-10-06", tage: 30 }))).toBe(
      "Rückblick vom 06.10.2026 über 30 Tage, neueste zuerst"
    );
  });

  it("rät kein Datum, wenn der Stand fehlt", () => {
    expect(rueckblickStandText(rb(3))).toBe("Rückblick über 90 Tage, neueste zuerst");
  });
});

describe("sortiereNeuesteZuerst", () => {
  const t = (id: string, datum: string) => ({ id, datum }) as AboTreffer;

  it("ordnet die Dokumente nach Datum, neueste oben", () => {
    // Der Dienst liefert Relevanz-Reihenfolge, der Zustell-Lauf hängt neue
    // Treffer hinten an. Wer nachsieht, was neu ist, sucht oben.
    const liste = [t("a", "2026-08-28"), t("b", "2026-09-24"), t("c", "2026-09-11")];
    expect(sortiereNeuesteZuerst(liste).map((x) => x.id)).toEqual(["b", "c", "a"]);
  });

  it("lässt gleiche Tage in Relevanz-Reihenfolge und Undatiertes ans Ende", () => {
    const liste = [t("ohne", ""), t("r1", "2026-09-11"), t("alt", "2026-08-01"), t("r2", "2026-09-11")];
    expect(sortiereNeuesteZuerst(liste).map((x) => x.id)).toEqual(["r1", "r2", "alt", "ohne"]);
  });

  it("verändert die übergebene Liste nicht", () => {
    const liste = [t("a", "2026-08-28"), t("b", "2026-09-24")];
    sortiereNeuesteZuerst(liste);
    expect(liste.map((x) => x.id)).toEqual(["a", "b"]);
  });
});

describe("rueckblickAktionText", () => {
  it("heißt beim ersten Mal anders als beim Nachrechnen", () => {
    expect(rueckblickAktionText(false)).toBe("90-Tage-Rückblick berechnen");
    expect(rueckblickAktionText(true)).toBe("Rückblick neu berechnen");
  });
});

describe("kartenLaufText", () => {
  it("zeigt den laufenden Rückblick in der Karte, die ihn rechnet", () => {
    // Bisher stand der Hinweis in der Fußzeile der AUFGEKLAPPTEN Karte;
    // zugeklappt sah man nicht, dass das System arbeitet.
    expect(kartenLaufText({ aktion: "rueckblick", id: "a" }, "a", 23)).toBe("Rückblick läuft, 23 s");
    expect(kartenLaufText({ aktion: "rueckblick", id: "a" }, "a", 75)).toBe("Rückblick läuft, 1:15 min");
  });

  it("schweigt in anderen Karten und bei anderen Aktionen", () => {
    expect(kartenLaufText({ aktion: "rueckblick", id: "b" }, "a", 23)).toBeNull();
    expect(kartenLaufText({ aktion: "testmail", id: "a" }, "a", 23)).toBeNull();
    expect(kartenLaufText(null, "a", 23)).toBeNull();
  });
});

describe("loeschfrageText", () => {
  it("nennt Thema und Folge, bevor gelöscht wird", () => {
    // Löschen wirkt endgültig und steht jetzt nah bei „Bearbeiten".
    expect(loeschfrageText("Windpark Glane")).toBe(
      "„Windpark Glane“ löschen? Es kommen danach keine Mails mehr dazu."
    );
  });
});
