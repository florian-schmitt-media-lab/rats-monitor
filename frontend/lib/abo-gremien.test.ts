import { describe, expect, it } from "vitest";
import {
  sitzungAbonnierbar,
  erledigtSatz,
  vorabSatz,
  vorschlagsAdressen,
  zeileZusatz,
  aboFuerGremium,
  aboFuerSitzung,
  baueGremienAboNutzlast,
  pilleFuerTakt,
  taktAusPille,
  taktHilfe,
  naechsteMail,
  naechsteMailText,
  bilanz,
  ende,
  istAbgeschlossen,
  letzteMeldungText,
  verlauf,
  aboSatz,
  abweichungen,
  abweichungSatz,
  adressenAusText,
  aktiveZusatzAdressen,
  empfaengerSatz,
  normalisiereGremienDaten,
  panelSatz,
  standardAusloeser,
  taktEtikett,
  taktLabel,
  TAKTE,
} from "./abo-gremien";

const ROH_GREMIUM = {
  id: "9f2c1b7a3e4d",
  typ: "gremium",
  titel: "Ausschuss für Stadtentwicklung und Umwelt",
  email: "t.beispiel@redaktion.example",
  erstellt: "2026-09-01T08:00:00Z",
  aktiv: true,
  gremium: {
    slug: "musterstadt",
    stadt: "Musterstadt",
    id: "musterstadt:gr-9100000",
    name: "Ausschuss für Stadtentwicklung und Umwelt",
    kommune: null,
  },
  sitzung: null,
  takt: "taeglich",
  ausloeser: { sitzung: true, vorlagen: true, anlagen: false, tagesordnung: true, protokoll: true },
  empfaenger: [
    { email: "ressort@redaktion.example", status: "aktiv", seit: "2026-09-01T08:00:00Z" },
    {
      email: "k.probe@redaktion.example",
      status: "abgemeldet",
      seit: "2026-09-01T08:00:00Z",
      abgemeldet_am: "2026-10-02T07:00:00Z",
      quittiert: false,
    },
  ],
  stand: {
    erststand: "2026-09-01T08:00:00Z",
    letzte_zustellung: "2026-10-05T04:35:00Z",
    letzte_meldung: { art: "tagesordnung_geaendert", datum: "2026-10-05", titel: "Sitzung 29.10." },
    mails_7_tage: 2,
    sitzungen_n: 3,
    naechste_sitzung: { id: "musterstadt:4711", sitzungsdatum: "2026-10-29" },
    protokoll_da: false,
    tagesordnung_da: true,
  },
};

describe("normalisiereGremienDaten", () => {
  it("liest ein vollständiges Gremien-Abo in die erwartete Form", () => {
    const d = normalisiereGremienDaten(ROH_GREMIUM)!;
    expect(d.gremium).toEqual({
      slug: "musterstadt",
      stadt: "Musterstadt",
      id: "musterstadt:gr-9100000",
      name: "Ausschuss für Stadtentwicklung und Umwelt",
      kommune: null,
    });
    expect(d.sitzung).toBeNull();
    expect(d.takt).toBe("taeglich");
    expect(d.ausloeser).toEqual({
      sitzung: true,
      vorlagen: true,
      anlagen: false,
      tagesordnung: true,
      protokoll: true,
    });
    expect(d.empfaenger).toEqual([
      {
        email: "ressort@redaktion.example",
        status: "aktiv",
        seit: "2026-09-01T08:00:00Z",
        abgemeldet_am: null,
        quittiert: false,
      },
      {
        email: "k.probe@redaktion.example",
        status: "abgemeldet",
        seit: "2026-09-01T08:00:00Z",
        abgemeldet_am: "2026-10-02T07:00:00Z",
        quittiert: false,
      },
    ]);
    expect(d.stand?.naechste_sitzung).toEqual({ id: "musterstadt:4711", sitzungsdatum: "2026-10-29" });
    expect(d.stand?.letzte_meldung?.art).toBe("tagesordnung_geaendert");
    expect(d.stand?.tagesordnung_da).toBe(true);
  });

  it("gibt null zurück, wenn das Gremium keinen Namen trägt", () => {
    expect(normalisiereGremienDaten({ typ: "gremium", gremium: { slug: "melle" } })).toBeNull();
  });

  it("fällt bei fehlenden Feldern auf die Standardwerte des Typs zurück", () => {
    const d = normalisiereGremienDaten({
      typ: "sitzung",
      gremium: { slug: "bramsche", name: "Rat der Stadt Bramsche" },
      sitzung: { id: "bramsche:4711", sitzungsdatum: "2026-10-22" },
    })!;
    expect(d.takt).toBe("sofort");
    expect(d.ausloeser).toEqual({
      sitzung: false,
      vorlagen: true,
      anlagen: false,
      tagesordnung: true,
      protokoll: true,
    });
    expect(d.sitzung).toEqual({ id: "bramsche:4711", sitzungsdatum: "2026-10-22", uhrzeit: null, ort: null });
    expect(d.empfaenger).toEqual([]);
    expect(d.stand).toBeNull();
  });

  it("macht aus einem unbekannten Takt keinen erfundenen, sondern den Standard", () => {
    const d = normalisiereGremienDaten({ ...ROH_GREMIUM, takt: "monatlich" })!;
    expect(d.takt).toBe("taeglich");
  });

  it("hält beim Sitzungs-Abo den Auslöser „Sitzung“ immer aus", () => {
    const d = normalisiereGremienDaten({
      typ: "sitzung",
      gremium: { slug: "bramsche", name: "Rat" },
      sitzung: { id: "bramsche:1", sitzungsdatum: "2026-10-22" },
      ausloeser: { sitzung: true, vorlagen: true },
    })!;
    expect(d.ausloeser.sitzung).toBe(false);
  });
});

