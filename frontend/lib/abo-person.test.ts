import { describe, it, expect } from "vitest";
import {
  AUSLOESER_STANDARD,
  ausloeserText,
  baueAboPersonNutzlast,
  istPersonAbo,
  keinAusloeser,
  normalisiereAusloeser,
  normalisiereMeldungen,
  normalisierePersonDaten,
  personAboMoeglich,
  teileNachTyp,
} from "./abo-person";
import { normalisiereAbo, normalisiereAbos } from "./abo";

describe("normalisiereAusloeser", () => {
  it("nimmt beide Auslöser an, wenn das Feld fehlt", () => {
    expect(normalisiereAusloeser(undefined)).toEqual({ dokumente: true, stammdaten: true });
    expect(normalisiereAusloeser(null)).toEqual(AUSLOESER_STANDARD);
    expect(normalisiereAusloeser("kaputt")).toEqual(AUSLOESER_STANDARD);
  });

  it("übernimmt ein ausdrückliches false", () => {
    expect(normalisiereAusloeser({ dokumente: false, stammdaten: true })).toEqual({
      dokumente: false,
      stammdaten: true,
    });
    expect(normalisiereAusloeser({ dokumente: true, stammdaten: false })).toEqual({
      dokumente: true,
      stammdaten: false,
    });
  });

  it("wertet nur echte Wahrheitswerte, nicht beliebige Fülltexte", () => {
    // "false" als Zeichenkette ist kein false — sonst hinge die Bedeutung an
    // der Laune des Dienstes.
    expect(normalisiereAusloeser({ dokumente: 0, stammdaten: "nein" })).toEqual(AUSLOESER_STANDARD);
  });
});

describe("keinAusloeser", () => {
  it("erkennt, dass beide Häkchen aus sind", () => {
    expect(keinAusloeser({ dokumente: false, stammdaten: false })).toBe(true);
    expect(keinAusloeser({ dokumente: true, stammdaten: false })).toBe(false);
    expect(keinAusloeser({ dokumente: false, stammdaten: true })).toBe(false);
  });
});

describe("normalisierePersonDaten", () => {
  it("zieht die Felder des Dienstes auf die erwartete Form", () => {
    expect(
      normalisierePersonDaten({
        person_id: "p-42",
        name: "Claudia Probst",
        nachname: "Probst",
        kommunen: ["Samtgemeinde Bersenbrück", 7, ""],
        ausloeser: { dokumente: true, stammdaten: false },
      })
    ).toEqual({
      person_id: "p-42",
      name: "Claudia Probst",
      nachname: "Probst",
      kommunen: ["Samtgemeinde Bersenbrück", "7"],
      ausloeser: { dokumente: true, stammdaten: false },
    });
  });

  it("ist null ohne person_id — ohne sie ist das Abo nicht zuzuordnen", () => {
    expect(normalisierePersonDaten({ nachname: "Probst" })).toBeNull();
    expect(normalisierePersonDaten(null)).toBeNull();
  });

  it("füllt den Nachnamen aus dem Namen, wenn er fehlt", () => {
    const daten = normalisierePersonDaten({ person_id: "p-1", name: "Claudia Probst" });
    expect(daten?.nachname).toBe("Probst");
    expect(daten?.kommunen).toEqual([]);
    expect(daten?.ausloeser).toEqual(AUSLOESER_STANDARD);
  });

  it("nimmt den Namen aus `titel`, wie der Dienst ihn speichert (`neues_person_abo`)", () => {
    const daten = normalisierePersonDaten({
      typ: "person",
      titel: "Klaus-Henning Schade",
      person_id: "p-019cdd6539cd",
      nachname: "Schade",
      kommunen: ["Amt Itzehoe-Land"],
    });
    expect(daten?.name).toBe("Klaus-Henning Schade");
  });

  it("lässt den Namen leer statt den Platzhalter `Person` zu zeigen", () => {
    const daten = normalisierePersonDaten({ typ: "person", titel: "Person", person_id: "p-1" });
    expect(daten?.name).toBe("");
  });
});

