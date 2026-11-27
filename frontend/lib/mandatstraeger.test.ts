import { describe, expect, test } from "vitest";
import { aboGremiumFuerRat, teilFuerGebiet, type GremiumEintrag, type MandatstraegerQuellen, type Rat } from "./mandatstraeger";
import type { PersonIndexEntry } from "./personen";

function person(id: string, name: string, kommunen: string[], extra: Partial<PersonIndexEntry> = {}): PersonIndexEntry {
  return { canonical_id: id, name, fraktionen: [], kommunen, hat_foto: false, ...extra };
}

function quellen(index: PersonIndexEntry[], extra: Partial<MandatstraegerQuellen> = {}): MandatstraegerQuellen {
  return { index, gremien: {}, portalNamen: {}, raete: null, journal: null, ...extra };
}

const JETZT = new Date();
const tageZurueck = (n: number) => new Date(JETZT.getTime() - n * 86400000).toISOString();

describe("teilFuerGebiet", () => {
  test("nimmt nur Personen des Gebiets, auch über die Samtgemeinde", () => {
    const teil = teilFuerGebiet(
      quellen([
        person("p-000001", "Anna Hansen", ["Musterstadt"]),
        person("p-000002", "Bert Keller", ["Gemeinde Berge"]),
        person("p-000003", "Carla Lüders", ["Amt Landschaft Sylt"]),
      ]),
      "osnabrueck",
      JETZT,
    );
    expect(teil.zeilen.map((z) => z.name)).toEqual(["Anna Hansen", "Bert Keller"]);
  });

  test("Fraktion: normalisierte Schlüssel, ohne sie die rohe Schreibweise", () => {
    const teil = teilFuerGebiet(
      quellen([
        person("p-000001", "Anna Neu", ["Musterstadt"], {
          fraktionen: ["CDU-Fraktion"],
          fraktionen_norm: ["CDU"],
        }),
        person("p-000002", "Bert Alt", ["Musterstadt"], { fraktionen: ["SPD Fraktion"] }),
      ]),
      "osnabrueck",
      JETZT,
    );
    expect(teil.zeilen.map((z) => z.fraktionen)).toEqual([["CDU"], ["SPD Fraktion"]]);
    expect(teil.zeilen[0].fraktion).toBe("CDU-Fraktion");
  });

  test("Status, Amt mit allen Rängen und Kontakt", () => {
    const teil = teilFuerGebiet(
      quellen([
        person("p-000001", "Anna Amt", ["Musterstadt", "Landkreis Osnabrück"], {
          aemter_je_kommune: {
            Musterstadt: { amt: "Oberbürgermeisterin", rang: 1 },
            "Landkreis Osnabrück": { amt: "Fraktionsvorsitzende", rang: 4 },
          },
          email: "a@example.org",
          telefon: "0541 1",
        }),
        person("p-000002", "Bert Bald", ["Musterstadt"], { aktuell: false, ab: "2026-11-01" }),
        person("p-000003", "Carla Früher", ["Musterstadt"], { aktuell: false }),
      ]),
      "osnabrueck",
      JETZT,
    );
    const [anna, bert, carla] = teil.zeilen;
    expect(anna.status).toBe("amtierend");
    expect(anna.amt).toEqual({ amt: "Oberbürgermeisterin", rang: 1, stadt: "Musterstadt" });
    expect(anna.raenge).toEqual([1, 4]);
    expect(anna.email).toBe("a@example.org");
    expect(anna.telefon).toBe("0541 1");
    expect(bert.status).toBe("gewaehlt");
    expect(bert.ab).toBe("2026-11-01");
    expect(carla.status).toBe("ehemalig");
  });

  test("Gremien: laufende Mitgliedschaften je Person und die Gremien des Gebiets", () => {
    const teil = teilFuerGebiet(
      quellen([person("p-000001", "Anna Rat", ["Musterstadt"])], {
        portalNamen: { musterstadt: "Musterstadt", nordfriesland: "Amt Landschaft Sylt" },
        gremien: {
          musterstadt: [
            {
              id: "musterstadt:g1", name: "Rat der Stadt Musterstadt", art: "Rat", detail_url: null,
              vorsitz: "Jens Kruse", fraktionen: { CDU: 1 },
              mitglieder: [{ name: "Anna Rat", fraktion: "CDU", rolle: "Mitglied", person_ref: "p-000001" }],
            },
            {
              id: "musterstadt:g2", name: "Alter Ausschuss", art: "Ausschuss", detail_url: null, vorsitz: null,
              fraktionen: {}, aufgeloest: true,
              mitglieder: [{ name: "Anna Rat", fraktion: "CDU", rolle: "Mitglied", person_ref: "p-000001" }],
            },
            {
              id: "musterstadt:g3", name: "Leerer Ausschuss", art: "Ausschuss", detail_url: null, vorsitz: null,
              fraktionen: {}, mitglieder: [],
            },
          ],
          nordfriesland: [
            {
              id: "nordfriesland:g9", name: "Gemeindevertretung Beispielsand", art: "Rat", detail_url: null, vorsitz: null,
              fraktionen: {}, kommune: "Gemeinde Kampen",
              mitglieder: [{ name: "X", fraktion: null, rolle: null, person_ref: "p-000009" }],
            },
          ],
        },
      }),
      "osnabrueck",
      JETZT,
    );
    expect(teil.zeilen[0].gremien).toEqual(["musterstadt:g1"]);
    expect(teil.gremien).toEqual([
      {
        key: "musterstadt:g1", slug: "musterstadt", id: "musterstadt:g1", name: "Rat der Stadt Musterstadt",
        kommune: "Musterstadt", art: "Rat", vorsitz: "Jens Kruse", vorsitz_ref: null, mitglieder: 1,
      },
    ]);
  });

  test("Gremien: der Vorsitz verlinkt die Person, wenn sein Name genau ein Mitglied trifft", () => {
    const anna = { name: "Anna Rat", fraktion: "CDU", rolle: "Vorsitzende", person_ref: "p-000001" };
    const gremium = (id: string, mitglieder: (typeof anna)[]) => ({
      id, name: id, art: "Ausschuss", detail_url: null, vorsitz: "Anna Rat", fraktionen: {}, mitglieder,
    });
    const teil = teilFuerGebiet(
      quellen([person("p-000001", "Anna Rat", ["Musterstadt"])], {
        portalNamen: { musterstadt: "Musterstadt" },
        gremien: {
          musterstadt: [
            gremium("musterstadt:g1", [anna]),
            gremium("musterstadt:g2", [anna, { ...anna, person_ref: "p-000002" }]),
          ],
        },
      }),
      "osnabrueck",
      JETZT,
    );
    expect(teil.gremien.map((g) => g.vorsitz_ref)).toEqual(["p-000001", null]);
  });

  test("Veränderungen: nur das Gebiet und nur die letzten 45 Tage, neueste zuerst", () => {
    const ereignis = (id: string, kommune: string, tage: number) => ({
      id, erkannt: tageZurueck(tage), typ: "vorsitz" as const, person_id: "p-000001", name: "Anna",
      kommune, gremium: "Schulausschuss", gremium_art: "Ausschuss", alt: null, neu: "Vorsitz",
      text: "Vorsitz übernommen: Schulausschuss",
    });
    const teil = teilFuerGebiet(
      quellen([], {
        journal: {
          v: 1,
          laeufe: [{ run_ts: tageZurueck(9), anzahl: 3 }, { run_ts: tageZurueck(2), anzahl: 1 }],
          ereignisse: [
            ereignis("e1", "Musterstadt", 9),
            ereignis("e2", "Amt Landschaft Sylt", 2),
            ereignis("e3", "Melle", 2),
            ereignis("e4", "Musterstadt", 60),
          ],
        },
      }),
      "osnabrueck",
      JETZT,
    );
    expect(teil.veraenderungen.map((e) => e.id)).toEqual(["e3", "e1"]);
    expect(teil.geprueft).toBe(tageZurueck(2));
    expect(teil.erfasstSeit).toBe(tageZurueck(9));
  });

  test("Räte des Gebiets aus raete.json, ohne Datei keine", () => {
    const rat = (slug: string, kommune: string) => ({
      slug, stadt: kommune, kommune, gremium_id: "r1", name: `Rat ${kommune}`, sitze: 2,
      vorsitz: null, spitze: [], fraktionen: [{ key: "CDU", label: "CDU", sitze: 2 }],
      mitglieder: [], kuenftig: null,
    });
    const mit = teilFuerGebiet(
      quellen([], {
        raete: {
          v: 1, stand: tageZurueck(1),
          raete: {
            "melle:r1": rat("melle", "Melle"),
            "nordfriesland:r1": rat("nordfriesland", "Amt Landschaft Sylt"),
            // Gemeindevertretung eines Amtsportals: `kommune` ist die
            // Mitgliedsgemeinde, das Gebiet hängt am Portal (`stadt`).
            "nordfriesland:r2": { ...rat("nordfriesland", "Amt Landschaft Sylt"), kommune: "Gemeinde Kampen" },
          },
        },
      }),
      "osnabrueck",
      JETZT,
    );
    expect(mit.raete.map((r) => r.name)).toEqual(["Rat Melle"]);
    expect(teilFuerGebiet(quellen([]), "osnabrueck", JETZT).raete).toEqual([]);
  });
});