describe("aboSatz", () => {
  it("nennt beim Gremium, was gemeldet wird UND was nicht", () => {
    // Cognitive Bias: ohne „aber keine Anlagen" wirkte die Voreinstellung vollständig.
    expect(aboSatz("gremium", standardAusloeser("gremium"))).toBe(
      "Meldet Sitzungstermine, Vorlagen, Tagesordnungen und Protokolle, aber keine Anlagen.",
    );
  });

  it("sagt „alles“, wenn kein Auslöser aus ist", () => {
    expect(
      aboSatz("gremium", { sitzung: true, vorlagen: true, tagesordnung: true, anlagen: true, protokoll: true }),
    ).toBe("Meldet alles: Sitzungstermine, Vorlagen, Tagesordnungen, Anlagen und Protokolle.");
  });

  it("zählt mehrere fehlende Auslöser mit „und“ auf", () => {
    expect(
      aboSatz("gremium", { sitzung: true, vorlagen: false, tagesordnung: true, anlagen: false, protokoll: true }),
    ).toBe("Meldet Sitzungstermine, Tagesordnungen und Protokolle, aber keine Vorlagen und Anlagen.");
  });

  it("lässt beim Sitzungs-Abo die Sitzungstermine ganz weg", () => {
    expect(aboSatz("sitzung", standardAusloeser("sitzung"))).toBe(
      "Meldet Vorlagen, Tagesordnungen und Protokolle, aber keine Anlagen.",
    );
  });
});

describe("Takte", () => {
  it("führt die sechs Takte des Dienstes in fester Reihenfolge", () => {
    expect(TAKTE.map((t) => t.wert)).toEqual([
      "sofort",
      "taeglich",
      "woechentlich",
      "2wochen",
      "3wochen",
      "4wochen",
    ]);
  });

  it("beschriftet jeden Takt für die Zeile und für den Knopf", () => {
    expect(taktLabel("taeglich")).toBe("Täglich");
    expect(taktLabel("3wochen")).toBe("Alle 3 Wochen");
    expect(taktEtikett("woechentlich")).toBe("wöchentlich");
    expect(taktEtikett("2wochen")).toBe("alle 2 Wochen");
  });
});

describe("empfaengerSatz", () => {
  it("sagt in der Zeile „nur an dich“, im Satz „an dich“", () => {
    expect(empfaengerSatz([], "zeile")).toBe("nur an dich");
    expect(empfaengerSatz([], "satz")).toBe("an dich");
  });

  it("nennt eine Zusatz-Adresse beim Namen, ab zwei nur die Zahl", () => {
    expect(empfaengerSatz(["ressort@redaktion.example"], "zeile")).toBe(
      "an dich und ressort@redaktion.example",
    );
    expect(empfaengerSatz(["a@redaktion.example", "b@redaktion.example"], "satz")).toBe("an dich und 2 weitere Adressen");
  });
});

