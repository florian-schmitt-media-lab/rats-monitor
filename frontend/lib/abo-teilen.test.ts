import { describe, it, expect } from "vitest";
import {
  abweichungsHinweis,
  aboGebietFuer,
  alsGebiet,
  alsListe,
  gebietWeichtAb,
  gebietsLabel,
  gebietsName,
  istGeteilt,
  ohneEigene,
  normalisiereGebiet,
  normalisiereGeteilteThemen,
  normalisiereGeteiltesThema,
  standSatz,
  type GeteiltesThema,
} from "./abo-teilen";

describe("normalisiereGebiet", () => {
  it("unterscheidet 'nie gewählt' von 'alles abgewählt'", () => {
    // Der ganze Grund für die drei Zustände: null heißt alle, [] heißt keine.
    expect(normalisiereGebiet(null)).toBeNull();
    expect(normalisiereGebiet(undefined)).toBeNull();
    expect(normalisiereGebiet([])).toEqual([]);
  });

  it("behält die Auswahl inklusive Präfix", () => {
    expect(normalisiereGebiet(["Melle", "gemeinde:Probehain"])).toEqual([
      "Melle",
      "gemeinde:Probehain",
    ]);
  });

  it("wirft Müll weg statt zu werfen", () => {
    expect(normalisiereGebiet([1, null, "Melle", ""])).toEqual(["Melle"]);
    expect(normalisiereGebiet("kaputt")).toBeNull();
  });
});

describe("istGeteilt", () => {
  it("hält ein fehlendes Feld für privat", () => {
    // Alt-Abos wurden ohne Sichtbarkeitsfrage angelegt.
    expect(istGeteilt({ })).toBe(false);
    expect(istGeteilt(null)).toBe(false);
    expect(istGeteilt({ geteilt: true })).toBe(true);
  });
});

describe("normalisiereGeteiltesThema", () => {
  it("liest die Dienst-Antwort", () => {
    const t = normalisiereGeteiltesThema({
      id: "a1",
      titel: "Freibad",
      satz: "Was wird aus dem Freibad?",
      gebiet: ["Melle"],
      letzter_lauf: { stand: "2026-08-10T06:00:00Z", treffer: [{ id: "x" }, { id: "y" }] },
    });

    expect(t.titel).toBe("Freibad");
    expect(t.gebiet).toEqual(["Melle"]);
    expect(t.letzterLauf).toEqual({ stand: "2026-08-10T06:00:00Z", treffer: 2 });
  });

  it("verträgt ein Thema ohne Lauf", () => {
    const t = normalisiereGeteiltesThema({ id: "a1", titel: "X" });
    expect(t.letzterLauf).toBeNull();
    expect(t.gebiet).toBeNull();
  });

  it("nimmt die Liste direkt oder unter themen", () => {
    expect(normalisiereGeteilteThemen({ themen: [{ id: "a" }] })).toHaveLength(1);
    expect(normalisiereGeteilteThemen([{ id: "a" }])).toHaveLength(1);
    expect(normalisiereGeteilteThemen(null)).toEqual([]);
  });
});

describe("gebietWeichtAb", () => {
  it("ignoriert die Reihenfolge", () => {
    expect(gebietWeichtAb(["Melle", "Bramsche"], ["Bramsche", "Melle"])).toBe(false);
  });

  it("meldet eine echte Abweichung", () => {
    expect(gebietWeichtAb(["Melle"], ["Melle", "Bramsche"])).toBe(true);
  });

  it("hält 'alle' und 'keine' auseinander", () => {
    expect(gebietWeichtAb(null, null)).toBe(false);
    expect(gebietWeichtAb(null, [])).toBe(true);
    expect(gebietWeichtAb([], null)).toBe(true);
  });
});

describe("abweichungsHinweis", () => {
  it("schweigt, solange nichts abweicht", () => {
    expect(abweichungsHinweis(["Melle"], ["Melle"])).toBeNull();
  });

  it("erklärt die Abweichung ohne Em-Dash", () => {
    const s = abweichungsHinweis(["Melle"], null)!;
    expect(s).toContain("weicht von deinem Gebiet ab");
    expect(s).not.toContain("—");
  });
});

describe("gebietsLabel / gebietsName", () => {
  it("benennt die drei Zustände", () => {
    expect(gebietsLabel(null)).toBe("alle Kommunen");
    expect(gebietsLabel([])).toBe("keine Kommune");
    expect(gebietsLabel(["Melle"])).toBe("Melle");
  });

  it("fasst mehrere zusammen", () => {
    expect(gebietsLabel(["Melle", "Bramsche", "Belm"])).toBe("Melle und 2 weitere");
  });

  it("streift das gemeinde-Präfix ab", () => {
    expect(gebietsName("gemeinde:Probehain")).toBe("Probehain");
    expect(gebietsName("Samtgemeinde Lindental")).toBe("Samtgemeinde Lindental");
    expect(gebietsLabel(["gemeinde:Probehain"])).toBe("Probehain");
  });
});

