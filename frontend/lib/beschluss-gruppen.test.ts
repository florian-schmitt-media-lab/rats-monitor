import { describe, expect, it } from "vitest";
import { GRUPPEN_WERTE, beschlussKurz, gruppenStand, toggleFein, toggleGruppe } from "./beschluss-gruppen";
import { ERGEBNIS_REIHENFOLGE } from "./beschluss-status";

const sortiert = (s: ReadonlySet<string>) => [...s].sort();

describe("toggleGruppe", () => {
  it("wählt mit „offen“ alle offenen Stände", () => {
    expect(sortiert(toggleGruppe(new Set(), "offen"))).toEqual(
      ["beraten", "geplant", "vertagt", "verwiesen"],
    );
  });

  it("nimmt eine aktive Gruppe samt Feinwahl heraus und lässt die andere stehen", () => {
    const sel = new Set(["vertagt", "abgelehnt"]);
    expect(sortiert(toggleGruppe(sel, "offen"))).toEqual(["abgelehnt"]);
  });
});

describe("toggleFein", () => {
  const ALLE_OFFENEN = ["geplant", "beraten", "vertagt", "verwiesen"];

  it("grenzt eine ganz gewählte Gruppe auf den geklickten Stand ein", () => {
    const sel = new Set([...ALLE_OFFENEN, "abgelehnt"]);
    expect(sortiert(toggleFein(sel, "vertagt"))).toEqual(["abgelehnt", "vertagt"]);
  });

  it("fällt nach dem Abwählen des letzten Stands auf die ganze Gruppe zurück", () => {
    expect(sortiert(toggleFein(new Set(["vertagt"]), "vertagt"))).toEqual(
      ["beraten", "geplant", "vertagt", "verwiesen"],
    );
  });

  it("ergänzt eine eingegrenzte Gruppe um weitere Stände", () => {
    expect(sortiert(toggleFein(new Set(["vertagt"]), "geplant"))).toEqual(["geplant", "vertagt"]);
  });
});

describe("gruppenStand", () => {
  it("liest einen Alt-Link ?status=abgelehnt als eingegrenztes „entschieden“", () => {
    expect(gruppenStand(new Set(["abgelehnt"]))).toEqual({
      offen: { aktiv: false, eingegrenzt: false },
      entschieden: { aktiv: true, eingegrenzt: true },
    });
  });

  it("meldet eine ganz gewählte Gruppe als aktiv, aber nicht eingegrenzt", () => {
    const stand = gruppenStand(new Set(["geplant", "beraten", "vertagt", "verwiesen"]));
    expect(stand.offen).toEqual({ aktiv: true, eingegrenzt: false });
  });
});

describe("beschlussKurz", () => {
  it("nennt eine ganze Gruppe beim Gruppennamen und eine eingegrenzte beim Stand", () => {
    const sel = new Set(["geplant", "beraten", "vertagt", "verwiesen", "abgelehnt"]);
    expect(beschlussKurz(sel)).toBe("offen, abgelehnt");
  });

  it("fasst mehrere Stände einer Gruppe mit „+n“ zusammen", () => {
    expect(beschlussKurz(new Set(["vertagt", "verwiesen"]))).toBe("vertagt +1");
  });

  it("ist leer ohne Auswahl", () => {
    expect(beschlussKurz(new Set())).toBe("");
  });
});

describe("GRUPPEN_WERTE", () => {
  it("verteilt jeden Stand auf genau eine Gruppe", () => {
    // Ein neuer Stand in beschluss-status ohne Gruppe verschwände still aus dem Filter.
    const alle = [...GRUPPEN_WERTE.offen, ...GRUPPEN_WERTE.entschieden];
    expect([...alle].sort()).toEqual([...ERGEBNIS_REIHENFOLGE].sort());
  });
});
