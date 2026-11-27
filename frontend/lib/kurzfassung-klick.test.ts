import { describe, expect, it } from "vitest";
import { kurzfassungKlick } from "./kurzfassung-klick";

const ziel = { href: "/vorlage/musterstadt/123", neuerTab: false };
const klick = {
  ziel,
  imInteraktiven: false,
  textAusgewaehlt: false,
  klickZahl: 1,
  taste: 0,
  meta: false,
  ctrl: false,
  shift: false,
  alt: false,
};

describe("kurzfassungKlick", () => {
  it("öffnet beim schlichten Klick dasselbe Ziel wie der Titel, im selben Tab", () => {
    expect(kurzfassungKlick(klick)).toBe("hier");
  });

  it("bleibt passiv ohne Ziel (etwa auf der Vorlagenseite selbst)", () => {
    expect(kurzfassungKlick({ ...klick, ziel: null })).toBe("nichts");
  });

  it("überlässt den Klick einem inneren Link oder Knopf (Personen-Link, Neu erstellen)", () => {
    expect(kurzfassungKlick({ ...klick, imInteraktiven: true })).toBe("nichts");
  });

  it("kapert keine Textauswahl: wer markiert, will kopieren", () => {
    expect(kurzfassungKlick({ ...klick, textAusgewaehlt: true })).toBe("nichts");
  });

  it("lässt den zweiten Klick eines Doppelklicks in Ruhe: er markiert ein Wort", () => {
    expect(kurzfassungKlick({ ...klick, klickZahl: 2 })).toBe("nichts");
    expect(kurzfassungKlick({ ...klick, klickZahl: 3 })).toBe("nichts");
  });

  it("öffnet mit Cmd, Strg oder Umschalt einen neuen Tab wie ein gewöhnlicher Link", () => {
    expect(kurzfassungKlick({ ...klick, meta: true })).toBe("neuer-tab");
    expect(kurzfassungKlick({ ...klick, ctrl: true })).toBe("neuer-tab");
    expect(kurzfassungKlick({ ...klick, shift: true })).toBe("neuer-tab");
  });

  it("öffnet mit der mittleren Maustaste einen neuen Tab", () => {
    expect(kurzfassungKlick({ ...klick, taste: 1 })).toBe("neuer-tab");
  });

  it("lässt rechte Maustaste und Alt-Klick in Ruhe", () => {
    expect(kurzfassungKlick({ ...klick, taste: 2 })).toBe("nichts");
    expect(kurzfassungKlick({ ...klick, alt: true })).toBe("nichts");
  });

  it("öffnet ein Ziel, das ohnehin in einen neuen Tab gehört (Rückfall aufs PDF), dort", () => {
    expect(kurzfassungKlick({ ...klick, ziel: { href: "/pdf?x", neuerTab: true } })).toBe(
      "neuer-tab"
    );
  });
});
