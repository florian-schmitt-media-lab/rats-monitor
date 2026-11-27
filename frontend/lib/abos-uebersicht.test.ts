import { describe, expect, it } from "vitest";
import { normalisiereAbos } from "./abo";
import {
  artAusQuery,
  artHref,
  buendelSatz,
  startArt,
  gremienTafel,
  kachelGremien,
  kachelPersonen,
  kachelStoryalarm,
  kachelThemen,
  storyalarmAboAus,
  zahlWort,
} from "./abos-uebersicht";

// Die Liste so, wie `GET /abos` sie liefert, durch dieselbe Normalisierung.
function abos(roh: Record<string, unknown>[]) {
  return normalisiereAbos({ abos: roh });
}

const gremium = (id: string, name: string, takt: string, extra: Record<string, unknown> = {}) => ({
  id,
  typ: "gremium",
  aktiv: true,
  gremium: { slug: "melle", stadt: "Melle", id: `melle:${id}`, name },
  takt,
  ...extra,
});

const sitzung = (id: string, datum: string, extra: Record<string, unknown> = {}) => ({
  id,
  typ: "sitzung",
  aktiv: true,
  gremium: { slug: "bramsche", stadt: "Bramsche", name: "Rat der Stadt Bramsche" },
  sitzung: { id: `bramsche:${id}`, sitzungsdatum: datum },
  ...extra,
});

describe("artAusQuery / artHref", () => {
  it("liest die gewählte Kachel aus ?art=, Gremien sind der Standard", () => {
    expect(artAusQuery("themen")).toBe("themen");
    expect(artAusQuery("personen")).toBe("personen");
    expect(artAusQuery(undefined)).toBe("gremien");
    expect(artAusQuery("quatsch")).toBe("gremien");
    expect(artAusQuery(["personen", "themen"])).toBe("personen");
  });

  it("baut den Link zurück, jede Kachel mit Parameter (ohne gilt die zuletzt gewählte)", () => {
    expect(artHref("gremien")).toBe("/abos?art=gremien");
    expect(artHref("themen")).toBe("/abos?art=themen");
  });
});

describe("startArt", () => {
  it("ein Link mit ?art= gewinnt immer", () => {
    expect(startArt("personen", "themen")).toBe("personen");
    expect(startArt("gremien", "themen")).toBe("gremien");
  });

  it("ohne ?art= (Navigation) landet man in der zuletzt gewählten Art", () => {
    expect(startArt(undefined, "themen")).toBe("themen");
    expect(startArt(null, "personen")).toBe("personen");
  });

  it("nie gewählt oder unbekannt heißt Gremien", () => {
    expect(startArt(undefined, null)).toBe("gremien");
    expect(startArt("quatsch", "kaputt")).toBe("gremien");
  });
});

describe("zahlWort", () => {
  it("dekliniert Abo", () => {
    expect(zahlWort(1)).toBe("Abo");
    expect(zahlWort(0)).toBe("Abos");
    expect(zahlWort(4)).toBe("Abos");
  });
});

describe("gremienTafel", () => {
  it("stellt Gremien vor Sitzungen, Gremien nach Name, Sitzungen nach Datum", () => {
    const t = gremienTafel(
      abos([
        sitzung("s2", "2026-11-03"),
        gremium("g2", "Schulausschuss", "taeglich"),
        sitzung("s1", "2026-10-22"),
        gremium("g1", "Bauausschuss", "taeglich"),
        { id: "t1", titel: "Windpark" },
      ]),
      "2026-10-07",
    );
    expect(t.laufend.map((a) => a.id)).toEqual(["g1", "g2", "s1", "s2"]);
    expect(t.abgeschlossen).toEqual([]);
  });

  it("legt abgelaufene und über den Link beendete Abos ins Abgeschlossen, neueste zuerst", () => {
    const t = gremienTafel(
      abos([
        sitzung("alt", "2026-01-10"),
        sitzung("aelter", "2025-12-01"),
        gremium("weg", "Rat", "taeglich", { aktiv: false }),
        sitzung("neu", "2026-10-22"),
      ]),
      "2026-10-07",
    );
    expect(t.laufend.map((a) => a.id)).toEqual(["neu"]);
    expect(t.abgeschlossen.map((a) => a.id)).toEqual(["weg", "alt", "aelter"]);
  });
});

