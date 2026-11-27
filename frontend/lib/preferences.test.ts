import { describe, it, expect } from "vitest";
import { EMPTY_PREFERENCES, mergePreferences, parsePreferences } from "./preferences";

describe("parsePreferences", () => {
  it("übernimmt eine gültige Ausblend-Liste", () => {
    const raw = { hiddenStaedte: ["Musterstadt", "Melle"] };
    expect(parsePreferences(raw)).toEqual({
      hiddenStaedte: ["Musterstadt", "Melle"],
      gebiet: null,
      gebietKommunenStand: [],
      region: null,
      theme: null,
      textgroesse: null,
      heuteSpalte: null,
      mandSeite: null,
      mandZuletzt: [],
      mandAnsichten: [],
      aboArt: null,
      gebietAnsicht: null,
    });
  });

  it("liefert für Müll/undefined die leeren Prefs", () => {
    expect(parsePreferences(undefined)).toEqual(EMPTY_PREFERENCES);
    expect(parsePreferences(null)).toEqual(EMPTY_PREFERENCES);
    expect(parsePreferences("nope")).toEqual(EMPTY_PREFERENCES);
    expect(parsePreferences(42)).toEqual(EMPTY_PREFERENCES);
  });

  it("verwirft eine hiddenStaedte, die kein Array ist", () => {
    expect(parsePreferences({ hiddenStaedte: "Musterstadt" })).toEqual(EMPTY_PREFERENCES);
  });

  it("filtert Nicht-Strings und leere Einträge heraus und dedupliziert", () => {
    const raw = { hiddenStaedte: ["Musterstadt", "", "Musterstadt", 5, null, "  Melle  "] };
    expect(parsePreferences(raw).hiddenStaedte).toEqual(["Musterstadt", "Melle"]);
  });

  it("ignoriert unbekannte Zusatz-Felder", () => {
    const raw = { hiddenStaedte: ["Melle"], evil: "drop me" } as unknown;
    expect(parsePreferences(raw).hiddenStaedte).toEqual(["Melle"]);
  });

  it("übernimmt eine gespeicherte Gebiets-Auswahl", () => {
    const raw = { gebiet: ["Melle", "gemeinde:Probehain"], gebietKommunenStand: ["Melle"] };
    expect(parsePreferences(raw)).toEqual({
      hiddenStaedte: [],
      gebiet: ["Melle", "gemeinde:Probehain"],
      gebietKommunenStand: ["Melle"],
      region: null,
      theme: null,
      textgroesse: null,
      heuteSpalte: null,
      mandSeite: null,
      mandZuletzt: [],
      mandAnsichten: [],
      aboArt: null,
      gebietAnsicht: null,
    });
  });

  it("hält die leere Auswahl von 'nie gewählt' auseinander", () => {
    // [] = bewusst alles abgewählt, null/fehlend = nie gewählt. Beides darf sich
    // beim Parsen NICHT angleichen, daran hängt der Nachrück-Hinweis.
    expect(parsePreferences({ gebiet: [] }).gebiet).toEqual([]);
    expect(parsePreferences({ gebiet: null }).gebiet).toBeNull();
    expect(parsePreferences({}).gebiet).toBeNull();
  });

  it("verwirft ein gebiet, das kein Array ist", () => {
    expect(parsePreferences({ gebiet: "Melle" }).gebiet).toBeNull();
    expect(parsePreferences({ gebiet: 7 }).gebiet).toBeNull();
  });

  it("bereinigt gebiet und gebietKommunenStand wie die Ausblend-Liste", () => {
    const raw = { gebiet: ["Melle", "", "Melle", 5], gebietKommunenStand: [1, "Melle"] };
    expect(parsePreferences(raw).gebiet).toEqual(["Melle"]);
    expect(parsePreferences(raw).gebietKommunenStand).toEqual(["Melle"]);
  });
});

