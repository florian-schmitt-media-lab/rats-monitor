import { describe, expect, it } from "vitest";
import { normalisiereAbos } from "./abo";
import {
  aboFuerPerson,
  baender,
  beobachtetePersonen,
  beobachtetePersonIds,
  sortiereBeobachtete,
  ruhigSeitSatz,
  rueckwegText,
  teileNachUngelesen,
} from "./beobachtet";

// Rohantworten wie sie der Abo-Dienst schickt (GET /abos) — beide Sorten in
// einer Liste, Alt-Abos ohne `typ`.
function dienstAntwort(...abos: Record<string, unknown>[]) {
  return normalisiereAbos({ abos });
}

const PERSON = {
  id: "a1",
  typ: "person",
  titel: "Anne Probst",
  person_id: "p-anne",
  name: "Anne Probst",
  nachname: "Probst",
  kommunen: ["Melle"],
  ausloeser: { dokumente: true, stammdaten: true },
  email: "a.muster@redaktion.example",
  rhythmus: "taeglich",
  erstellt: "2026-07-14T09:00:00+00:00",
  aktiv: true,
};

describe("beobachtetePersonIds", () => {
  it("nennt die Personen der eigenen Personen-Abos", () => {
    const abos = dienstAntwort(
      PERSON,
      { ...PERSON, id: "a2", person_id: "p-heiner", name: "Heiner Bergmann" },
      // Ein Themen-Abo hat keine Person und darf hier nicht auftauchen.
      { id: "t1", titel: "Freibad", email: "a.muster@redaktion.example" }
    );

    expect(beobachtetePersonIds(abos)).toEqual(new Set(["p-anne", "p-heiner"]));
  });

  it("zählt ein abbestelltes Abo nicht als beobachtet", () => {
    // Es liegt weiter im Speicher, meldet aber nichts mehr. Eine Glocke daran
    // wäre ein Versprechen, das niemand einlöst.
    const abos = dienstAntwort({ ...PERSON, aktiv: false });

    expect(beobachtetePersonIds(abos).size).toBe(0);
  });
});

// Der Zustell-Lauf hängt jede verschickte Meldung ans Abo (abo_person.
// meldungen_aus_nachrichten). `gemeldet_am` ist der Zustell-Zeitpunkt, nicht
// das Datum des Dokuments — ein Stammdaten-Ereignis hat gar keines.
const JETZT = new Date("2026-08-12T09:00:00Z");

function meldung(over: Record<string, unknown> = {}) {
  return {
    id: "melle:9",
    art: "dokument",
    titel: "Niederschrift: Rat der Stadt Melle, 04.08.2026",
    text: null,
    stadt: "Melle",
    gemeldet_am: "2026-08-04T04:30:00+00:00",
    ...over,
  };
}

describe("baender", () => {
  it("fasst mehrere Nennungen zu einem Satz zusammen", () => {
    const [abo] = dienstAntwort({
      ...PERSON,
      meldungen: [
        meldung(),
        meldung({ id: "melle:10", gemeldet_am: "2026-08-06T04:30:00+00:00" }),
        meldung({ id: "melle:11", gemeldet_am: "2026-08-11T04:30:00+00:00" }),
      ],
    });

    expect(baender(abo, JETZT)).toEqual([
      { art: "dokument", text: "3 neue Nennungen, zuletzt am 11.08." },
    ]);
  });
});

describe("baender, weitere Fälle", () => {
  it("nennt bei einer einzelnen Nennung den Titel", () => {
    // Titel voran, Datum in Klammern — wie beim Stammdaten-Band. Ein
    // vorangestelltes „Neue Nennung am 04.08.:" ergäbe zwei Doppelpunkte,
    // weil die Titel der Pipeline selbst schon einen tragen.
    const [abo] = dienstAntwort({ ...PERSON, meldungen: [meldung()] });

    expect(baender(abo, JETZT)).toEqual([
      {
        art: "dokument",
        text: "Niederschrift: Rat der Stadt Melle, 04.08.2026 (gemeldet am 04.08.)",
      },
    ]);
  });

  it("lässt alte Meldungen weg", () => {
    // Sonst behauptet die Karte monatelang „neu" und wird zur Tapete.
    const [abo] = dienstAntwort({
      ...PERSON,
      meldungen: [meldung({ gemeldet_am: "2026-05-02T04:30:00+00:00" })],
    });

    expect(baender(abo, JETZT)).toEqual([]);
  });

  it("setzt die Stammdaten-Änderung über die Nennungen", () => {
    const [abo] = dienstAntwort({
      ...PERSON,
      meldungen: [
        meldung(),
        meldung({
          id: "ev:abc",
          art: "stammdaten",
          titel: "Änderung der Stammdaten",
          text: "Neu im Gremium „Ausschuss für Bauen und Umwelt“",
          gemeldet_am: "2026-08-01T04:30:00+00:00",
        }),
      ],
    });

    expect(baender(abo, JETZT).map((b) => b.art)).toEqual(["stammdaten", "dokument"]);
    expect(baender(abo, JETZT)[0].text).toBe(
      "Neu im Gremium „Ausschuss für Bauen und Umwelt“ (gemeldet am 01.08.)"
    );
  });
});

