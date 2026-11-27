import { describe, it, expect } from "vitest";
import {
  anzeigeName,
  istAmtierend,
  istGewaehlt,
  personenListe,
  searchPersonIndex,
  unterscheidungen,
  type PersonIndexEntry,
} from "./personen";

// Die drei Befunde des Testers zur Mandatsträger-LISTE (das Dossier war jeweils
// schon in Ordnung — genau darum fiel der Widerspruch auf).

function IX(over: Partial<PersonIndexEntry> = {}): PersonIndexEntry {
  return {
    canonical_id: "p-aaaaaa",
    name: "Anna Weber",
    fraktionen: ["CDU"],
    kommunen: ["Melle"],
    hat_foto: false,
    ...over,
  };
}

// --- Befund 2: der Titel fehlte in der Liste -------------------------------
describe("anzeigeName", () => {
  const wolters = IX({
    canonical_id: "p-00000000c1a9",
    name: "Heinrich Wolters",
    titel: "Dr. h. c.",
    kommunen: ["Musterstadt"],
  });

  it("setzt den Titel vor den Namen — wie im Dossier", () => {
    expect(anzeigeName(wolters)).toBe("Dr. h. c. Heinrich Wolters");
  });

  it("bleibt beim blossen Namen, wenn es keinen Titel gibt", () => {
    expect(anzeigeName(IX())).toBe("Anna Weber");
    expect(anzeigeName(IX({ titel: null }))).toBe("Anna Weber");
  });

  it("findet die Person auch ueber ihren Titel („Dr. Wolters“)", () => {
    expect(searchPersonIndex([wolters], "Dr. Wolters")).toEqual([wolters]);
    expect(personenListe([wolters], { query: "Dr. Wolters" })).toEqual([wolters]);
  });

  it("sucht weiterhin ueber mehrere Felder hinweg", () => {
    // Jedes Wort der Eingabe muss irgendwo sitzen — Name, Fraktion, Kommune.
    expect(personenListe([IX()], { query: "Weber CDU" })).toHaveLength(1);
    expect(personenListe([IX()], { query: "Weber SPD" })).toHaveLength(0);
  });
});

// --- Befund 3: die Liste mischte Historie und Gegenwart --------------------
describe("istAmtierend", () => {
  it("nimmt einen Alt-Index ohne das Feld als amtierend an", () => {
    // Rueckwaertskompatibel: solange der woechentliche Job das Feld nicht
    // geschrieben hat, verhaelt sich die Liste wie bisher.
    expect(istAmtierend(IX())).toBe(true);
  });

  it("liest das Feld, wenn es da ist", () => {
    expect(istAmtierend(IX({ aktuell: true }))).toBe(true);
    expect(istAmtierend(IX({ aktuell: false }))).toBe(false);
  });
});

// --- Nach der Kommunalwahl: gewählt, noch nicht im Amt ----------------------
describe("istGewaehlt", () => {
  it("erkennt die Erstgewählte an ihrem künftigen Beginn", () => {
    expect(istGewaehlt(IX({ aktuell: false, ab: "2026-11-01" }))).toBe(true);
  });

  it("gilt nicht für Ehemalige, Amtierende und einen Alt-Index", () => {
    expect(istGewaehlt(IX({ aktuell: false }))).toBe(false);
    expect(istGewaehlt(IX({ aktuell: true }))).toBe(false);
    expect(istGewaehlt(IX())).toBe(false);
  });
});

describe("personenListe: Amtsstand", () => {
  const poetterAktuell = IX({
    canonical_id: "p-bd1d84a268f2", name: "Gesa Tiedemann",
    kommunen: ["Musterstadt"], aktuell: true, gremien: 34,
  });
  const poetterEhemalig = IX({
    canonical_id: "p-5f026ed0be4b", name: "Gesa Tiedemann",
    kommunen: ["Musterstadt"], aktuell: false, gremien: 0,
  });
  const index = [poetterAktuell, poetterEhemalig];

  it("zeigt standardmaessig nur Amtierende", () => {
    expect(personenListe(index, {}).map((p) => p.canonical_id)).toEqual([
      "p-bd1d84a268f2",
    ]);
  });

  it("zeigt Gewählte schon vor dem Amtsantritt, damit Liste und Zahl übereinstimmen", () => {
    const gewaehlt = IX({ canonical_id: "p-c0ffee000001", name: "Dora Gewählt",
      kommunen: ["Musterstadt"], aktuell: false, ab: "2026-11-01" });
    expect(personenListe([...index, gewaehlt], {}).map((p) => p.canonical_id).sort()).toEqual([
      "p-bd1d84a268f2", "p-c0ffee000001",
    ]);
  });

  it("blendet Ehemalige auf Wunsch ein", () => {
    expect(personenListe(index, { mitEhemaligen: true })).toHaveLength(2);
  });

  it("laesst Ehemalige auch bei einer Suche weg, bis man sie einblendet", () => {
    expect(personenListe(index, { query: "Tiedemann" })).toHaveLength(1);
    expect(personenListe(index, { query: "Tiedemann", mitEhemaligen: true })).toHaveLength(2);
  });
});