describe("normalisiereAbo mit Personen-Abos", () => {
  it("trägt Typ und Personen-Daten durch", () => {
    const abo = normalisiereAbo({
      id: "a1",
      typ: "person",
      email: "a.muster@redaktion.example",
      rhythmus: "taeglich",
      person_id: "p-42",
      name: "Claudia Probst",
      nachname: "Probst",
      kommunen: ["Samtgemeinde Bersenbrück"],
      ausloeser: { dokumente: true, stammdaten: false },
    });
    expect(abo.typ).toBe("person");
    expect(abo.person?.person_id).toBe("p-42");
    expect(abo.person?.ausloeser).toEqual({ dokumente: true, stammdaten: false });
    // Ohne eigenen Titel ist der Personenname der Titel — „Ohne Titel" wäre in
    // der Liste nutzlos.
    expect(abo.titel).toBe("Claudia Probst");
  });

  it("nimmt die Personen-Daten auch aus einem verschachtelten `person`-Feld", () => {
    const abo = normalisiereAbo({
      id: "a2",
      typ: "person",
      person: { person_id: "p-7", name: "Jan Meyer" },
    });
    expect(abo.person?.person_id).toBe("p-7");
  });

  it("behandelt Alt-Abos ohne Typ als Themen-Abo", () => {
    const abo = normalisiereAbo({ id: "a3", titel: "Windpark Glane" });
    expect(abo.typ).toBe("thema");
    expect(abo.person).toBeNull();
  });

  it("lässt ein Personen-Abo ohne person_id nicht als Personen-Abo durchgehen", () => {
    // Sonst stünde in der Sektion ein Eintrag ohne Namen und ohne Ziel.
    const abo = normalisiereAbo({ id: "a4", typ: "person" });
    expect(abo.person).toBeNull();
    expect(istPersonAbo(abo)).toBe(false);
  });
});

describe("istPersonAbo / teileNachTyp", () => {
  it("erkennt ein Personen-Abo nur mit Typ UND Personen-Daten", () => {
    const abos = normalisiereAbos({
      abos: [
        { id: "t1", titel: "Windpark" },
        { id: "p1", typ: "person", person_id: "p-42", name: "Claudia Probst" },
        { id: "t2", typ: "thema", titel: "Schulstandort" },
      ],
    });
    expect(abos.filter(istPersonAbo).map((a) => a.id)).toEqual(["p1"]);
  });

  it("teilt die Liste in Themen und Personen, Reihenfolge bleibt", () => {
    const abos = normalisiereAbos({
      abos: [
        { id: "t1", titel: "Windpark" },
        { id: "p1", typ: "person", person_id: "p-42", name: "Claudia Probst" },
        { id: "t2", typ: "thema", titel: "Schulstandort" },
        { id: "p2", typ: "person", person_id: "p-9", name: "Jan Meyer" },
      ],
    });
    const { themen, personen } = teileNachTyp(abos);
    expect(themen.map((a) => a.id)).toEqual(["t1", "t2"]);
    expect(personen.map((a) => a.id)).toEqual(["p1", "p2"]);
  });

  it("kommt mit einer leeren Liste klar", () => {
    expect(teileNachTyp([])).toEqual({ themen: [], personen: [] });
  });

  it("das Storyalarm-Abo steht in keiner der beiden Listen", () => {
    const abos = normalisiereAbos({ abos: [{ id: "s1", typ: "storyalarm", gebiete: ["osnabrueck"] }] });
    expect(teileNachTyp(abos)).toEqual({ themen: [], personen: [] });
  });

  it("hält Gremien- und Sitzungs-Abos aus beiden Listen heraus", () => {
    // Sie liegen in derselben Dienst-Liste, haben aber weder Regel noch
    // Person. Unter den Themen stünden sie namenlos und ohne Bearbeiten-Weg.
    const abos = normalisiereAbos({
      abos: [
        { id: "t1", titel: "Windpark" },
        { id: "g1", typ: "gremium", gremium: { slug: "melle", name: "Bauausschuss" } },
        {
          id: "s1",
          typ: "sitzung",
          gremium: { slug: "bramsche", name: "Rat" },
          sitzung: { id: "bramsche:1", sitzungsdatum: "2026-10-22" },
        },
      ],
    });
    const { themen, personen } = teileNachTyp(abos);
    expect(themen.map((a) => a.id)).toEqual(["t1"]);
    expect(personen).toEqual([]);
  });
});

describe("ausloeserText", () => {
  it("nennt beide Auslöser", () => {
    expect(ausloeserText({ dokumente: true, stammdaten: true })).toBe(
      "neue Dokumente und Stammdaten-Änderungen"
    );
  });

  it("nennt einen einzelnen Auslöser", () => {
    expect(ausloeserText({ dokumente: true, stammdaten: false })).toBe("neue Dokumente");
    expect(ausloeserText({ dokumente: false, stammdaten: true })).toBe("Stammdaten-Änderungen");
  });

  it("sagt es offen, wenn nichts mehr meldet", () => {
    expect(ausloeserText({ dokumente: false, stammdaten: false })).toBe("nichts mehr");
  });
});

