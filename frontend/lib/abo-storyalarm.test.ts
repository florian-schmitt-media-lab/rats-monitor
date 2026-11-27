import { describe, expect, it } from "vitest";
import {
  aboSatz,
  anlegeQuittung,
  dialogStandAusAbo,
  dialogStandNeu,
  fehlendeGebiete,
  gebietVerfuegbar,
  gebietZusatz,
  giltSatz,
  normalisiereStoryalarmDaten,
  storyalarmNutzlast,
  taktSatz,
  wunschCheckText,
  wunschNutzlast,
} from "./abo-storyalarm";
import { normalisiereAbo } from "./abo";

describe("normalisiereStoryalarmDaten", () => {
  it("liest den Vertrag des Dienstes", () => {
    const d = normalisiereStoryalarmDaten({
      gebiete: ["osnabrueck", "pinneberg", "atlantis"],
      kategorien: ["geld", "personen", "klatsch"],
      nur_stark: true,
      takt: { art: "woche", wochentag: 1, stunde: 8 },
      zustellung: { letzte_zustellung: "2026-10-12T06:00:00+00:00", geliefert_n: 3 },
    });
    expect(d).toEqual({
      gebiete: ["osnabrueck", "pinneberg"],
      kategorien: ["geld", "personen"],
      nurStark: true,
      takt: { art: "woche", wochentag: 1, stunde: 8 },
      letzteZustellung: "2026-10-12T06:00:00+00:00",
    });
  });

  it("fällt bei kaputtem Takt auf sofort und bei fehlenden Kategorien auf alle zurück", () => {
    const d = normalisiereStoryalarmDaten({ gebiete: ["osnabrueck"], takt: { art: "woche", stunde: 30 } });
    expect(d.takt).toEqual({ art: "sofort" });
    expect(d.kategorien).toHaveLength(5);
    expect(d.nurStark).toBe(false);
  });

  it("hängt am Abo, wenn der Typ storyalarm ist", () => {
    const abo = normalisiereAbo({ id: "s1", typ: "storyalarm", titel: "Storyalarm", gebiete: ["osnabrueck"] });
    expect(abo.typ).toBe("storyalarm");
    expect(abo.storyalarm?.gebiete).toEqual(["osnabrueck"]);
    expect(normalisiereAbo({ id: "t1" }).storyalarm).toBeNull();
  });
});

describe("taktSatz", () => {
  it("sagt sofort oder Wochentag und Stunde", () => {
    expect(taktSatz({ art: "sofort" })).toBe("sofort");
    expect(taktSatz({ art: "woche", wochentag: 1, stunde: 8 })).toBe("montags, 8 Uhr");
    expect(taktSatz({ art: "woche", wochentag: 7, stunde: 20 })).toBe("sonntags, 20 Uhr");
  });
});

// Eine Test-Abdeckung statt der aus dem Katalog: Welche Gebiete ein Betreiber
// einträgt, ist Sache des Betriebs (storyalarm_katalog.ABDECKUNG).
const A = { osnabrueck: ["melle"] };

describe("Gebiete", () => {
  it("kennt die Abdeckung", () => {
    expect(gebietVerfuegbar("osnabrueck", A)).toBe(true);
    expect(gebietVerfuegbar("emsland", A)).toBe(false);
    expect(gebietVerfuegbar("osnabrueck", { osnabrueck: [] })).toBe(false);
    expect(fehlendeGebiete(["osnabrueck", "emsland", "pinneberg"], A)).toEqual(["emsland", "pinneberg"]);
    expect(fehlendeGebiete(["osnabrueck", "emsland"], {})).toEqual(["osnabrueck", "emsland"]);
  });

  it("vermerkt in der Auswahl das aktuelle Gebiet und ob es dort schon läuft", () => {
    expect(gebietZusatz("osnabrueck", "osnabrueck", A)).toBe("dein aktuelles Gebiet");
    expect(gebietZusatz("emsland", "osnabrueck", A)).toBe(
      "noch nicht verfügbar, du bekommst Funde, sobald es dort startet",
    );
  });

  it("baut den Satz „Gilt für“ mit dem aktuellen Gebiet und dem Vermerk", () => {
    expect(giltSatz(["osnabrueck"], "osnabrueck", A)).toEqual({
      teile: [{ name: "Landkreis Osnabrück", zusatz: "dein aktuelles Gebiet" }],
      nachsatz: "",
    });
    expect(giltSatz(["osnabrueck", "pinneberg"], "osnabrueck", A).teile).toEqual([
      { name: "Landkreis Osnabrück", zusatz: "dein aktuelles Gebiet" },
      { name: "Kreis Pinneberg", zusatz: "noch nicht verfügbar" },
    ]);
    expect(giltSatz(["emsland"], "emsland", A)).toEqual({
      teile: [{ name: "Emsland", zusatz: "dein aktuelles Gebiet, noch nicht verfügbar" }],
      nachsatz: "Du bekommst Funde, sobald es dort startet.",
    });
  });

  it("nennt im Häkchen die fehlenden Gebiete", () => {
    expect(wunschCheckText(["emsland"])).toBe("Informiere mich, wenn es für Emsland startet");
    expect(wunschCheckText(["emsland", "pinneberg"])).toBe(
      "Informiere mich, wenn es für Emsland und Kreis Pinneberg startet",
    );
  });
});

