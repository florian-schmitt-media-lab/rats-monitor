import { describe, expect, it } from "vitest";
import { kommunenEingrenzung } from "./kommunen-eingrenzung";

const GEBIET = ["Bramsche", "Melle", "Musterstadt"];

describe("kommunenEingrenzung", () => {
  it("zeigt im Ruhezustand keine Chipliste und zählt alle Kommunen des Gebiets", () => {
    const z = kommunenEingrenzung({
      gebietChips: GEBIET,
      staedte: new Set(),
      offen: false,
    });
    expect(z).toEqual({ aktiv: 3, eingegrenzt: false, zeigtChips: false });
  });

  it("klappt bei eingeschränkter Suche von selbst auf und zählt nur die aktiven", () => {
    const z = kommunenEingrenzung({
      gebietChips: GEBIET,
      staedte: new Set(["Melle"]),
      offen: false,
    });
    expect(z).toEqual({ aktiv: 1, eingegrenzt: true, zeigtChips: true });
  });

  // Ein geteilter Link kann alle Kommunen des Gebiets einzeln aufzählen. Das ist
  // dasselbe wie „keine Einschränkung" — sonst stünde dort dauerhaft
  // „3 von 3 Kommunen · zurücksetzen".
  it("wertet einen Link über das ganze Gebiet nicht als Einschränkung", () => {
    const z = kommunenEingrenzung({
      gebietChips: GEBIET,
      staedte: new Set(GEBIET),
      offen: false,
    });
    expect(z).toEqual({ aktiv: 3, eingegrenzt: false, zeigtChips: false });
  });

  // Führt ein fremder Link herein, sind die Chips die Kommunen DES LINKS. Sie
  // eingeklappt zu lassen versteckte genau die Information, die der Hinweis
  // „zeigt Kommunen außerhalb deines Gebiets" gerade ankündigt.
  it("zeigt die Chipliste bei einem Link außerhalb des Gebiets", () => {
    const z = kommunenEingrenzung({
      gebietChips: ["Vechta"],
      staedte: new Set(["Vechta"]),
      offen: false,
      linkAusserhalb: true,
    });
    expect(z).toEqual({ aktiv: 1, eingegrenzt: false, zeigtChips: true });
  });
});