describe("standSatz", () => {
  it("nennt Treffer und Stand", () => {
    expect(
      standSatz({
        id: "a", titel: "X", satz: "", gebiet: null,
        letzterLauf: { stand: "2026-08-10T06:00:00Z", treffer: 3 },
      })
    ).toBe("3 Treffer, Stand 10.08.2026");
  });

  it("wählt den Singular", () => {
    expect(
      standSatz({
        id: "a", titel: "X", satz: "", gebiet: null,
        letzterLauf: { stand: null, treffer: 1 },
      })
    ).toBe("1 Treffer");
  });

  it("sagt es offen, wenn noch nichts gelaufen ist", () => {
    expect(
      standSatz({ id: "a", titel: "X", satz: "", gebiet: null, letzterLauf: null })
    ).toBe("Noch kein Lauf");
  });
});

describe("alsGebiet / alsListe", () => {
  it("brückt zwischen Liste und Set", () => {
    expect(alsGebiet(["Melle", "Bramsche"])).toEqual(new Set(["Melle", "Bramsche"]));
    expect(alsGebiet(null)).toBeNull();
    expect(alsListe(new Set(["Melle", "Bramsche"]))).toEqual(["Bramsche", "Melle"]);
    expect(alsListe(null)).toBeNull();
  });

  it("sortiert die Liste für einen stabilen Speicherstand", () => {
    // Ein Set hat keine verlässliche Reihenfolge. Ungeordnet gespeichert
    // schriebe jede Runde eine „andere" Auswahl in den Bucket.
    expect(alsListe(new Set(["c", "a", "b"]))).toEqual(["a", "b", "c"]);
  });
});

describe("ohneEigene", () => {
  const thema = (id: string): GeteiltesThema => ({
    id, titel: id, satz: "", gebiet: null, letzterLauf: null,
  });

  it("nimmt die eigenen Themen aus der Redaktions-Liste", () => {
    // Sie stehen schon einen Abschnitt darüber, und „übernehmen" böte an,
    // sich selbst zu kopieren.
    expect(ohneEigene([thema("a"), thema("b")], ["a"]).map((t) => t.id)).toEqual(["b"]);
  });

  it("lässt fremde Themen stehen", () => {
    expect(ohneEigene([thema("a")], []).map((t) => t.id)).toEqual(["a"]);
  });
});

describe("aboGebietFuer — das Abo erbt die Gebietsgrenze", () => {
  it("lässt im Standard-Gebiet alles beim Alten", () => {
    // Osnabrück ist der Auffang-Topf: Was in keiner Gebietsliste steht, gehört
    // dorthin. Eine endliche Kommunenliste gibt es also gar nicht — `null`
    // („alle") bleibt dort die einzig richtige Antwort, und der Bestand ändert
    // sich durch dieses Feature um kein Byte.
    expect(aboGebietFuer(null, "osnabrueck")).toBeNull();
    expect(aboGebietFuer(null, undefined)).toBeNull();
  });

  it("schickt in einem aufgezählten Gebiet dessen Kommunen statt „alle“", () => {
    // Der Redakteur meint „alle MEINE Kommunen". Ohne diese Übersetzung stünde
    // beim Abo-Dienst `null` = alle Kommunen ÜBERHAUPT — und ein Thema aus
    // Nordfriesland lieferte Osnabrücker Vorlagen per Mail.
    const sh = aboGebietFuer(null, "sh");
    expect(sh).toContain("Gemeinde Sylt");
    expect(sh).toContain("Amt Landschaft Sylt");
    expect(sh).not.toContain("Melle");
    expect(sh).toEqual([...(sh ?? [])].sort());
  });

  it("lässt eine ausdrückliche Auswahl unangetastet", () => {
    // Sie enthält durch die Gebietsfilterung ohnehin nur Kommunen der aktiven
    // Region — hier noch einmal einzugreifen hiesse, die Wahl zu überschreiben.
    expect(aboGebietFuer(new Set(["Melle"]), "osnabrueck")).toEqual(["Melle"]);
    expect(aboGebietFuer(new Set(["Stadt Lindenstadt"]), "sh")).toEqual(["Stadt Lindenstadt"]);
  });

  it("hält „bewusst alles abgewählt“ von „nie gewählt“ auseinander", () => {
    // `[]` ist eine Aussage, kein fehlender Wert: Es darf nicht zur vollen
    // Gebietsliste aufgeblasen werden.
    expect(aboGebietFuer(new Set<string>(), "sh")).toEqual([]);
  });
});
