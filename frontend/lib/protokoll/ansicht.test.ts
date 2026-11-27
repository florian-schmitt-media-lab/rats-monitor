// Aufbereitung des Protokolls für die Anzeige auf /statistik/protokoll. Reine
// Logik, damit die Seite selbst nur noch rendert.

import { describe, it, expect } from "vitest";
import {
  teileProtokoll,
  suchbegriffeGebuendelt,
  zeitLabel,
  pseudonymLabel,
  filtereNachPseudonym,
  pseudonymeImProtokoll,
  ohneAusgeschlossene,
  PSEUDONYM_KURZ,
  type ProtokollEintrag,
} from "./ansicht";

function e(art: string, felder: Record<string, unknown> = {}, zeit = "2026-08-07T09:15:30Z") {
  return { id: Math.random().toString(36).slice(2), zeit, art, ...felder } as ProtokollEintrag;
}

describe("teileProtokoll", () => {
  it("trennt Themen-Monitoring von Explorer-Suchen und zaehlt beides", () => {
    const geteilt = teileProtokoll([
      e("vorschau", { satz: "Freibad" }),
      e("suche", { begriff: "Windpark" }),
      e("abo_angelegt", { titel: "Freibad" }),
      e("vorschau_fehler", { satz: "kaputt" }),
    ]);

    expect(geteilt.themen.map((x) => x.art)).toEqual([
      "vorschau",
      "abo_angelegt",
      "vorschau_fehler",
    ]);
    expect(geteilt.suchen).toHaveLength(1);
    expect(geteilt.anzahlVorschauen).toBe(2); // Vorschau + gescheiterte Vorschau
    expect(geteilt.anzahlAbos).toBe(1);
  });

  it("ignoriert unbekannte Ereignisarten, statt sie falsch einzusortieren", () => {
    const geteilt = teileProtokoll([e("irgendwas_neues", {})]);
    expect(geteilt.themen).toHaveLength(0);
    expect(geteilt.suchen).toHaveLength(0);
  });
});

describe("suchbegriffeGebuendelt", () => {
  it("fasst denselben Begriff zusammen und behaelt die juengste Trefferzahl", () => {
    const gebuendelt = suchbegriffeGebuendelt([
      e("suche", { begriff: "Windpark", treffer: 9 }, "2026-08-07T12:00:00Z"),
      e("suche", { begriff: "windpark ", treffer: 4 }, "2026-08-06T12:00:00Z"),
      e("suche", { begriff: "Freibad", treffer: 0 }, "2026-08-05T12:00:00Z"),
    ]);

    expect(gebuendelt).toEqual([
      { begriff: "Windpark", anzahl: 2, treffer: 9, zuletzt: "2026-08-07T12:00:00Z" },
      { begriff: "Freibad", anzahl: 1, treffer: 0, zuletzt: "2026-08-05T12:00:00Z" },
    ]);
  });

  it("sortiert Haeufiges nach oben, bei Gleichstand das Juengere", () => {
    const gebuendelt = suchbegriffeGebuendelt([
      e("suche", { begriff: "a", treffer: 1 }, "2026-08-01T12:00:00Z"),
      e("suche", { begriff: "b", treffer: 1 }, "2026-08-07T12:00:00Z"),
      e("suche", { begriff: "a", treffer: 1 }, "2026-08-02T12:00:00Z"),
    ]);
    expect(gebuendelt.map((g) => g.begriff)).toEqual(["a", "b"]);
  });
});

describe("Beschriftungen", () => {
  it("zeigt die Zeit in deutscher Schreibweise", () => {
    // Berlin liegt im August 2 Stunden vor UTC.
    expect(zeitLabel("2026-08-07T09:15:30Z")).toBe("07.08.2026, 11:15");
  });

  it("zeigt vom Pseudonym nur die Kurzform", () => {
    expect(pseudonymLabel({ pseudonym: "3f9ab2c1d4e5f607" })).toBe("3f9ab2c1");
    expect(PSEUDONYM_KURZ).toBe(8);
  });

  it("schreibt Hex-Pseudonyme fuer die Anzeige klein", () => {
    expect(pseudonymLabel({ pseudonym: " 3F9AB2C1D4E5F607 " })).toBe("3f9ab2c1");
  });

  it("sagt 'unbekannt', wenn kein gueltiges Pseudonym dasteht", () => {
    expect(pseudonymLabel({})).toBe("unbekannt");
    expect(pseudonymLabel({ pseudonym: null })).toBe("unbekannt");
    expect(pseudonymLabel({ pseudonym: "" })).toBe("unbekannt");
    expect(pseudonymLabel({ pseudonym: "kein-hex-wert!!" })).toBe("unbekannt");
    expect(pseudonymLabel({ pseudonym: "3f9ab2" })).toBe("unbekannt"); // zu kurz
  });

  it("zeigt bei Alt-Eintraegen weder Adresse noch Besucher-Kennung", () => {
    // SPEC §4.3: die Weboberfläche nennt zu einem Pseudonym nie einen Namen
    // und nie eine Adresse. Alt-Einträge aus der Zeit vor der
    // Pseudonymisierung dürfen die Regel nicht durch die Hintertür brechen.
    const alt = { email: "r@redaktion.example", besucher: "abc12345" };
    expect(pseudonymLabel(alt)).toBe("unbekannt");
    expect(pseudonymLabel(alt)).not.toContain("redaktion.example");
    expect(pseudonymLabel(alt)).not.toContain("abc12345");
  });
});

