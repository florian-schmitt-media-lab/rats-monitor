import { describe, it, expect } from "vitest";
import { findDocMeta } from "./pdf-doc-meta";
import type { Vorlage } from "./explorer-data";
import type { Sitzung } from "./sitzungen";

const vorlage: Vorlage = {
  id: "melle:15479",
  slug: "melle",
  stadt: "Melle",
  vorlagennummer: "VO/15479",
  betreff: "Bebauungsplan Ostviertel",
  dienststelle: null,
  vorlagenart: "Beschlussvorlage",
  freigabedatum: "2026-05-02",
  detail_url: null,
  pdf_view_url: "https://x/melle/vorlagen/VO_15479/00_vorlage.pdf",
  dokumente: [
    { rolle: "vorlage", label: "Vorlage", url: "https://x/melle/vorlagen/VO_15479/00_vorlage.pdf", reihenfolge: 0 },
    { rolle: "anlage", label: "Lageplan", url: "https://x/melle/vorlagen/VO_15479/01_lageplan.pdf", reihenfolge: 1 },
  ],
};

const sitzung: Sitzung = {
  id: "melle:s1",
  slug: "melle",
  stadt: "Melle",
  gremium: "Rat der Stadt Melle",
  sitzungsdatum: "2026-05-12",
  oeffentlich: 1,
  detail_url: null,
  dokumente: [
    { doktyp: "Niederschrift", label: "Niederschrift", status: null, freigabedatum: null, url: "https://x/melle/sitzungen/s1/protokoll.pdf" },
  ],
};

describe("findDocMeta", () => {
  it("findet das Hauptdokument einer Vorlage und liefert Nummer und Betreff", () => {
    const m = findDocMeta("https://x/melle/vorlagen/VO_15479/00_vorlage.pdf", [vorlage], []);
    expect(m).toMatchObject({
      stadt: "Melle",
      vorlagennummer: "VO/15479",
      betreff: "Bebauungsplan Ostviertel",
      rolle: "vorlage",
    });
  });

  it("findet eine Anlage und traegt ihr Label mit", () => {
    const m = findDocMeta("https://x/melle/vorlagen/VO_15479/01_lageplan.pdf", [vorlage], []);
    expect(m).toMatchObject({ rolle: "anlage", label: "Lageplan", vorlagennummer: "VO/15479" });
  });

  it("findet ein Sitzungsdokument und liefert Gremium und Datum", () => {
    const m = findDocMeta("https://x/melle/sitzungen/s1/protokoll.pdf", [vorlage], [sitzung]);
    expect(m).toMatchObject({
      stadt: "Melle",
      gremium: "Rat der Stadt Melle",
      sitzungsdatum: "2026-05-12",
      rolle: "Niederschrift",
    });
  });

  // pdfFilename schaltet ueber `vorlagennummer || betreff` ins Vorlagen-Schema.
  // Ein Sitzungsdokument darf deshalb KEINEN betreff mitbringen, sonst hiesse
  // das Protokoll faelschlich wie eine Vorlage.
  it("gibt Sitzungsdokumenten weder Betreff noch Vorlagennummer mit", () => {
    const m = findDocMeta("https://x/melle/sitzungen/s1/protokoll.pdf", [vorlage], [sitzung]);
    expect(m?.betreff).toBeUndefined();
    expect(m?.vorlagennummer).toBeUndefined();
  });

  it("liefert null fuer eine unbekannte URL", () => {
    expect(findDocMeta("https://x/melle/vorlagen/gibtsnicht.pdf", [vorlage], [sitzung])).toBeNull();
  });

  it("findet die Vorlage auch, wenn nur pdf_view_url passt (Alt-Eintrag ohne dokumente)", () => {
    const alt: Vorlage = { ...vorlage, dokumente: undefined };
    const m = findDocMeta("https://x/melle/vorlagen/VO_15479/00_vorlage.pdf", [alt], []);
    expect(m).toMatchObject({ rolle: "vorlage", vorlagennummer: "VO/15479" });
    expect(m?.dokument?.url).toBe("https://x/melle/vorlagen/VO_15479/00_vorlage.pdf");
  });
});