describe("parsePreferences — das Gebiet des Umschalters", () => {
  it("übernimmt einen bekannten Gebiets-Schlüssel", () => {
    expect(parsePreferences({ region: "sh" }).region).toBe("sh");
    expect(parsePreferences({ region: "emsland" }).region).toBe("emsland");
  });

  it("liest ein Bestandsprofil ohne das Feld als „nie gewählt“", () => {
    // Rückwärtskompatibilität: `null` heißt „noch nie beantwortet" und ist
    // genau die Bedingung für die einmalige Frage. Es darf NICHT als Fehler
    // gelten und auch nicht still zu Osnabrück werden — sonst bekäme niemand
    // die Frage jemals zu sehen.
    expect(parsePreferences({ gebiet: ["Melle"] }).region).toBeNull();
    expect(EMPTY_PREFERENCES.region).toBeNull();
  });

  it("verwirft einen unbekannten Wert, statt ihn zu übernehmen", () => {
    for (const wert of ["nordfriesland", "", 7, {}, ["sh"]]) {
      expect(parsePreferences({ region: wert }).region, String(wert)).toBeNull();
    }
  });

  it("fällt bei einem entfernten Gebiet samt dessen Auswahl auf das Standard-Gebiet zurück", () => {
    // `altgebiet` gab es früher. Bliebe die Auswahl stehen, zählte sie im
    // Standard-Gebiet als „bewusst alles abgewählt“ und die App stünde leer da.
    const p = parsePreferences({ region: "altgebiet", gebiet: ["Stadt Ahornfeld"] });
    expect(p.region).toBeNull();
    expect(p.gebiet).toBeNull();
  });

  it("behält die Auswahl bei einem bekannten oder fehlenden Gebiet", () => {
    expect(parsePreferences({ region: "sh", gebiet: ["Gemeinde Sylt"] }).gebiet).toEqual(["Gemeinde Sylt"]);
    expect(parsePreferences({ gebiet: ["Melle"] }).gebiet).toEqual(["Melle"]);
  });
});

describe("parsePreferences — die Ansicht (Farbschema und Textgröße)", () => {
  it("übernimmt gültige Werte", () => {
    const prefs = parsePreferences({ theme: "dark", textgroesse: "sehr-gross" });
    expect(prefs.theme).toBe("dark");
    expect(prefs.textgroesse).toBe("sehr-gross");
  });

  it("liest ein Bestandsprofil ohne die Felder als „nie gewählt“", () => {
    // Nicht still auf „auto"/„normal" defaulten: sonst sähe ein leeres Konto
    // aus wie eine bewusste Wahl und überschriebe beim ersten Login die
    // Einstellung, die dieses Gerät schon kennt.
    expect(parsePreferences({ gebiet: ["Melle"] }).theme).toBeNull();
    expect(parsePreferences({ gebiet: ["Melle"] }).textgroesse).toBeNull();
  });

  it("verwirft unbekannte Werte", () => {
    for (const wert of ["DARK", "neon", "riesig", 7, {}]) {
      const prefs = parsePreferences({ theme: wert, textgroesse: wert });
      expect(prefs.theme, String(wert)).toBeNull();
      expect(prefs.textgroesse, String(wert)).toBeNull();
    }
  });
});

describe("mergePreferences — Speichern über den Bestand", () => {
  const bestand = {
    ...EMPTY_PREFERENCES,
    hiddenStaedte: ["Melle"],
    gebiet: ["Bramsche"],
    gebietKommunenStand: ["Bramsche", "Melle"],
    region: "osnabrueck" as const,
    theme: "dark" as const,
    textgroesse: "gross" as const,
  };
  const ALLE = Object.keys(EMPTY_PREFERENCES) as (keyof typeof EMPTY_PREFERENCES)[];

  it("ein Speichern nur der Ansicht lässt die Kommunen-Auswahl stehen", () => {
    // Die Falle, die das Feld-für-Feld-Speichern verhindert: Wer vor dem
    // Laden des Profils oder in einem alten Tab die Textgröße ändert, darf
    // damit nicht die gespeicherte Kommunen-Auswahl überschreiben.
    const neu = { ...EMPTY_PREFERENCES, textgroesse: "sehr-gross" as const };
    const merged = mergePreferences(bestand, neu, ["theme", "textgroesse"]);
    expect(merged.gebiet).toEqual(["Bramsche"]);
    expect(merged.gebietKommunenStand).toEqual(["Bramsche", "Melle"]);
    expect(merged.textgroesse).toBe("sehr-gross");
    expect(merged.theme).toBe("dark");
  });

  it("ein Speichern nur des Gebiets lässt die gespeicherte Ansicht stehen", () => {
    const neu = { ...EMPTY_PREFERENCES, gebiet: ["Bramsche", "Melle"] };
    const merged = mergePreferences(bestand, neu, ["gebiet", "gebietKommunenStand", "region"]);
    expect(merged.theme).toBe("dark");
    expect(merged.textgroesse).toBe("gross");
    expect(merged.gebiet).toEqual(["Bramsche", "Melle"]);
  });

  it("eine neue Wahl ersetzt die gespeicherte", () => {
    const neu = { ...bestand, theme: "light" as const, textgroesse: "kleiner" as const };
    const merged = mergePreferences(bestand, neu, ALLE);
    expect(merged.theme).toBe("light");
    expect(merged.textgroesse).toBe("kleiner");
  });

  it("ein mitgeschicktes `gebiet: null` ist ein echter Wert, anders als die Ansicht", () => {
    // `gebiet: null` heißt „nie gewählt" (etwa nach einem Gebietswechsel) und
    // wird übernommen. Region und Ansicht gehen dagegen nie auf null zurück.
    const merged = mergePreferences(bestand, EMPTY_PREFERENCES, ALLE);
    expect(merged.gebiet).toBeNull();
    expect(merged.region).toBe("osnabrueck");
    expect(merged.theme).toBe("dark");
    expect(merged.hiddenStaedte).toEqual(["Melle"]);
  });
});

