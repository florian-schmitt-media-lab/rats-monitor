import { describe, expect, it } from "vitest";
import { formatTelBlocks, telHref } from "./format-tel";

// Grossanzeige von Telefonnummern in abtippbaren Bloecken:
// Landesvorwahl (nach "+") bleibt ein eigener Block, danach 3er-Bloecke;
// ein 1er-Rest am Ende wird als 2+2 aufgeteilt (nie ein einzelnes Zeichen).
describe("formatTelBlocks", () => {
  it("gruppiert internationale Nummern wie im Referenzbeispiel", () => {
    expect(formatTelBlocks("+4915112345678")).toBe("+49 151 123 456 78");
  });

  it("normalisiert vorhandene Trenner (/, -, Leerzeichen, Klammern)", () => {
    expect(formatTelBlocks("0171/1234567")).toBe("017 112 345 67");
    expect(formatTelBlocks("(0541) 323-4500")).toBe("054 132 345 00");
  });

  it("laesst kurze Nummern in einem Block, 1er-Rest wird 2+2", () => {
    expect(formatTelBlocks("110")).toBe("110");
    expect(formatTelBlocks("4500")).toBe("45 00");
  });

  it("gibt Unparsebares unveraendert zurueck", () => {
    expect(formatTelBlocks("")).toBe("");
    expect(formatTelBlocks("k.A.")).toBe("k.A.");
  });
});

// tel:-Link fuer den Anruf-Button im Personenprofil (RFC-3966-artig):
// klickbar in der Telefon-App der Redakteure (z.B. ein Softphone).
describe("telHref", () => {
  it("wandelt eine deutsche Nummer mit fuehrender 0 in tel:+49 um", () => {
    expect(telHref("0541 323-4444")).toBe("tel:+495413234444");
  });

  it("laesst bereits internationale Nummern unangetastet (+49 / 0049)", () => {
    expect(telHref("+49 151 123-456 78")).toBe("tel:+4915112345678");
    expect(telHref("0049 541 3234444")).toBe("tel:+495413234444");
  });

  it("nimmt bei mehreren Nummern im Feld nur die erste", () => {
    expect(telHref("0541 123456 / 0170 7654321")).toBe("tel:+49541123456");
    // "/" als innerer Trenner EINER Nummer bleibt aber eine Nummer:
    expect(telHref("0171/1234567")).toBe("tel:+491711234567");
  });

  it("ignoriert Klammer-Anmerkungen, behaelt aber Vorwahl-Klammern", () => {
    expect(telHref("0541 323-4444 (Durchwahl 12)")).toBe("tel:+495413234444");
    expect(telHref("(0541) 323-4500")).toBe("tel:+495413234500");
  });

  it("liefert null fuer Freitext und Nummern ohne erkennbares Format", () => {
    expect(telHref("")).toBeNull();
    expect(telHref("k.A.")).toBeNull();
    // Ohne fuehrende 0/+ ist die Vorwahl nicht rekonstruierbar -> lieber kein Button.
    expect(telHref("541 3234444")).toBeNull();
    // Laenger als E.164 (15 Ziffern) oder kuerzer als eine echte Nummer -> kein Link.
    expect(telHref("0123 4567 8901 2345 678")).toBeNull();
    expect(telHref("0123")).toBeNull();
  });
});