describe("aboGremiumFuerRat", () => {
  const rat = {
    slug: "lindental",
    stadt: "Samtgemeinde Lindental",
    kommune: null,
    gremium_id: "Samtgemeinderat",
    name: "Rat der Samtgemeinde",
  } as Rat;
  const eintrag: GremiumEintrag = {
    key: "lindental:Samtgemeinderat",
    slug: "lindental",
    id: "lindental:Samtgemeinderat",
    name: "Samtgemeinderat",
    kommune: "Samtgemeinde Lindental",
    art: null,
    vorsitz: null, vorsitz_ref: null,
    mitglieder: 30,
  };

  test("abonniert dasselbe Gremium unter demselben Namen wie die Gremiumsseite", () => {
    expect(aboGremiumFuerRat(rat, [eintrag])).toEqual({
      slug: "lindental",
      stadt: "Samtgemeinde Lindental",
      id: "lindental:Samtgemeinderat",
      name: "Samtgemeinderat",
      kommune: null,
    });
  });

  test("ohne Eintrag in gremien.json trägt das Abo den Namen aus raete.json", () => {
    expect(aboGremiumFuerRat({ ...rat, kommune: "Probehain" }, [])).toMatchObject({
      id: "lindental:Samtgemeinderat",
      name: "Rat der Samtgemeinde",
      kommune: "Probehain",
    });
  });
});