describe("Profilfeld heuteSpalte (Seitenspalte auf Heute)", () => {
  it("übernimmt Reihenfolge und Ausgeblendetes als bereinigte Listen", () => {
    expect(
      parsePreferences({
        heuteSpalte: { reihenfolge: ["sitzungen", " themen ", 7, "sitzungen"], ausgeblendet: ["personen"] },
      }).heuteSpalte
    ).toEqual({ reihenfolge: ["sitzungen", "themen"], ausgeblendet: ["personen"] });
  });

  it("reicht den offenen Kasten des Akkordeons durch, Müll fällt weg", () => {
    expect(
      parsePreferences({ heuteSpalte: { reihenfolge: ["themen"], ausgeblendet: [], offen: "sitzungen" } }).heuteSpalte
    ).toEqual({ reihenfolge: ["themen"], ausgeblendet: [], offen: "sitzungen" });
    expect(
      parsePreferences({ heuteSpalte: { reihenfolge: ["themen"], ausgeblendet: [], offen: 7 } }).heuteSpalte
    ).toEqual({ reihenfolge: ["themen"], ausgeblendet: [] });
  });

  it("die Kacheln der Mandatsträger-Seite bekommen kein `offen`", () => {
    expect(
      parsePreferences({ mandSeite: { reihenfolge: ["raete"], ausgeblendet: [], kachel: null, offen: "raete" } })
        .mandSeite
    ).toEqual({ reihenfolge: ["raete"], ausgeblendet: [], kachel: null });
  });

  it("lässt Kästen stehen, die diese Fassung noch nicht kennt", () => {
    // Die Kasten-Ids prüft erst der Client (lib/heute-spalte): ein Rollback
    // löschte sonst still die Wahl, die eine neuere Fassung gespeichert hat.
    expect(
      parsePreferences({ heuteSpalte: { reihenfolge: ["wetter"], ausgeblendet: [] } }).heuteSpalte
    ).toEqual({ reihenfolge: ["wetter"], ausgeblendet: [] });
  });

  it("fehlend oder kaputt heißt „nie angepasst“", () => {
    expect(parsePreferences({ gebiet: ["Melle"] }).heuteSpalte).toBeNull();
    expect(parsePreferences({ heuteSpalte: "themen" }).heuteSpalte).toBeNull();
    expect(parsePreferences({ heuteSpalte: { reihenfolge: "themen" } }).heuteSpalte).toBeNull();
    expect(EMPTY_PREFERENCES.heuteSpalte).toBeNull();
  });

  it("ein Speichern anderer Felder lässt die Spalte stehen, eine neue Wahl ersetzt sie", () => {
    const spalte = { reihenfolge: ["sitzungen", "themen", "personen"], ausgeblendet: ["personen"] };
    const bestand = { ...EMPTY_PREFERENCES, gebiet: ["Melle"], heuteSpalte: spalte };
    const nurAnsicht = mergePreferences(bestand, { ...EMPTY_PREFERENCES, theme: "dark" }, ["theme", "textgroesse"]);
    expect(nurAnsicht.heuteSpalte).toEqual(spalte);

    const neu = { reihenfolge: ["themen", "personen", "sitzungen"], ausgeblendet: [] };
    const gespeichert = mergePreferences(bestand, { ...EMPTY_PREFERENCES, heuteSpalte: neu }, ["heuteSpalte"]);
    expect(gespeichert.heuteSpalte).toEqual(neu);
    expect(gespeichert.gebiet).toEqual(["Melle"]);
  });

  it("ein mitgeschicktes null leert das Feld nicht", () => {
    // Wie die Ansicht: „Standard wiederherstellen" schreibt den Standard
    // ausdrücklich, ein leeres Feld heißt immer „nie angepasst".
    const spalte = { reihenfolge: ["sitzungen", "themen", "personen"], ausgeblendet: [] };
    const bestand = { ...EMPTY_PREFERENCES, heuteSpalte: spalte };
    expect(mergePreferences(bestand, EMPTY_PREFERENCES, ["heuteSpalte"]).heuteSpalte).toEqual(spalte);
  });
});