describe("buendelSatz", () => {
  it("zählt die laufenden Abos je Takt, der häufigste zuerst (Prägnanz)", () => {
    const t = gremienTafel(
      abos([
        gremium("g1", "A", "taeglich"),
        gremium("g2", "B", "woechentlich"),
        gremium("g3", "C", "taeglich"),
        sitzung("s1", "2026-10-22", { takt: "sofort" }),
      ]),
      "2026-10-07",
    );
    expect(buendelSatz(t.laufend)).toBe("Täglich: 2 Abos in einer Mail. Wöchentlich: 1. Sofort: 1.");
  });

  it("sagt bei einem einzigen Takt mit einem Abo nur das", () => {
    const t = gremienTafel(abos([gremium("g1", "A", "woechentlich")]), "2026-10-07");
    expect(buendelSatz(t.laufend)).toBe("Wöchentlich: 1 Abo.");
  });

  it("schweigt ohne laufendes Abo", () => {
    expect(buendelSatz([])).toBe("");
  });
});

describe("kachelGremien", () => {
  const jetzt = new Date("2026-10-07T12:00:00Z");

  it("zählt die laufenden Abos, die offenen Abmeldungen und die früheste nächste Mail", () => {
    const k = kachelGremien(
      abos([
        gremium("g1", "A", "taeglich", {
          empfaenger: [{ email: "k@redaktion.example", status: "abgemeldet", quittiert: false }],
          stand: {
            letzte_zustellung: "2026-10-07T04:35:00Z",
            letzte_meldung: { art: "tagesordnung_geaendert", datum: "2026-10-05", titel: "" },
          },
        }),
        sitzung("s1", "2026-10-22", {
          takt: "sofort",
          stand: { letzte_meldung: { art: "protokoll", datum: "2026-09-29", titel: "" } },
        }),
        sitzung("alt", "2026-01-10"),
      ]),
      jetzt,
      "2026-10-07",
    );
    expect(k.anzahl).toBe(2);
    expect(k.abmeldungen).toBe(1);
    expect(k.naechste).toBe("Nächste Mail frühestens heute, 14:35 Uhr");
    expect(k.zuletzt).toBe("Zuletzt: Tagesordnung geändert, 05.10.");
  });

  it("sagt ohne Abo, dass es keines gibt, statt eine Mail anzukündigen", () => {
    const k = kachelGremien([], jetzt, "2026-10-07");
    expect(k.anzahl).toBe(0);
    expect(k.naechste).toBe("Noch kein Gremium abonniert");
    expect(k.zuletzt).toBeNull();
  });

  it("sagt offen, wenn noch nichts gemeldet wurde", () => {
    const k = kachelGremien(abos([gremium("g1", "A", "taeglich", { stand: {} })]), jetzt, "2026-10-07");
    expect(k.zuletzt).toBe("Noch nichts gemeldet");
  });
});