describe("baueAboPersonNutzlast", () => {
  const profil = {
    canonical_id: "p-42",
    name: "Claudia Probst",
    nachname: "Probst",
    kommunen: ["Samtgemeinde Bersenbrück", "Eichendorf"],
  };

  it("baut genau die Nutzlast, die POST /abo-person erwartet", () => {
    expect(
      baueAboPersonNutzlast(profil, {
        ausloeser: { dokumente: true, stammdaten: false },
        email: "  A.Muster@redaktion.example ",
        rhythmus: "taeglich",
      })
    ).toEqual({
      person_id: "p-42",
      name: "Claudia Probst",
      nachname: "Probst",
      kommunen: ["Samtgemeinde Bersenbrück", "Eichendorf"],
      ausloeser: { dokumente: true, stammdaten: false },
      email: "A.Muster@redaktion.example",
      rhythmus: "taeglich",
    });
  });

  it("nimmt den letzten Namensteil, wenn das Profil keinen Nachnamen führt", () => {
    const nutzlast = baueAboPersonNutzlast(
      { ...profil, nachname: null },
      { ausloeser: AUSLOESER_STANDARD, email: "a@b.de", rhythmus: "woechentlich" }
    );
    expect(nutzlast.nachname).toBe("Probst");
  });

  it("kopiert die Kommunen, statt das Profil-Array durchzureichen", () => {
    const nutzlast = baueAboPersonNutzlast(profil, {
      ausloeser: AUSLOESER_STANDARD,
      email: "a@b.de",
      rhythmus: "woechentlich",
    });
    expect(nutzlast.kommunen).not.toBe(profil.kommunen);
  });
});

describe("personAboMoeglich", () => {
  const basis = {
    email: "a.muster@redaktion.example",
    ausloeser: AUSLOESER_STANDARD,
    laeuft: false,
    person_id: "p-42",
  };

  it("erlaubt das Abo mit Adresse, Person und mindestens einem Auslöser", () => {
    expect(personAboMoeglich(basis)).toBe(true);
    expect(personAboMoeglich({ ...basis, ausloeser: { dokumente: false, stammdaten: true } })).toBe(
      true
    );
  });

  it("verweigert es ohne Auslöser, ohne Adresse, ohne Person und während eines Laufs", () => {
    expect(personAboMoeglich({ ...basis, ausloeser: { dokumente: false, stammdaten: false } })).toBe(
      false
    );
    expect(personAboMoeglich({ ...basis, email: "" })).toBe(false);
    expect(personAboMoeglich({ ...basis, email: "keine-adresse" })).toBe(false);
    expect(personAboMoeglich({ ...basis, person_id: "" })).toBe(false);
    expect(personAboMoeglich({ ...basis, laeuft: true })).toBe(false);
  });
});

describe("normalisiereMeldungen – Wortmeldungen", () => {
  it("übernimmt die KI-Zusammenfassung einer Dokument-Meldung", () => {
    const [m] = normalisiereMeldungen([
      {
        id: "melle/text/x.txt",
        art: "dokument",
        titel: "Niederschrift: Rat, 04.08.2026",
        text: null,
        zusammenfassung: "TOP 4 Freibad: Probst warnt vor Mehrkosten.",
        stadt: "Melle",
        gemeldet_am: "2026-08-12T04:30:00+00:00",
      },
    ]);
    expect(m.zusammenfassung).toBe("TOP 4 Freibad: Probst warnt vor Mehrkosten.");
  });

  it("übernimmt PDF und Sprungstelle für den Link ins Dokument", () => {
    const [m] = normalisiereMeldungen([
      {
        art: "dokument",
        titel: "x",
        gemeldet_am: "2026-08-12",
        pdf_view_url: "https://storage.googleapis.com/b/x.pdf",
        stelle: "Frau Probst weist darauf hin",
      },
    ]);
    expect(m.pdf_view_url).toBe("https://storage.googleapis.com/b/x.pdf");
    expect(m.stelle).toBe("Frau Probst weist darauf hin");
  });

  it("lässt das Feld bei Alt-Meldungen leer", () => {
    const [m] = normalisiereMeldungen([
      { art: "dokument", titel: "x", gemeldet_am: "2026-08-12" },
    ]);
    expect(m.zusammenfassung).toBeNull();
  });
});