describe("panelSatz", () => {
  it("fasst Takt, Empfänger und Auslöser in einen Satz", () => {
    expect(panelSatz("gremium", "taeglich", [], standardAusloeser("gremium"))).toBe(
      "Täglich eine Sammelmail an dich. Meldet Sitzungstermine, Vorlagen, Tagesordnungen und Protokolle, aber keine Anlagen.",
    );
    expect(panelSatz("sitzung", "sofort", ["a@redaktion.example"], standardAusloeser("sitzung"))).toBe(
      "Sofort eine Mail an dich und a@redaktion.example. Meldet Vorlagen, Tagesordnungen und Protokolle, aber keine Anlagen.",
    );
    expect(panelSatz("gremium", "4wochen", [], standardAusloeser("gremium"))).toMatch(
      /^Alle 4 Wochen eine Sammelmail an dich\./,
    );
  });
});

describe("adressenAusText", () => {
  it("zieht Adressen aus einer aus der Mail kopierten Zeile (Postel)", () => {
    expect(adressenAusText("Mia Beispiel <m.beispiel@redaktion.example>", [])).toEqual(["m.beispiel@redaktion.example"]);
  });

  it("nimmt Komma, Semikolon und Zeilenumbruch als Trenner, ohne Dubletten", () => {
    expect(adressenAusText("a@redaktion.example, B@redaktion.example;\nc@redaktion.example a@redaktion.example", [])).toEqual([
      "a@redaktion.example",
      "b@redaktion.example",
      "c@redaktion.example",
    ]);
  });

  it("lässt schon eingetragene Adressen und die eigene weg", () => {
    expect(adressenAusText("ich@redaktion.example, a@redaktion.example, neu@redaktion.example", ["Ich@redaktion.example", "a@redaktion.example"])).toEqual([
      "neu@redaktion.example",
    ]);
  });

  it("findet in Text ohne Adresse nichts", () => {
    expect(adressenAusText("Mia Beispiel", [])).toEqual([]);
    expect(adressenAusText("m.beispiel@verlag", [])).toEqual([]);
  });
});

describe("aktiveZusatzAdressen", () => {
  it("liefert nur die aktiven Zusatz-Empfänger", () => {
    const d = normalisiereGremienDaten(ROH_GREMIUM)!;
    expect(aktiveZusatzAdressen(d.empfaenger)).toEqual(["ressort@redaktion.example"]);
  });
});

describe("abweichungen", () => {
  it("meldet eine Abmeldung, bis die Besitzerin sie quittiert hat", () => {
    const d = normalisiereGremienDaten(ROH_GREMIUM)!;
    expect(abweichungen(d.empfaenger)).toEqual([
      { email: "k.probe@redaktion.example", abgemeldet_am: "2026-10-02T07:00:00Z" },
    ]);
    const quittiert = d.empfaenger.map((e) => ({ ...e, quittiert: true }));
    expect(abweichungen(quittiert)).toEqual([]);
  });

  it("fasst die Abmeldung in einen Satz mit Datum", () => {
    expect(abweichungSatz({ email: "k.probe@redaktion.example", abgemeldet_am: "2026-10-02T07:00:00Z" })).toBe(
      "k.probe@redaktion.example hat sich am 02.10. über den Link in der Mail abgemeldet und bekommt dieses Abo nicht mehr.",
    );
    expect(abweichungSatz({ email: "x@redaktion.example", abgemeldet_am: null })).toBe(
      "x@redaktion.example hat sich über den Link in der Mail abgemeldet und bekommt dieses Abo nicht mehr.",
    );
  });
});