describe("sortiereBeobachtete", () => {
  it("stellt Personen mit frischen Meldungen nach oben", () => {
    // Die Karte, zu der es etwas Neues gibt, ist der Grund, warum jemand die
    // Übersicht überhaupt öffnet. Der Rest sortiert nach Anlagedatum, neueste
    // Beobachtung zuerst.
    const abos = dienstAntwort(
      { ...PERSON, id: "alt", person_id: "p-alt", erstellt: "2026-06-01T09:00:00+00:00" },
      { ...PERSON, id: "neu", person_id: "p-neu", erstellt: "2026-08-10T09:00:00+00:00" },
      {
        ...PERSON,
        id: "gemeldet",
        person_id: "p-gemeldet",
        erstellt: "2026-05-01T09:00:00+00:00",
        meldungen: [meldung({ gemeldet_am: "2026-08-11T04:30:00+00:00" })],
      }
    );

    expect(sortiereBeobachtete(abos, JETZT).map((a) => a.id)).toEqual([
      "gemeldet",
      "neu",
      "alt",
    ]);
  });

  it("nimmt nur die eigenen Personen-Abos auf", () => {
    const abos = dienstAntwort(PERSON, { id: "t1", titel: "Freibad" },
                               { ...PERSON, id: "weg", aktiv: false });

    expect(sortiereBeobachtete(abos, JETZT).map((a) => a.id)).toEqual(["a1"]);
  });
});

describe("aboFuerPerson", () => {
  // Der Knopf im Dossier fragte die Liste bisher selbst ab und traf dabei eine
  // andere Auswahl als die Glocke daneben (das Beispiel-Abo fehlte in der
  // Bedingung). Eine Regel, ein Ort.
  it("findet das laufende Abo genau dieser Person", () => {
    const abos = dienstAntwort(PERSON, {
      ...PERSON,
      id: "a2",
      person_id: "p-heiner",
      name: "Heiner Bergmann",
    });
    expect(aboFuerPerson(abos, "p-heiner")?.id).toBe("a2");
  });

  it("gibt fuer eine Person ohne Abo null zurueck", () => {
    // Der gemeldete Fehler in einem Satz: Nach dem Anlegen eines Abos stand
    // beim Wechsel auf eine andere Person „Wird beobachtet", obwohl fuer sie
    // nie etwas angelegt wurde. Das Abo einer FREMDEN Person zaehlt nie.
    const abos = dienstAntwort(PERSON);
    expect(aboFuerPerson(abos, "p-heiner")).toBeNull();
  });

  it("ignoriert ein abbestelltes und ein Beispiel-Abo", () => {
    const abgemeldet = dienstAntwort({ ...PERSON, aktiv: false });
    expect(aboFuerPerson(abgemeldet, "p-anne")).toBeNull();
    const beispiel = dienstAntwort({ ...PERSON, beispiel: true });
    expect(aboFuerPerson(beispiel, "p-anne")).toBeNull();
  });

  it("kommt ohne geladene Liste zurecht", () => {
    // Ohne Provider (Direktaufruf von /person/<id>) gibt es keine Abos.
    expect(aboFuerPerson(null, "p-anne")).toBeNull();
    expect(aboFuerPerson([], "p-anne")).toBeNull();
    expect(aboFuerPerson(dienstAntwort(PERSON), "")).toBeNull();
  });
});

describe("teileNachUngelesen", () => {
  const BESUCH = "2026-08-20T09:00:00Z";

  it("trennt Personen mit ungelesenen Meldungen von den ruhigen und zählt sie", () => {
    const abos = dienstAntwort(
      {
        ...PERSON,
        id: "a1",
        person_id: "p-anne",
        name: "Anne Probst",
        meldungen: [
          { id: "melle:VO/1", art: "dokument", titel: "Vorlage A", stadt: "Melle",
            gemeldet_am: "2026-08-22T07:00:00Z" },
          { id: "melle:VO/2", art: "dokument", titel: "Vorlage B", stadt: "Melle",
            gemeldet_am: "2026-08-21T07:00:00Z" },
          // Vor dem letzten Besuch: gilt als gesehen.
          { id: "melle:VO/3", art: "dokument", titel: "Vorlage C", stadt: "Melle",
            gemeldet_am: "2026-08-12T07:00:00Z" },
        ],
      },
      { ...PERSON, id: "a2", person_id: "p-heiner", name: "Heiner Bergmann" },
    );

    const { neu, ruhig } = teileNachUngelesen(abos, BESUCH, new Set());

    expect(neu.map((e) => [e.abo.person?.person_id, e.frisch])).toEqual([
      ["p-anne", 2],
    ]);
    expect(ruhig.map((e) => e.abo.person?.person_id)).toEqual(["p-heiner"]);
  });

  it("verschiebt eine Person nach ruhig, sobald ihre Meldungen gelesen sind", () => {
    const abos = dienstAntwort({
      ...PERSON,
      id: "a1",
      meldungen: [
        { id: "melle:VO/1", art: "dokument", titel: "Vorlage A", stadt: "Melle",
          gemeldet_am: "2026-08-22T07:00:00Z" },
      ],
    });
    const gelesen = new Set(["a1|dokument|melle:VO/1"]);

    const { neu, ruhig } = teileNachUngelesen(abos, BESUCH, gelesen);

    expect(neu).toHaveLength(0);
    expect(ruhig).toHaveLength(1);
  });
});