// --- Befund 3, Rest: zwei optisch gleiche Zeilen ---------------------------
describe("unterscheidungen", () => {
  it("kennzeichnet gleichnamige Eintraege derselben Kommune", () => {
    const a = IX({ canonical_id: "p-1", name: "Gesa Tiedemann", kommunen: ["Musterstadt"], gremien: 34 });
    const b = IX({ canonical_id: "p-2", name: "Gesa Tiedemann", kommunen: ["Musterstadt"], gremien: 2 });
    const m = unterscheidungen([a, b]);
    expect(m.get("p-1")).toBe("34 Gremien");
    expect(m.get("p-2")).toBe("2 Gremien");
  });

  it("sagt nichts bei eindeutigen Namen", () => {
    const a = IX({ canonical_id: "p-1", name: "Anna Weber", gremien: 3 });
    const b = IX({ canonical_id: "p-2", name: "Bert Meyer", gremien: 1 });
    expect(unterscheidungen([a, b]).size).toBe(0);
  });

  it("schweigt, wenn das Merkmal nichts unterscheidet", () => {
    // Zwei gleiche Zahlen helfen niemandem — dann lieber kein Zusatz.
    const a = IX({ canonical_id: "p-1", name: "Anna Weber", gremien: 2 });
    const b = IX({ canonical_id: "p-2", name: "Anna Weber", gremien: 2 });
    expect(unterscheidungen([a, b]).size).toBe(0);
    // Und ebenso bei einem Alt-Index ohne das Feld.
    const c = IX({ canonical_id: "p-3", name: "Anna Weber" });
    const d = IX({ canonical_id: "p-4", name: "Anna Weber" });
    expect(unterscheidungen([c, d]).size).toBe(0);
  });

  it("nennt den Singular korrekt", () => {
    const a = IX({ canonical_id: "p-1", name: "Anna Weber", gremien: 1 });
    const b = IX({ canonical_id: "p-2", name: "Anna Weber", gremien: 4 });
    expect(unterscheidungen([a, b]).get("p-1")).toBe("1 Gremium");
  });
});

// --- Die Mandatsträgerliste gehört zum aktiven Gebiet ----------------------
describe("personenListe — Gebiet des Umschalters", () => {
  const melle = IX({ canonical_id: "p-melle1", kommunen: ["Melle"] });
  const lindenstadt = IX({
    canonical_id: "p-lindenstadt1",
    name: "Bernd Weidmann",
    kommunen: ["Gemeinde Sylt"],
  });
  const eichendorf = IX({
    canonical_id: "p-quaken1",
    name: "Clara Meyer",
    kommunen: ["Gemeinde Berge"],
  });

  it("zeigt nur Mandatsträger des aktiven Gebiets", () => {
    expect(
      personenListe([melle, lindenstadt], { region: "osnabrueck" }).map((p) => p.canonical_id)
    ).toEqual(["p-melle1"]);
    expect(
      personenListe([melle, lindenstadt], { region: "sh" }).map((p) => p.canonical_id)
    ).toEqual(["p-lindenstadt1"]);
  });

  it("gilt auch dann, wenn die Kommunen-Auswahl aufgehoben ist", () => {
    // Die Pille „Alle Kommunen" hebt das persönliche Gebiet auf. Sie darf nicht
    // zugleich die Gebietsgrenze aufheben — sonst stünden Nordfriesen in der
    // Liste eines Osnabrücker Redakteurs.
    expect(
      personenListe([melle, lindenstadt], { gebiet: undefined, region: "osnabrueck" })
    ).toHaveLength(1);
  });

  it("übersetzt den Kommunennamen in seine Facette", () => {
    // „Gemeinde Berge" ist ein Mitgliedsname; sein Gebiet hängt an der Facette
    // „Samtgemeinde Fürstenau" (Namensraum-Falle, s. lib/filter-sort).
    expect(personenListe([eichendorf], { region: "osnabrueck" })).toHaveLength(1);
    expect(personenListe([eichendorf], { region: "sh" })).toHaveLength(0);
  });

  it("lässt ohne Gebietsangabe alles stehen", () => {
    expect(personenListe([melle, lindenstadt], {})).toHaveLength(2);
  });

  it("wirkt zusammen mit der Kommunen-Auswahl, nicht statt ihrer", () => {
    const gebiet = new Set(["Melle"]);
    expect(
      personenListe([melle, lindenstadt, eichendorf], { gebiet, region: "osnabrueck" }).map(
        (p) => p.canonical_id
      )
    ).toEqual(["p-melle1"]);
  });
});