// Ein Sitzungs-Abo, gebaut um einen festen Sitzungstag. Die Funktionen
// bekommen „heute" ausdrücklich übergeben, die Daten altern also nicht.
function sitzungsAbo(stand: Record<string, unknown> | null, aktiv = true) {
  return {
    aktiv,
    gremien: normalisiereGremienDaten({
      typ: "sitzung",
      gremium: { slug: "bramsche", stadt: "Bramsche", name: "Rat der Stadt Bramsche" },
      sitzung: { id: "bramsche:4711", sitzungsdatum: "2026-10-22", uhrzeit: "18:00", ort: "Rathaus" },
      stand,
    }),
  };
}

const STAND_VORHER = {
  erststand: "2026-10-01T08:00:00Z",
  letzte_zustellung: null,
  letzte_meldung: null,
  mails_7_tage: 0,
  sitzungen_n: 1,
  naechste_sitzung: null,
  protokoll_da: false,
  tagesordnung_da: true,
};

describe("ende / istAbgeschlossen", () => {
  it("endet ein Sitzungs-Abo 120 Tage nach der Sitzung", () => {
    expect(ende(sitzungsAbo(null).gremien!)).toBe("2027-02-19");
  });

  it("hat beim Gremien-Abo kein Ende", () => {
    expect(ende(normalisiereGremienDaten(ROH_GREMIUM)!)).toBeNull();
  });

  it("gilt erst NACH dem letzten Tag als abgeschlossen", () => {
    expect(istAbgeschlossen(sitzungsAbo(null), "2027-02-19")).toBe(false);
    expect(istAbgeschlossen(sitzungsAbo(null), "2027-02-20")).toBe(true);
  });

  it("gilt als abgeschlossen, wenn die Besitzerin sich über den Link abgemeldet hat", () => {
    expect(istAbgeschlossen(sitzungsAbo(null, false), "2026-10-07")).toBe(true);
  });
});

describe("verlauf", () => {
  it("zeigt vor der Sitzung: Tagesordnung da, Sitzung als nächster Schritt, Protokoll offen", () => {
    const v = verlauf(sitzungsAbo(STAND_VORHER).gremien!, "2026-10-07");
    expect(v.map((s) => [s.titel, s.zustand, s.text])).toEqual([
      ["Tagesordnung", "fertig", "liegt vor"],
      ["Sitzung", "jetzt", "Do 22.10., in 15 Tagen"],
      ["Protokoll", "offen", "steht noch aus"],
      ["Ende", "offen", "19.02.2027, 120 Tage nach der Sitzung"],
    ]);
  });

  it("rückt nach der Sitzung das ausstehende Protokoll nach vorn", () => {
    const v = verlauf(sitzungsAbo(STAND_VORHER).gremien!, "2026-10-25");
    expect(v.map((s) => s.zustand)).toEqual(["fertig", "fertig", "jetzt", "offen"]);
    expect(v[1].text).toBe("Do 22.10., vor 3 Tagen");
  });

  it("sagt am Sitzungstag „heute“ und am Vortag „morgen“", () => {
    expect(verlauf(sitzungsAbo(STAND_VORHER).gremien!, "2026-10-22")[1].text).toBe("Do 22.10., heute");
    expect(verlauf(sitzungsAbo(STAND_VORHER).gremien!, "2026-10-21")[1].text).toBe("Do 22.10., morgen");
  });

  it("lässt Tagesordnung und Protokoll weg, wenn der Stand fehlt, statt zu raten", () => {
    const v = verlauf(sitzungsAbo(null).gremien!, "2026-10-07");
    expect(v.map((s) => s.titel)).toEqual(["Sitzung", "Ende"]);
  });

  it("hat für ein Gremien-Abo keinen Verlauf", () => {
    expect(verlauf(normalisiereGremienDaten(ROH_GREMIUM)!, "2026-10-07")).toEqual([]);
  });
});

describe("letzteMeldungText", () => {
  it("beschriftet die bekannten Arten in Alltagssprache", () => {
    expect(letzteMeldungText({ art: "tagesordnung_geaendert", datum: "2026-10-05", titel: "" })).toBe(
      "Tagesordnung geändert, 05.10.",
    );
    expect(letzteMeldungText({ art: "protokoll", datum: "2026-09-29", titel: "" })).toBe("Protokoll, 29.09.");
    expect(letzteMeldungText({ art: "sitzung", datum: "2026-09-29", titel: "" })).toBe(
      "Neue Sitzung, 29.09.",
    );
  });

  it("fällt bei einer unbekannten Art auf den Titel zurück, nie auf den Rohschlüssel", () => {
    expect(letzteMeldungText({ art: "xyz_neu", datum: "2026-09-29", titel: "Haushalt 2027" })).toBe(
      "Haushalt 2027, 29.09.",
    );
    expect(letzteMeldungText({ art: "xyz_neu", datum: "2026-09-29", titel: "" })).toBe("Neuigkeit, 29.09.");
  });
});

