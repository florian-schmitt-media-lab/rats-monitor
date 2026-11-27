import { describe, expect, it } from "vitest";
import { besuchsStempel, heuteImBrowser, nochAnstehend, standVeraltet, NACHZUG_AB_MS } from "./heute-stand";

// „Heute" ist seit 2026-09-24 ISR. Der Server-Stand kann damit älter sein als
// der Aufruf: der erste Besucher nach einer Pause bekommt die zuletzt erzeugte
// Fassung, während Vercel im Hintergrund neu rendert.

describe("heuteImBrowser", () => {
  it("nimmt vor dem Mount den Tag des Servers", () => {
    expect(heuteImBrowser("2026-09-23", null)).toBe("2026-09-23");
  });

  it("nimmt nach dem Mount den Kalendertag in Berlin", () => {
    // 22:30 UTC ist in Berlin (MESZ) schon der nächste Tag.
    expect(heuteImBrowser("2026-09-23", new Date("2026-09-23T22:30:00Z"))).toBe("2026-09-24");
  });
});

describe("nochAnstehend", () => {
  it("wirft Sitzungen von gestern heraus, die der eingefrorene Stand noch führt", () => {
    const s = [{ datum: "2026-09-23" }, { datum: "2026-09-24" }, { datum: "2026-10-01" }];
    expect(nochAnstehend(s, "2026-09-24")).toEqual([{ datum: "2026-09-24" }, { datum: "2026-10-01" }]);
  });
});

describe("standVeraltet", () => {
  const erzeugt = "2026-09-24T06:00:00.000Z";

  it("ist ein frisch erzeugter Stand nicht", () => {
    expect(standVeraltet(erzeugt, new Date("2026-09-24T06:04:00Z"))).toBe(false);
  });

  it("ist ein Stand älter als die Frist", () => {
    const spaeter = new Date(Date.parse(erzeugt) + NACHZUG_AB_MS + 1);
    expect(standVeraltet(erzeugt, spaeter)).toBe(true);
  });

  it("zieht bei einem unlesbaren Stempel nicht nach", () => {
    expect(standVeraltet("", new Date())).toBe(false);
  });
});

describe("besuchsStempel", () => {
  // Gesehen ist nur der Stand, den die Seite zeigte. Hielte der Stempel „jetzt"
  // fest, fiele ein Eintrag von gestern Abend, den der eingefrorene Stand noch
  // nicht kannte, beim nächsten Besuch still aus „neu seit deinem letzten Besuch".
  it("nimmt den Server-Stand, wenn er älter ist", () => {
    expect(besuchsStempel("2026-09-23T18:00:00.000Z", new Date("2026-09-24T07:00:00Z"))).toBe(
      "2026-09-23T18:00:00.000Z"
    );
  });

  it("nimmt jetzt, wenn der Stempel unlesbar ist", () => {
    expect(besuchsStempel("", new Date("2026-09-24T07:00:00Z"))).toBe("2026-09-24T07:00:00.000Z");
  });
});