describe("kachelThemen / kachelPersonen", () => {
  const jetzt = new Date("2026-10-07T12:00:00Z");

  it("kündigt bei täglichen Themen den Morgenlauf um 6:30 Uhr an", () => {
    const k = kachelThemen(abos([{ id: "t1", titel: "A", rhythmus: "taeglich" }]), jetzt);
    expect(k.anzahl).toBe(1);
    expect(k.naechste).toBe("Nächste Mail frühestens morgen, 6:30 Uhr");
  });

  it("nennt bei nur wöchentlichen Themen keinen Tag, den sie nicht kennt", () => {
    const k = kachelThemen(abos([{ id: "t1", titel: "A", rhythmus: "woechentlich" }]), jetzt);
    expect(k.naechste).toBe("Einmal pro Woche, wenn es Neues gibt");
  });

  it("zählt Beispiele, Abbestelltes, Personen und Gremien nicht als Themen", () => {
    const k = kachelThemen(
      abos([
        { id: "t1", titel: "A", rhythmus: "taeglich", beispiel: true },
        { id: "t2", titel: "B", aktiv: false },
        { id: "p1", typ: "person", person_id: "p-1", name: "X" },
        gremium("g1", "A", "taeglich"),
      ]),
      jetzt,
    );
    expect(k.anzahl).toBe(0);
    expect(k.naechste).toBe("Noch kein Thema abonniert");
  });

  it("zählt bei Personen die Meldungen der letzten sieben Tage", () => {
    const liste = abos([
      {
        id: "p1",
        typ: "person",
        person_id: "p-1",
        name: "Jana Kessler",
        rhythmus: "woechentlich",
        meldungen: [
          { id: "d1", art: "dokument", titel: "x", gemeldet_am: "2026-10-05T04:30:00Z" },
          { id: "d2", art: "dokument", titel: "y", gemeldet_am: "2026-09-01T04:30:00Z" },
        ],
      },
    ]);
    expect(kachelPersonen(liste, jetzt)).toEqual({
      anzahl: 1,
      naechste: "Einmal pro Woche, wenn es Neues gibt",
      zuletzt: "1 Meldung in den letzten 7 Tagen",
    });
    const ruhig = kachelPersonen(abos([{ id: "p1", typ: "person", person_id: "p-1", name: "J" }]), jetzt);
    expect(ruhig.zuletzt).toBe("Diese Woche nichts Neues");
  });
});


describe("Storyalarm auf /abos", () => {
  const sa = (extra: Record<string, unknown> = {}) => ({
    id: "s1",
    typ: "storyalarm",
    aktiv: true,
    gebiete: ["osnabrueck"],
    kategorien: ["geld", "aufsicht", "vorhaben", "abstimmungen", "personen"],
    nur_stark: false,
    takt: { art: "sofort" },
    zustellung: { letzte_zustellung: null, geliefert_n: 0 },
    ...extra,
  });

  it("ist die vierte Kachel und über ?art=storyalarm erreichbar", () => {
    expect(artAusQuery("storyalarm")).toBe("storyalarm");
    expect(artHref("storyalarm")).toBe("/abos?art=storyalarm");
  });

  it("findet das eine laufende Abo, ein beendetes zählt nicht", () => {
    expect(storyalarmAboAus(abos([sa()]))?.id).toBe("s1");
    expect(storyalarmAboAus(abos([sa({ aktiv: false })]))).toBeNull();
    expect(storyalarmAboAus(abos([sa({ beispiel: true })]))).toBeNull();
  });

  it("sagt ohne Abo, dass keins läuft", () => {
    expect(kachelStoryalarm(abos([sa({ aktiv: false })]))).toEqual({
      anzahl: 0,
      naechste: "Noch nicht abonniert",
      zuletzt: null,
    });
  });

  it("nennt Takt und letzte Mail", () => {
    expect(kachelStoryalarm(abos([sa()]))).toEqual({
      anzahl: 1,
      naechste: "Sofort, morgens nach dem Nachtlauf",
      zuletzt: "Noch keine Mail",
    });
    const k = kachelStoryalarm(
      abos([
        sa({
          takt: { art: "woche", wochentag: 1, stunde: 8 },
          zustellung: { letzte_zustellung: "2026-10-12T06:00:30+00:00", geliefert_n: 2 },
        }),
      ]),
    );
    expect(k.naechste).toBe("Montags, 8 Uhr, wenn es Neues gibt");
    expect(k.zuletzt).toBe("Zuletzt: Mail am 12.10.2026");
  });

  it("zählt den Storyalarm nicht als Thema", () => {
    expect(kachelThemen(abos([sa()]), new Date("2026-10-12T08:00:00Z")).anzahl).toBe(0);
  });
});