describe("Profilfelder der Mandatsträger-Seite", () => {
  it("parst Kacheln, Zuletzt angesehen und eigene Ansichten und siebt Müll aus", () => {
    const p = parsePreferences({
      mandSeite: { reihenfolge: ["raete", 3, "raete"], ausgeblendet: [], kachel: "raete" },
      mandZuletzt: [{ id: "p-abc123", am: "2026-10-07T10:00:00Z" }, { id: "../x", am: "x" }, "p-1"],
      mandAnsichten: [
        { id: "a1", name: "CDU im Kreis", query: "fraktion=CDU", erstellt: "2026-10-01T00:00:00Z" },
        { id: "a2", name: "", query: "x" },
      ],
    });
    expect(p.mandSeite).toEqual({ reihenfolge: ["raete"], ausgeblendet: [], kachel: "raete" });
    expect(p.mandZuletzt).toEqual([{ id: "p-abc123", am: "2026-10-07T10:00:00Z" }]);
    expect(p.mandAnsichten).toEqual([
      { id: "a1", name: "CDU im Kreis", query: "fraktion=CDU", erstellt: "2026-10-01T00:00:00Z" },
    ]);
    expect(EMPTY_PREFERENCES.mandSeite).toBeNull();
  });

  it("Listen gelten, wenn gesendet (auch leer), die Seite fällt nie auf null zurück", () => {
    const ansicht = { id: "a1", name: "A", query: "amt=1", erstellt: "2026-10-01T00:00:00Z" };
    const seite = { reihenfolge: ["raete"], ausgeblendet: [], kachel: null };
    const bestand = { ...EMPTY_PREFERENCES, mandAnsichten: [ansicht], mandSeite: seite };
    expect(mergePreferences(bestand, EMPTY_PREFERENCES, ["mandZuletzt"]).mandAnsichten).toEqual([ansicht]);
    expect(mergePreferences(bestand, EMPTY_PREFERENCES, ["mandAnsichten"]).mandAnsichten).toEqual([]);
    expect(mergePreferences(bestand, EMPTY_PREFERENCES, ["mandSeite"]).mandSeite).toEqual(seite);
  });
});

it("Zuletzt angesehen: zwei Tabs verlieren einander nichts, die jüngere Zeit gewinnt", () => {
  const bestand = {
    ...EMPTY_PREFERENCES,
    mandZuletzt: [{ id: "p-aaaaaa", am: "2026-10-07T10:00:00Z" }, { id: "p-bbbbbb", am: "2026-10-07T09:00:00Z" }],
  };
  const veralteterTab = {
    ...EMPTY_PREFERENCES,
    mandZuletzt: [{ id: "p-cccccc", am: "2026-10-07T11:00:00Z" }, { id: "p-bbbbbb", am: "2026-10-07T08:00:00Z" }],
  };
  expect(mergePreferences(bestand, veralteterTab, ["mandZuletzt"]).mandZuletzt).toEqual([
    { id: "p-cccccc", am: "2026-10-07T11:00:00Z" },
    { id: "p-aaaaaa", am: "2026-10-07T10:00:00Z" },
    { id: "p-bbbbbb", am: "2026-10-07T09:00:00Z" },
  ]);
});


describe("Zuletzt gewählte Abo-Art", () => {
  it("parst die Art als kurzen Text, Müll wird zu „nie gewählt“", () => {
    expect(parsePreferences({ aboArt: "themen" }).aboArt).toBe("themen");
    expect(parsePreferences({ aboArt: "" }).aboArt).toBeNull();
    expect(parsePreferences({ aboArt: 3 }).aboArt).toBeNull();
    expect(EMPTY_PREFERENCES.aboArt).toBeNull();
  });

  it("ein Speichern anderer Felder lässt die gewählte Art stehen", () => {
    const bestand = { ...EMPTY_PREFERENCES, aboArt: "themen" };
    expect(mergePreferences(bestand, EMPTY_PREFERENCES, ["mandSeite"]).aboArt).toBe("themen");
    expect(mergePreferences(bestand, { ...EMPTY_PREFERENCES, aboArt: "personen" }, ["aboArt"]).aboArt).toBe("personen");
  });
});

describe("Ansicht im Fenster „Mein Gebiet“", () => {
  it("parst nur bekannte Ansichten, alles andere heißt „nie gewählt“", () => {
    expect(parsePreferences({ gebietAnsicht: "karte" }).gebietAnsicht).toBe("karte");
    expect(parsePreferences({ gebietAnsicht: "tabelle" }).gebietAnsicht).toBeNull();
    expect(EMPTY_PREFERENCES.gebietAnsicht).toBeNull();
  });

  it("ein Speichern anderer Felder lässt die gewählte Ansicht stehen", () => {
    const bestand = { ...EMPTY_PREFERENCES, gebietAnsicht: "karte" as const };
    expect(mergePreferences(bestand, EMPTY_PREFERENCES, ["aboArt"]).gebietAnsicht).toBe("karte");
    expect(
      mergePreferences(bestand, { ...EMPTY_PREFERENCES, gebietAnsicht: "liste" }, ["gebietAnsicht"]).gebietAnsicht
    ).toBe("liste");
  });
});
