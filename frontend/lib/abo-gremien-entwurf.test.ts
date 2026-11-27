import { describe, expect, it } from "vitest";
import { baueGremienAboNutzlast, entwurfAendern, entwurfDaten } from "./abo-gremien";

const RAT = { slug: "beispielhausen", stadt: "Beispielhausen", id: "beispielhausen:gr-3", name: "Ausschuss für Soziales und Ordnung", kommune: null };

describe("Entwurf beim Hinzufügen eines Gremiums", () => {
  it("beginnt mit den Standardwerten und ohne Zusatz-Empfänger", () => {
    const d = entwurfDaten("gremium", RAT);
    expect(d.takt).toBe("taeglich");
    expect(d.ausloeser).toEqual({ sitzung: true, vorlagen: true, tagesordnung: true, anlagen: false, protokoll: true });
    expect(d.empfaenger).toEqual([]);
    expect(d.stand).toBeNull();
  });

  it("übernimmt Takt, Auslöser und Adressen, ohne etwas zu speichern", () => {
    let d = entwurfDaten("gremium", RAT);
    d = entwurfAendern(d, { takt: "woechentlich" });
    d = entwurfAendern(d, { ausloeser: { ...d.ausloeser, anlagen: true } });
    d = entwurfAendern(d, { empfaenger: ["ressort2@redaktion.example"] });
    expect(d.takt).toBe("woechentlich");
    expect(d.ausloeser.anlagen).toBe(true);
    expect(d.empfaenger.map((e) => [e.email, e.status])).toEqual([["ressort2@redaktion.example", "aktiv"]]);
  });

  it("schickt beim Abonnieren die gewählten Einstellungen mit", () => {
    const d = entwurfAendern(entwurfDaten("gremium", RAT), {
      takt: "2wochen",
      empfaenger: ["a@redaktion.example", "b@redaktion.example"],
    });
    expect(baueGremienAboNutzlast({ typ: "gremium", gremium: RAT, einstellungen: d })).toEqual({
      typ: "gremium",
      gremium: RAT,
      takt: "2wochen",
      ausloeser: d.ausloeser,
      empfaenger: ["a@redaktion.example", "b@redaktion.example"],
    });
  });
});