describe("ruhigSeitSatz", () => {
  it("nennt das Datum der jüngsten Meldung, wenn gar nichts frisch ist", () => {
    // Ohne frische Meldung fehlt die Gruppe „Neu", und ein blankes „Ruhig"
    // beschriebe plötzlich die ganze Karte statt einer Gruppe darin.
    const abos = dienstAntwort({
      ...PERSON,
      meldungen: [
        { id: "m1", art: "dokument", titel: "Vorlage A", stadt: "Melle",
          gemeldet_am: "2026-08-03T07:00:00Z" },
        { id: "m2", art: "dokument", titel: "Vorlage B", stadt: "Melle",
          gemeldet_am: "2026-07-20T07:00:00Z" },
      ],
    });
    const { ruhig } = teileNachUngelesen(abos, "2026-09-01T09:00:00Z", new Set());

    expect(ruhigSeitSatz(ruhig)).toBe(
      "Ruhig seit dem 03.08."
    );
  });

  it("bleibt bei „Ruhig“, wenn es noch nie eine Meldung gab", () => {
    const { ruhig } = teileNachUngelesen(dienstAntwort(PERSON), "2026-09-01T09:00:00Z", new Set());
    expect(ruhigSeitSatz(ruhig)).toBe("Ruhig");
  });
});

describe("rueckwegText", () => {
  it("führt aus dem Dossier zurück zur Übersicht der Beobachteten, mit Zahl", () => {
    const zwei = dienstAntwort(PERSON, { ...PERSON, id: "a2", person_id: "p-bert" });
    expect(rueckwegText(zwei)).toBe("Deine beobachteten Personen (2)");
    expect(rueckwegText(dienstAntwort(PERSON))).toBe("Deine beobachtete Person (1)");
  });

  it("zählt nur, was die Übersicht auch zeigt", () => {
    const abos = dienstAntwort(
      PERSON,
      { id: "t1", typ: "thema", titel: "Windpark", rhythmus: "taeglich", aktiv: true },
      { ...PERSON, id: "a3", person_id: "p-alt", aktiv: false },
      { ...PERSON, id: "a4", person_id: "p-bsp", beispiel: true },
    );
    expect(rueckwegText(abos)).toBe("Deine beobachtete Person (1)");
  });

  it("schweigt, solange niemand beobachtet wird", () => {
    expect(rueckwegText([])).toBeNull();
    expect(
      rueckwegText(dienstAntwort({ id: "t1", typ: "thema", titel: "Windpark", aktiv: true }))
    ).toBeNull();
  });
});

describe("beobachtetePersonen", () => {
  const JETZT = new Date("2026-10-08T12:00:00+00:00");

  it("trägt Name, Kommunen und frische Meldungen für die Kachel", () => {
    const abos = dienstAntwort({
      ...PERSON,
      kommunen: ["Melle", "Beispielfelde"],
      meldungen: [
        { id: "m1", art: "dokument", titel: "Neu", stadt: "Melle", gemeldet_am: "2026-10-01T08:00:00+00:00" },
        { id: "m2", art: "dokument", titel: "Alt", stadt: "Melle", gemeldet_am: "2026-08-01T08:00:00+00:00" },
      ],
    });
    expect(beobachtetePersonen(abos, JETZT)).toEqual([
      { id: "p-anne", name: "Anne Probst", ort: "Melle, Beispielfelde", meldungen: 1 },
    ]);
  });

  it("zeigt nur, was auch gezählt wird: keine abbestellten, keine Beispiel- und Themen-Abos", () => {
    const abos = dienstAntwort(
      PERSON,
      { ...PERSON, id: "a3", person_id: "p-alt", aktiv: false },
      { ...PERSON, id: "a4", person_id: "p-bsp", beispiel: true },
      { id: "t1", typ: "thema", titel: "Windpark", aktiv: true },
    );
    expect(beobachtetePersonen(abos, JETZT).map((p) => p.id)).toEqual(["p-anne"]);
  });

  it("lässt den Ort leer, wenn das Abo keine Kommune kennt", () => {
    const abos = dienstAntwort({ ...PERSON, kommunen: [] });
    expect(beobachtetePersonen(abos, JETZT)[0].ort).toBe("");
  });
});