describe("bilanz", () => {
  it("schließt ein abgelaufenes Sitzungs-Abo mit Ende und letzter Meldung ab", () => {
    const abo = sitzungsAbo({
      ...STAND_VORHER,
      letzte_meldung: { art: "protokoll", datum: "2026-12-14", titel: "" },
    });
    expect(bilanz(abo)).toBe(
      "Abgeschlossen am 19.02.2027, 120 Tage nach der Sitzung. Zuletzt gemeldet: Protokoll am 14.12.2026.",
    );
  });

  it("sagt offen, wenn in der ganzen Zeit nichts gemeldet wurde", () => {
    expect(bilanz(sitzungsAbo(STAND_VORHER))).toBe(
      "Abgeschlossen am 19.02.2027, 120 Tage nach der Sitzung. Gemeldet wurde in dieser Zeit nichts.",
    );
  });

  it("nennt den Abmeldelink als Grund, wenn die Besitzerin es beendet hat", () => {
    expect(bilanz(sitzungsAbo(null, false))).toBe("Über den Abmeldelink in der Mail beendet.");
  });
});

describe("naechsteMail", () => {
  const mit = (takt: string, letzte: string | null) =>
    normalisiereGremienDaten({
      ...ROH_GREMIUM,
      takt,
      stand: { ...ROH_GREMIUM.stand, letzte_zustellung: letzte },
    })!;

  it("legt die tägliche Mail auf den Morgenlauf um 6:35 Uhr des nächsten Tages", () => {
    // 07.10. 14:00 Berlin (MESZ), zuletzt verschickt am 07.10. 6:35 Uhr.
    const z = naechsteMail(mit("taeglich", "2026-10-07T04:35:30Z"), new Date("2026-10-07T12:00:00Z"));
    expect(z.toISOString()).toBe("2026-10-08T04:35:00.000Z");
  });

  it("nimmt ohne letzte Mail den nächsten Morgenlauf, auch am selben Tag", () => {
    const z = naechsteMail(mit("taeglich", null), new Date("2026-10-07T03:00:00Z"));
    expect(z.toISOString()).toBe("2026-10-07T04:35:00.000Z");
  });

  it("rechnet die Woche ab dem Tag der letzten Mail", () => {
    const z = naechsteMail(mit("woechentlich", "2026-10-05T04:35:00Z"), new Date("2026-10-07T12:00:00Z"));
    expect(z.toISOString()).toBe("2026-10-12T04:35:00.000Z");
    const z3 = naechsteMail(mit("3wochen", "2026-10-05T04:35:00Z"), new Date("2026-10-07T12:00:00Z"));
    expect(z3.toISOString()).toBe("2026-10-26T05:35:00.000Z");
  });

  it("schaut bei „sofort“ stündlich nach, aber nur von 8 bis 18 Uhr", () => {
    const tag = naechsteMail(mit("sofort", null), new Date("2026-10-07T12:00:00Z"));
    expect(tag.toISOString()).toBe("2026-10-07T12:35:00.000Z");
    const abend = naechsteMail(mit("sofort", null), new Date("2026-10-07T17:00:00Z"));
    expect(abend.toISOString()).toBe("2026-10-08T04:35:00.000Z");
  });

  it("rechnet im Winter mit MEZ", () => {
    const z = naechsteMail(mit("sofort", null), new Date("2026-11-02T12:00:00Z"));
    expect(z.toISOString()).toBe("2026-11-02T12:35:00.000Z");
  });
});