describe("filtereNachPseudonym", () => {
  const eintraege = [
    e("suche", { pseudonym: "3f9ab2c1d4e5f607", begriff: "a" }),
    e("suche", { pseudonym: "aaaabbbbccccdddd", begriff: "b" }),
    e("suche", { begriff: "c" }),
  ];

  it("gibt ohne Filter alles zurueck", () => {
    expect(filtereNachPseudonym(eintraege, null)).toHaveLength(3);
    expect(filtereNachPseudonym(eintraege, undefined)).toHaveLength(3);
    expect(filtereNachPseudonym(eintraege, "  ")).toHaveLength(3);
  });

  it("vergleicht das VOLLE Pseudonym, nicht die Kurzform", () => {
    const nur = filtereNachPseudonym(eintraege, "3f9ab2c1d4e5f607");
    expect(nur.map((x) => x.begriff)).toEqual(["a"]);
    expect(filtereNachPseudonym(eintraege, "3f9ab2c1")).toHaveLength(0);
  });

  it("ist gegen Rand-Leerzeichen und Schreibweise unempfindlich", () => {
    expect(filtereNachPseudonym(eintraege, " 3F9AB2C1D4E5F607 ")).toHaveLength(1);
  });

  it("liefert leer, wenn niemand dieses Pseudonym traegt", () => {
    expect(filtereNachPseudonym(eintraege, "1111111111111111")).toEqual([]);
  });
});

describe("pseudonymeImProtokoll", () => {
  it("zaehlt je Pseudonym und sortiert Haeufiges nach oben", () => {
    const liste = pseudonymeImProtokoll([
      e("suche", { pseudonym: "aaaabbbbccccdddd" }),
      e("suche", { pseudonym: "aaaabbbbccccdddd" }),
      e("vorschau", { pseudonym: "3f9ab2c1d4e5f607" }),
    ]);
    expect(liste).toEqual([
      { pseudonym: "aaaabbbbccccdddd", kurz: "aaaabbbb", anzahl: 2 },
      { pseudonym: "3f9ab2c1d4e5f607", kurz: "3f9ab2c1", anzahl: 1 },
    ]);
  });

  it("sortiert bei Gleichstand alphabetisch", () => {
    const liste = pseudonymeImProtokoll([
      e("suche", { pseudonym: "ffff0000ffff0000" }),
      e("suche", { pseudonym: "0000ffff0000ffff" }),
    ]);
    expect(liste.map((p) => p.pseudonym)).toEqual([
      "0000ffff0000ffff",
      "ffff0000ffff0000",
    ]);
  });

  it("fasst Schreibweisen zusammen und laesst Eintraege ohne Pseudonym weg", () => {
    const liste = pseudonymeImProtokoll([
      e("suche", { pseudonym: "AAAABBBBCCCCDDDD" }),
      e("suche", { pseudonym: " aaaabbbbccccdddd " }),
      e("suche", {}),
      e("suche", { email: "r@redaktion.example" }),
      e("suche", { pseudonym: "3f9ab2" }),
    ]);
    expect(liste).toEqual([
      { pseudonym: "aaaabbbbccccdddd", kurz: "aaaabbbb", anzahl: 2 },
    ]);
  });
});

describe("ohneAusgeschlossene", () => {
  const eintraege: ProtokollEintrag[] = [
    { id: "1", zeit: "2026-09-17T08:00:00Z", art: "suche", pseudonym: "aaaaaaaa11111111" },
    { id: "2", zeit: "2026-09-17T09:00:00Z", art: "suche", pseudonym: "bbbbbbbb22222222" },
    { id: "3", zeit: "2026-09-17T10:00:00Z", art: "rueckblick" },
  ];

  it("wirft die Einträge des Eigen-Traffics raus", () => {
    const übrig = ohneAusgeschlossene(eintraege, new Set(["aaaaaaaa11111111"]));
    expect(übrig.map((e) => e.id)).toEqual(["2", "3"]);
  });

  it("vergleicht das volle Pseudonym normiert, nie die Kurzform", () => {
    expect(ohneAusgeschlossene(eintraege, new Set(["aaaaaaaa"]))).toHaveLength(3);
    expect(
      ohneAusgeschlossene(
        [{ id: "4", zeit: "2026-09-17T08:00:00Z", art: "suche", pseudonym: " AAAAAAAA11111111 " }],
        new Set(["aaaaaaaa11111111"]),
      ),
    ).toHaveLength(0);
  });

  it("lässt ohne Menge alles stehen", () => {
    expect(ohneAusgeschlossene(eintraege, new Set())).toHaveLength(3);
  });
});