describe("Dialogstand", () => {
  it("startet neu mit dem aktuellen Gebiet, allen Kategorien und sofort", () => {
    expect(dialogStandNeu("emsland")).toEqual({
      gebiete: ["emsland"],
      kategorien: ["geld", "aufsicht", "vorhaben", "abstimmungen", "personen"],
      nurStark: false,
      takt: { art: "sofort" },
    });
  });

  it("nimmt ohne aktuelles Gebiet das erste abgedeckte", () => {
    expect(dialogStandNeu(null, { aurich: ["norden"] }).gebiete).toEqual(["aurich"]);
    expect(dialogStandNeu(null, {}).gebiete).toEqual(["osnabrueck"]);
  });

  it("übernimmt ein bestehendes Abo", () => {
    const stand = dialogStandAusAbo({
      gebiete: ["osnabrueck"],
      kategorien: ["geld"],
      nurStark: true,
      takt: { art: "woche", wochentag: 2, stunde: 9 },
      letzteZustellung: null,
    });
    expect(storyalarmNutzlast(stand)).toEqual({
      gebiete: ["osnabrueck"],
      kategorien: ["geld"],
      nur_stark: true,
      takt: { art: "woche", wochentag: 2, stunde: 9 },
    });
  });
});

describe("Sätze", () => {
  it("fasst das Abo zusammen", () => {
    expect(
      aboSatz({
        gebiete: ["osnabrueck"],
        kategorien: ["geld", "aufsicht", "vorhaben", "abstimmungen", "personen"],
        nurStark: false,
      }),
    ).toBe("Per Mail: alle Kategorien · Landkreis Osnabrück");
    expect(
      aboSatz({
        gebiete: ["osnabrueck", "pinneberg"],
        kategorien: ["geld", "aufsicht"],
        nurStark: true,
      }),
    ).toBe(
      "Per Mail: Geld und Bauprojekte sowie Aufsicht, Prüfung und Recht · nur starke Funde · Landkreis Osnabrück und Kreis Pinneberg",
    );
  });

  it("quittiert das Anlegen je nach Abdeckung, Wunsch und Vorschlag", () => {
    expect(anlegeQuittung(["osnabrueck"], { wunsch: null, vorschlag: "" }, A)).toBe(
      "Abonniert. Die erste Mail kommt am nächsten Morgen, an dem der Nachtlauf etwas findet.",
    );
    expect(anlegeQuittung(["emsland"], { wunsch: "ok", vorschlag: "Haselünne" }, A)).toBe(
      "Abo vorgemerkt. Die erste Mail kommt, sobald der Storyalarm für Emsland startet. Wunsch gespeichert: Wir melden uns, wenn es für Emsland losgeht. Dein Vorschlag „Haselünne“ ist angekommen.",
    );
  });

  it("meldet einen gescheiterten Wunsch getrennt vom gelungenen Abo", () => {
    expect(anlegeQuittung(["osnabrueck", "emsland"], { wunsch: "fehler", vorschlag: "" }, A)).toBe(
      "Abonniert. Die erste Mail kommt am nächsten Morgen, an dem der Nachtlauf etwas findet.",
    );
  });

  it("enthält keine Gedankenstriche", () => {
    const texte = [
      anlegeQuittung(["emsland"], { wunsch: "ok", vorschlag: "x" }, A),
      wunschCheckText(["emsland", "sh"]),
      giltSatz(["emsland"], "osnabrueck", A).nachsatz,
      gebietZusatz("emsland", "emsland", A),
    ];
    for (const t of texte) expect(t).not.toMatch(/[—–]/);
  });
});

describe("wunschNutzlast", () => {
  it("baut den Wunsch für /api/kommune-wunsch mit Quelle und Gebieten", () => {
    expect(wunschNutzlast(["emsland", "pinneberg"], { benachrichtigen: true, vorschlag: " Haselünne " })).toEqual({
      quelle: "storyalarm",
      gebiete: ["emsland", "pinneberg"],
      gebiet: "Storyalarm",
      benachrichtigen: true,
      text: "Haselünne",
    });
  });

  it("ohne Vorschlag trägt die Gebietsliste den Wunsch, der Text bleibt leer", () => {
    expect(wunschNutzlast(["emsland"], { benachrichtigen: true, vorschlag: "" })?.text).toBe("");
  });

  it("ohne Häkchen und ohne Vorschlag gibt es keinen Wunsch", () => {
    expect(wunschNutzlast(["emsland"], { benachrichtigen: false, vorschlag: "  " })).toBeNull();
    expect(wunschNutzlast([], { benachrichtigen: true, vorschlag: "Haselünne" })).toEqual({
      quelle: "storyalarm",
      gebiete: [],
      gebiet: "Storyalarm",
      benachrichtigen: true,
      text: "Haselünne",
    });
  });
});