describe("naechsteMailText", () => {
  const jetzt = new Date("2026-10-07T12:00:00Z");
  it("sagt heute und morgen mit Uhrzeit, später den Tag", () => {
    expect(naechsteMailText(new Date("2026-10-07T12:35:00Z"), jetzt)).toBe("heute, 14:35 Uhr");
    expect(naechsteMailText(new Date("2026-10-08T04:35:00Z"), jetzt)).toBe("morgen, 6:35 Uhr");
    expect(naechsteMailText(new Date("2026-10-12T04:35:00Z"), jetzt)).toBe("Mo 12.10.");
  });
});

describe("aboFuerGremium / aboFuerSitzung", () => {
  const g = { id: "g1", typ: "gremium", aktiv: true, beispiel: false, gremien: normalisiereGremienDaten(ROH_GREMIUM) };
  const s = { id: "s1", typ: "sitzung", beispiel: false, ...sitzungsAbo(null) };

  it("findet das laufende Abo über die Gremium-Id, nie über den Namen", () => {
    expect(aboFuerGremium([s, g], "musterstadt:gr-9100000")?.id).toBe("g1");
    expect(aboFuerGremium([s, g], "musterstadt:gr-999")).toBeNull();
  });

  it("findet das Sitzungs-Abo über die Sitzungs-Id", () => {
    expect(aboFuerSitzung([g, s], "bramsche:4711")?.id).toBe("s1");
    expect(aboFuerSitzung([g, s], "musterstadt:gr-9100000")).toBeNull();
  });

  it("übergeht ein über den Abmeldelink beendetes Abo", () => {
    expect(aboFuerGremium([{ ...g, aktiv: false }], "musterstadt:gr-9100000")).toBeNull();
  });

  it("kommt ohne Liste klar", () => {
    expect(aboFuerGremium(null, "x")).toBeNull();
    expect(aboFuerSitzung(undefined, "x")).toBeNull();
  });
});

describe("taktHilfe", () => {
  it("nennt die Bündelung mit den anderen Abos desselben Takts (Mental Model)", () => {
    expect(taktHilfe("taeglich", 0)).toBe("Einmal am Tag eine Sammelmail.");
    expect(taktHilfe("taeglich", 1)).toBe(
      "Einmal am Tag eine Sammelmail. Kommt zusammen mit deinem anderen täglichen Gremien-Abo in einer Mail.",
    );
    expect(taktHilfe("woechentlich", 2)).toBe(
      "Einmal pro Woche eine Sammelmail. Kommt zusammen mit deinen 2 anderen wöchentlichen Gremien-Abos in einer Mail.",
    );
  });

  it("erklärt die Sofort-Zeiten erst, wenn Sofort gewählt ist", () => {
    expect(taktHilfe("sofort", 3)).toBe(
      "Sobald der Ratsmonitor es findet. Er sieht stündlich nach, 8 bis 18 Uhr; was abends auftaucht, kommt am nächsten Morgen.",
    );
    expect(taktHilfe("2wochen", 0)).toBe("Alle 2 Wochen eine Sammelmail mit allem, was seitdem dazukam.");
  });
});

describe("Takt-Pillen (Miller)", () => {
  it("bündelt die drei seltenen Takte unter „Seltener“", () => {
    expect(pilleFuerTakt("taeglich")).toBe("taeglich");
    expect(pilleFuerTakt("3wochen")).toBe("seltener");
    expect(taktAusPille("seltener", 4)).toBe("4wochen");
    expect(taktAusPille("seltener", 9)).toBe("2wochen");
    expect(taktAusPille("sofort", 3)).toBe("sofort");
  });
});

describe("baueGremienAboNutzlast", () => {
  it("baut die Nutzlast für ein Gremien-Abo ohne Sitzung", () => {
    expect(
      baueGremienAboNutzlast({
        typ: "gremium",
        gremium: { slug: "melle", stadt: "Melle", id: "melle:gr-7", name: "Bauausschuss", kommune: null },
      }),
    ).toEqual({
      typ: "gremium",
      gremium: { slug: "melle", stadt: "Melle", id: "melle:gr-7", name: "Bauausschuss", kommune: null },
    });
  });

  it("hängt beim Sitzungs-Abo die Sitzung an", () => {
    const n = baueGremienAboNutzlast({
      typ: "sitzung",
      gremium: { slug: "bramsche", stadt: "Bramsche", id: null, name: "Rat", kommune: null },
      sitzung: { id: "bramsche:4711", sitzungsdatum: "2026-10-22", uhrzeit: null, ort: "Rathaus" },
    });
    expect(n.sitzung).toEqual({ id: "bramsche:4711", sitzungsdatum: "2026-10-22", uhrzeit: null, ort: "Rathaus" });
  });
});

