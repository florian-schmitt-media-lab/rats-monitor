import { describe, expect, it } from "vitest";
import {
  LEER,
  aenderungAusBody,
  parseNutzerZustand,
  wendeAn,
} from "./storyalarm-nutzer";

const JETZT = "2026-10-12T09:00:00.000Z";
const F = "f-3a9c1e0b7d42";

describe("Nutzerzustand lesen", () => {
  it("härtet fremden Inhalt: unbekannte Fund-Ids, Urteile und Felder fallen weg", () => {
    expect(
      parseNutzerZustand({
        v: 1,
        zuletzt_besucht: "2026-10-08T15:00:00Z",
        funde: {
          [F]: { gemerkt: true, urteil: { wert: "kein_fund", am: JETZT, weg: "mail" }, x: 1 },
          "../boese": { gemerkt: true },
          "f-000000000001": { urteil: { wert: "vielleicht" } },
        },
      }),
    ).toEqual({
      v: 1,
      zuletzt_besucht: "2026-10-08T15:00:00Z",
      funde: { [F]: { gemerkt: true, urteil: { wert: "kein_fund", am: JETZT, weg: "mail" } } },
    });
    expect(parseNutzerZustand(null)).toEqual(LEER);
    expect(parseNutzerZustand("kaputt")).toEqual(LEER);
  });
});

describe("Änderungen", () => {
  it("merkt und vergisst einen Fund, ohne das Urteil anzufassen", () => {
    const mitUrteil = wendeAn(LEER, { art: "urteil", fund: F, wert: "bekannt", weg: "ansicht" }, JETZT);
    const gemerkt = wendeAn(mitUrteil, { art: "merken", fund: F, an: true }, JETZT);
    expect(gemerkt.funde[F]).toEqual({ gemerkt: true, urteil: { wert: "bekannt", am: JETZT, weg: "ansicht" } });
    const vergessen = wendeAn(gemerkt, { art: "merken", fund: F, an: false }, JETZT);
    expect(vergessen.funde[F]).toEqual({ urteil: { wert: "bekannt", am: JETZT, weg: "ansicht" } });
  });

  it("nimmt ein Urteil zurück und räumt leere Einträge weg", () => {
    const mit = wendeAn(LEER, { art: "urteil", fund: F, wert: "kein_fund", weg: "mail" }, JETZT);
    expect(wendeAn(mit, { art: "urteil", fund: F, wert: null, weg: "ansicht" }, JETZT).funde).toEqual({});
  });

  it("vermerkt den Besuch", () => {
    expect(wendeAn(LEER, { art: "besucht" }, JETZT).zuletzt_besucht).toBe(JETZT);
  });
});

describe("Body der Route", () => {
  it("nimmt nur bekannte Arten, gültige Fund-Ids und Urteile an", () => {
    expect(aenderungAusBody({ art: "merken", fund: F, an: true })).toEqual({ art: "merken", fund: F, an: true });
    expect(aenderungAusBody({ art: "urteil", fund: F, wert: "trifft_zu" })).toEqual({
      art: "urteil",
      fund: F,
      wert: "trifft_zu",
      weg: "ansicht",
    });
    expect(aenderungAusBody({ art: "urteil", fund: F, wert: null })).toEqual({
      art: "urteil",
      fund: F,
      wert: null,
      weg: "ansicht",
    });
    expect(aenderungAusBody({ art: "besucht" })).toEqual({ art: "besucht" });
    expect(aenderungAusBody({ art: "merken", fund: "../x", an: true })).toBeNull();
    expect(aenderungAusBody({ art: "merken", fund: F, an: "ja" })).toBeNull();
    expect(aenderungAusBody({ art: "urteil", fund: F, wert: "super" })).toBeNull();
    expect(aenderungAusBody({ art: "loeschen" })).toBeNull();
  });
});

describe("Body der Route – Bestätigung aus der Mail", () => {
  it("übernimmt den Weg mail, wenn die Fundseite eine Einschätzung aus der Mail bestätigt", () => {
    expect(aenderungAusBody({ art: "urteil", fund: F, wert: "bekannt", weg: "mail" })).toEqual({
      art: "urteil",
      fund: F,
      wert: "bekannt",
      weg: "mail",
    });
  });
});

describe("Wünsche „Bescheid, wenn es den Storyalarm hier gibt“", () => {
  it("vermerkt Gebiete additiv; ein späterer Wunsch ohne Bescheid nimmt den Bescheid nicht zurück", () => {
    const eins = wendeAn(LEER, { art: "wunsch", gebiete: ["steinburg"], bescheid: true }, JETZT);
    expect(eins.wuensche).toEqual({ steinburg: { am: JETZT, bescheid: true } });
    const zwei = wendeAn(eins, { art: "wunsch", gebiete: ["steinburg", "emsland"], bescheid: false }, "2026-10-13T09:00:00.000Z");
    expect(zwei.wuensche).toEqual({
      steinburg: { am: JETZT, bescheid: true },
      emsland: { am: "2026-10-13T09:00:00.000Z", bescheid: false },
    });
    expect(zwei.funde).toEqual({});
  });

  it("liest Wünsche gehärtet zurück: unbekannte Gebiete fallen weg", () => {
    const z = parseNutzerZustand({
      v: 1, zuletzt_besucht: null, funde: {},
      wuensche: { steinburg: { am: JETZT, bescheid: true }, mond: { am: JETZT, bescheid: true }, emsland: "x" },
    });
    expect(z.wuensche).toEqual({ steinburg: { am: JETZT, bescheid: true } });
    expect(parseNutzerZustand({ v: 1, funde: {} }).wuensche).toBeUndefined();
  });

  it("die Route /api/storyalarm/mein nimmt keinen Wunsch an: er entsteht nur, wenn er wirklich verschickt wurde", () => {
    expect(aenderungAusBody({ art: "wunsch", gebiete: ["steinburg"], bescheid: true })).toBeNull();
  });
});
