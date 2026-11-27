import { describe, it, expect } from "vitest";
import { formatDatum, datumInBerlin, isoDatumInBerlin } from "./format-date";

describe("formatDatum", () => {
  it("formatiert ein ISO-Datum als deutsches Datum", () => {
    expect(formatDatum("2022-11-08")).toBe("08.11.2022");
  });

  it("liefert fuer null/undefined/leeren String einen leeren String", () => {
    expect(formatDatum(null)).toBe("");
    expect(formatDatum(undefined)).toBe("");
    expect(formatDatum("")).toBe("");
  });

  it("reicht Strings, die nicht dem ISO-Muster entsprechen, unveraendert durch", () => {
    expect(formatDatum("08.11.2022")).toBe("08.11.2022"); // schon deutsch
    expect(formatDatum("Anfang 2023")).toBe("Anfang 2023"); // Freitext (z.B. geburtsdatum aus RIS-HTML)
    expect(formatDatum("2022-11")).toBe("2022-11"); // nur Jahr-Monat -> kein Tages-Datum
    expect(formatDatum("2022-11-08foo")).toBe("2022-11-08foo"); // ISO-Praefix mit Muell dahinter
  });

  it("kuerzt ISO-Timestamps mit Zeitanteil auf das deutsche Datum", () => {
    expect(formatDatum("2022-11-08T10:00:00")).toBe("08.11.2022");
    expect(formatDatum("2022-11-08 10:00:00")).toBe("08.11.2022");
  });
});

describe("datumInBerlin", () => {
  it("formatiert einen Zeitpunkt als deutsches Datum", () => {
    expect(datumInBerlin(new Date("2026-08-11T09:30:00Z"))).toBe("11.08.2026");
  });

  it("rechnet in die Zeitzone der Redaktion, nicht in die des Servers", () => {
    // 22:30 UTC am 11.08. ist in Berlin (Sommerzeit, UTC+2) bereits der 12.08.
    // Ein Server in UTC — und Vercel laeuft in UTC — zeigte sonst den Vortag.
    expect(datumInBerlin(new Date("2026-08-11T22:30:00Z"))).toBe("12.08.2026");
  });

  it("beruecksichtigt die Winterzeit (UTC+1)", () => {
    // 23:30 UTC am 11.01. ist in Berlin erst 00:30 am 12.01.
    expect(datumInBerlin(new Date("2026-01-11T23:30:00Z"))).toBe("12.01.2026");
    // 22:30 UTC am 11.01. ist in Berlin noch der 11.01. (anders als im Sommer).
    expect(datumInBerlin(new Date("2026-01-11T22:30:00Z"))).toBe("11.01.2026");
  });
});

describe("isoDatumInBerlin", () => {
  it("liefert das Berliner Kalenderdatum als ISO-Form", () => {
    // 22:30 UTC ist in Berliner Sommerzeit schon der Folgetag.
    expect(isoDatumInBerlin(new Date("2026-08-23T22:30:00Z"))).toBe("2026-08-24");
  });

  it("rechnet auch in der Winterzeit auf Berlin um", () => {
    expect(isoDatumInBerlin(new Date("2026-01-31T23:30:00Z"))).toBe("2026-02-01");
  });

  it("ist lexikografisch mit den Sitzungsterminen vergleichbar", () => {
    // Genau darauf beruht die Aufteilung „noch nicht beraten" vs. „beraten"
    // in lib/beschluss-status.ts.
    expect("2026-06-17" < isoDatumInBerlin(new Date("2026-08-24T09:00:00Z"))).toBe(true);
  });
});
