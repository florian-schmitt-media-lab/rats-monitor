import { describe, it, expect } from "vitest";
import { markiertFilename, pdfFilename } from "./pdf-filename";

describe("pdfFilename", () => {
  it("baut aus Stadt, Vorlagennummer und Betreff einen sprechenden Namen", () => {
    expect(
      pdfFilename({
        stadt: "Melle",
        vorlagennummer: "VO/15479",
        betreff: "Bebauungsplan Ostviertel",
      })
    ).toBe("Melle_VO-15479_Bebauungsplan-Ostviertel.pdf");
  });

  it("transliteriert Umlaute und ss statt sie zu verschlucken", () => {
    expect(
      pdfFilename({
        stadt: "Georgsmarienhütte",
        vorlagennummer: "VO/2026/118",
        betreff: "Haushaltssatzung 2027",
      })
    ).toBe("Georgsmarienhuette_VO-2026-118_Haushaltssatzung-2027.pdf");
  });

  it("transliteriert auch grosse Umlaute und Eszett im Betreff", () => {
    expect(
      pdfFilename({
        stadt: "Bad Ahornfeld",
        betreff: "Übersicht Straßenausbau Ölmühlenweg",
      })
    ).toBe(
      "Bad-Ahornfeld_Uebersicht-Strassenausbau-Oelmuehlenweg.pdf"
    );
  });

  it("benennt ein Sitzungsdokument nach Gremium, Datum und Doktyp", () => {
    expect(
      pdfFilename({
        stadt: "Melle",
        gremium: "Rat",
        sitzungsdatum: "2026-05-12",
        label: "Niederschrift",
      })
    ).toBe("Melle_Rat_2026-05-12_Niederschrift.pdf");
  });

  it("haengt bei einer Anlage deren Label an, bei der Vorlage selbst nicht", () => {
    const vorlage = {
      stadt: "Melle",
      vorlagennummer: "VO/15479",
      betreff: "Bebauungsplan Ostviertel",
    };
    expect(pdfFilename({ ...vorlage, rolle: "vorlage", label: "Vorlage" })).toBe(
      "Melle_VO-15479_Bebauungsplan-Ostviertel.pdf"
    );
    expect(
      pdfFilename({ ...vorlage, rolle: "anlage", label: "Anlage 1 Lageplan" })
    ).toBe("Melle_VO-15479_Bebauungsplan-Ostviertel_Anlage-1-Lageplan.pdf");
  });

  it("ersetzt Slashes, Anfuehrungszeichen, Doppelpunkte und Klammern durch einen Trenner", () => {
    expect(
      pdfFilename({
        stadt: "Georgsmarienhütte",
        betreff: 'Neubau "Kita Sonnenschein" (Los 1/2): Vergabe',
      })
    ).toBe(
      "Georgsmarienhuette_Neubau-Kita-Sonnenschein-Los-1-2-Vergabe.pdf"
    );
  });

  it("faellt bei leerem Betreff auf den Basename der URL zurueck (Stadt allein reicht nicht)", () => {
    expect(
      pdfFilename({
        stadt: "Melle",
        betreff: "   ",
        fallback:
          "https://storage.googleapis.com/bucket/melle/vorlagen/VO_15479/00_vorlage.pdf",
      })
    ).toBe("00_vorlage.pdf");
  });

  it("nutzt auch eine einzelne identifizierende Angabe ohne Stadt", () => {
    // Die Stadt fehlt in aelteren Index-Eintraegen gelegentlich; der Betreff
    // allein ist trotzdem besser als "00_vorlage.pdf".
    expect(
      pdfFilename({
        betreff: "Bebauungsplan Ostviertel",
        fallback: "https://example.org/x/00_vorlage.pdf",
      })
    ).toBe("Bebauungsplan-Ostviertel.pdf");
  });

  it("nimmt ohne jede Metadate den Basename aus der URL, Query-String ab", () => {
    expect(
      pdfFilename({
        fallback: "https://storage.googleapis.com/bucket/x/Anlage 1.pdf?v=2",
      })
    ).toBe("Anlage-1.pdf");
  });

  it("liefert ohne Metadaten UND ohne Fallback einen generischen Namen", () => {
    expect(pdfFilename({})).toBe("dokument.pdf");
  });

  it("kuerzt Ueberlaenge auf 120 Zeichen, ohne die Endung abzuschneiden", () => {
    const name = pdfFilename({
      stadt: "Melle",
      vorlagennummer: "VO/15479",
      betreff:
        "Bebauungsplan Nr. 118 Ostviertel mit oertlicher Bauvorschrift sowie " +
        "63. Aenderung des Flaechennutzungsplans der Stadt Melle Beschluss ueber " +
        "die oeffentliche Auslegung der Entwuerfe",
    });
    expect(name.length).toBeLessThanOrEqual(120);
    expect(name.endsWith(".pdf")).toBe(true);
    // Vorn steht weiterhin die Identifikation, gekuerzt wird hinten am Betreff.
    expect(name.startsWith("Melle_VO-15479_Bebauungsplan-Nr-118-")).toBe(true);
    // Der Name endet nicht auf einem Trenner ("…-.pdf").
    expect(name).not.toMatch(/[-_]\.pdf$/);
  });

  it("kuerzt auch einen ueberlangen Fallback-Basename mitsamt Endung", () => {
    const name = pdfFilename({ fallback: `${"a".repeat(400)}.pdf` });
    expect(name.length).toBeLessThanOrEqual(120);
    expect(name.length).toBeGreaterThan(100);
    expect(name.endsWith(".pdf")).toBe(true);
  });
});

describe("markiertFilename", () => {
  it("haengt das Kennzeichen vor die Endung", () => {
    expect(markiertFilename("Melle_VO-15479_Bebauungsplan.pdf")).toBe(
      "Melle_VO-15479_Bebauungsplan_markiert.pdf"
    );
  });

  it("haelt die Laengengrenze ein und kuerzt dafuer den Stamm", () => {
    const lang = pdfFilename({
      stadt: "Melle",
      vorlagennummer: "VO/15479",
      betreff: "Bebauungsplan ".repeat(20),
    });
    const markiert = markiertFilename(lang);
    expect(markiert.length).toBeLessThanOrEqual(120);
    expect(markiert.endsWith("_markiert.pdf")).toBe(true);
    expect(markiert).not.toMatch(/[-_]_markiert\.pdf$/);
  });

  it("kommt auch mit einem Namen ohne Endung zurecht", () => {
    expect(markiertFilename("dokument")).toBe("dokument_markiert.pdf");
  });
});