describe("vorabSatz / erledigtSatz", () => {
  it("sagt vor dem Klick, was der Knopf anlegt (Tesler)", () => {
    expect(vorabSatz("gremium")).toBe(
      "Ein Klick genügt: einmal am Tag eine Mail, wenn ein Termin angesetzt wird oder Vorlagen, Tagesordnung oder Protokoll neu sind. Anpassen kannst du es danach.",
    );
    expect(vorabSatz("sitzung")).toBe(
      "Ein Klick genügt: sofort eine Mail, wenn Vorlagen, Tagesordnung oder Protokoll dieser Sitzung neu sind. Das Abo endet 120 Tage nach der Sitzung von selbst.",
    );
  });

  it("sagt nach dem Klick, was als Nächstes passiert (Peak-End)", () => {
    expect(erledigtSatz(normalisiereGremienDaten(ROH_GREMIUM)!)).toBe(
      "Die erste Mail kommt, sobald sich in diesem Gremium etwas tut. Alle Abos stehen unter „Abos“.",
    );
    expect(erledigtSatz(sitzungsAbo(null).gremien!)).toBe(
      "Das Abo endet von selbst am 19.02.2027, 120 Tage nach der Sitzung, damit auch ein spätes Protokoll noch ankommt.",
    );
  });
});

describe("vorschlagsAdressen", () => {
  it("schlägt Adressen aus den anderen Abos vor, die hier noch fehlen", () => {
    const andere = [
      { gremien: normalisiereGremienDaten(ROH_GREMIUM) },
      {
        gremien: normalisiereGremienDaten({
          ...ROH_GREMIUM,
          empfaenger: [{ email: "j.beispiel@redaktion.example" }, { email: "ressort@redaktion.example" }],
        }),
      },
    ];
    expect(vorschlagsAdressen(andere, ["j.beispiel@redaktion.example"])).toEqual(["ressort@redaktion.example"]);
  });

  it("schlägt keine abgemeldete Adresse vor", () => {
    expect(vorschlagsAdressen([{ gremien: normalisiereGremienDaten(ROH_GREMIUM) }], [])).not.toContain(
      "k.probe@redaktion.example",
    );
  });
});

describe("zeileZusatz", () => {
  it("nennt beim Gremium die letzte Meldung, sonst die nächste Sitzung", () => {
    expect(zeileZusatz(normalisiereGremienDaten(ROH_GREMIUM)!)).toBe("zuletzt: Tagesordnung geändert, 05.10.");
    const ohne = normalisiereGremienDaten({
      ...ROH_GREMIUM,
      stand: { ...ROH_GREMIUM.stand, letzte_meldung: null },
    })!;
    expect(zeileZusatz(ohne)).toBe("nächste Sitzung: Do 29.10.");
  });

  it("nennt beim Sitzungs-Abo Uhrzeit und Ort", () => {
    expect(zeileZusatz(sitzungsAbo(null).gremien!)).toBe("18:00 Uhr, Rathaus");
  });

  it("schweigt, wenn nichts bekannt ist", () => {
    expect(zeileZusatz(normalisiereGremienDaten({ ...ROH_GREMIUM, stand: null })!)).toBe("");
  });
});

describe("sitzungAbonnierbar", () => {
  it("bietet das Sitzungs-Abo an, solange die Nachbeobachtung läuft", () => {
    expect(sitzungAbonnierbar("2026-10-22", "2026-10-07")).toBe(true);
    expect(sitzungAbonnierbar("2026-10-22", "2027-02-19")).toBe(true);
    expect(sitzungAbonnierbar("2026-10-22", "2027-02-20")).toBe(false);
  });

  it("bietet ohne Sitzungsdatum nichts an", () => {
    expect(sitzungAbonnierbar(null, "2026-10-07")).toBe(false);
    expect(sitzungAbonnierbar("", "2026-10-07")).toBe(false);
  });
});
