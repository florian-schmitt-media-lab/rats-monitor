import { describe, it, expect } from "vitest";
import { sortiereBeratungen } from "./beratungsfolge";
import type { Beratung } from "./explorer-data";

const b = (gremium: string, sitzungsdatum: string | null): Beratung => ({
  gremium, sitzungsdatum, status: null, beschluss: null, oeffentlich: null,
});

describe("sortiereBeratungen", () => {
  it("bringt die Stationen in die zeitliche Reihenfolge", () => {
    // OParl liefert consultation[] ohne jede Ordnung — im Explorer stand deshalb
    // der Rat (19.05.) vor dem Ausschuss (07.05.), obwohl er danach tagte.
    const aus = sortiereBeratungen([
      b("Finanzausschuss", "2026-05-05"),
      b("Rat", "2026-05-19"),
      b("Stadtentwicklung", "2026-05-07"),
    ]);
    expect(aus.map((x) => x.gremium)).toEqual([
      "Finanzausschuss", "Stadtentwicklung", "Rat",
    ]);
  });

  it("sortiert die datierten Stationen auch dann, wenn eine Station keinen Termin hat", () => {
    // Der gemeldete Fall aus einem OParl-Portal: OParl liefert die
    // Kenntnisnahme vom 01.09. zuerst, die Vorberatung vom 07.05. danach. Zwei
    // Stationen ohne Termin schalteten die Sortierung bisher komplett ab.
    const aus = sortiereBeratungen([
      b("Betriebsausschuss", "2026-09-01"),
      b("Stadtentwicklung", "2026-05-07"),
      b("Rat", "2026-06-30"),
      b("Stadtentwicklung (2.)", null),
      b("Verwaltungsausschuss", null),
    ]);
    expect(aus.map((x) => x.gremium)).toEqual([
      "Stadtentwicklung", "Rat", "Betriebsausschuss",
      "Stadtentwicklung (2.)", "Verwaltungsausschuss",
    ]);
  });

  it("haelt den Platz einer undatierten Station mitten in der Kette frei", () => {
    // Bei den HTML-Quellen ist die Tabellenreihenfolge die echte Beratungsfolge:
    // die noch nicht terminierte Vorberatung steht VOR der Entscheidung, und da
    // bleibt sie. Sortiert werden nur die Plaetze, auf denen Termine standen.
    const aus = sortiereBeratungen([
      b("Rat", "2026-06-30"),
      b("Ausschuss (Termin offen)", null),
      b("Stadtentwicklung", "2026-05-07"),
      b("Betriebsausschuss", "2026-09-01"),
    ]);
    expect(aus.map((x) => x.gremium)).toEqual([
      "Stadtentwicklung", "Ausschuss (Termin offen)", "Rat", "Betriebsausschuss",
    ]);
  });

  it("laesst die Quelle in Ruhe, solange hoechstens ein Termin bekannt ist", () => {
    // Aus einem einzigen Datum laesst sich keine Kette bauen — dann ist die
    // Reihenfolge der Quelle das Beste, was wir haben.
    const ein = [b("Ausschuss", null), b("Rat", "2026-05-19"), b("Beirat", null)];
    expect(sortiereBeratungen(ein)).toBe(ein);
  });

  it("ist stabil bei gleichem Termin", () => {
    const aus = sortiereBeratungen([
      b("Zweiter", "2026-05-05"),
      b("Erster", "2026-05-05"),
    ]);
    expect(aus.map((x) => x.gremium)).toEqual(["Zweiter", "Erster"]);
  });

  it("verteilt mehrere undatierte Stationen auf ihre Quell-Plaetze", () => {
    const aus = sortiereBeratungen([
      b("A", null),
      b("Rat", "2026-05-19"),
      b("B", null),
      b("Ausschuss", "2026-05-07"),
      b("C", null),
    ]);
    expect(aus.map((x) => x.gremium)).toEqual([
      "A", "Ausschuss", "B", "Rat", "C",
    ]);
  });

  it("laesst die Eingabe unangetastet", () => {
    const ein = [b("Rat", "2026-05-19"), b("X", null), b("Ausschuss", "2026-05-07")];
    const vorher = ein.map((x) => x.gremium);
    sortiereBeratungen(ein);
    expect(ein.map((x) => x.gremium)).toEqual(vorher);
  });

  it("kommt mit leer und einem einzigen Schritt klar", () => {
    expect(sortiereBeratungen([])).toEqual([]);
    expect(sortiereBeratungen([b("Rat", null)]).length).toBe(1);
  });


  // Seit dem 17.09.2026 ordnet Python die OParl-Ketten schon im Index
  // (s3index._beratungen_for_index): die undatierte Station bekommt ihren Platz
  // nach der Beratungsart, weil OParls consultation[] keine Reihenfolge kennt.
  // Diese Funktion muss darauf ein Fixpunkt sein — sortierte sie nach, stünde
  // Musterstadts Verwaltungsausschuss wieder hinter der Ratsentscheidung, die er
  // vorbereitet.
  it("lässt eine von Python geordnete Kette unverändert", () => {
    const ein = [
      b("Ausschuss für Stadtentwicklung", "2026-05-07"),
      b("Verwaltungsausschuss", null),
      b("Rat der Stadt", "2026-06-30"),
      b("Betriebsausschuss", "2026-09-01"),
    ];
    expect(sortiereBeratungen(ein).map((x) => x.gremium)).toEqual(
      ein.map((x) => x.gremium),
    );
  });
});
