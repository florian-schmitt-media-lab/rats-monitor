import { describe, it, expect } from "vitest";
import {
  auszugZusatz,
  doktypBucket,
  flattenSitzungsDokumente,
  sitzungsDokToHit,
  DOKTYP_BUCKETS,
  DOKTYP_LABEL,
  type Sitzung,
} from "./sitzungen";

// Eine realistische Sitzung nach dem Schema von s3sitzungen.py (Pipeline-Repo).
const SITZUNG: Sitzung = {
  id: "melle:4711",
  slug: "melle",
  stadt: "Melle",
  kommune: "Melle",
  source_id: 4711,
  gremium: "Rat der Stadt Melle",
  sitzungsdatum: "2026-06-18",
  oeffentlich: 1,
  detail_url: "https://ris.melle.example/to0040.asp?SILFDNR=4711",
  dokumente: [
    {
      doktyp: "protokoll",
      label: "Niederschrift öffentlich",
      status: "freigegeben",
      freigabedatum: "2026-07-01",
      url: "https://storage.googleapis.com/bucket/melle/sitzungen/4711__protokoll.pdf",
    },
    {
      doktyp: "einladung",
      label: "Einladung",
      status: null,
      freigabedatum: null,
      url: "https://storage.googleapis.com/bucket/melle/sitzungen/4711__einladung.pdf",
    },
  ],
};

describe("doktypBucket", () => {
  it("passes the four known doktypen through unchanged", () => {
    expect(doktypBucket("protokoll")).toBe("protokoll");
    expect(doktypBucket("beschlussuebersicht")).toBe("beschlussuebersicht");
    expect(doktypBucket("tagesordnung")).toBe("tagesordnung");
    expect(doktypBucket("einladung")).toBe("einladung");
  });

  it("maps anlage, unknown, null, undefined and empty to 'sonstige'", () => {
    expect(doktypBucket("anlage")).toBe("sonstige");
    expect(doktypBucket("irgendwas-neues")).toBe("sonstige");
    expect(doktypBucket(null)).toBe("sonstige");
    expect(doktypBucket(undefined)).toBe("sonstige");
    expect(doktypBucket("")).toBe("sonstige");
  });
});

describe("flattenSitzungsDokumente", () => {
  it("flattens one entry per document, carrying the sitzung context", () => {
    const flat = flattenSitzungsDokumente([SITZUNG]);
    expect(flat).toHaveLength(2);
    expect(flat[0]).toEqual({
      key: "https://storage.googleapis.com/bucket/melle/sitzungen/4711__protokoll.pdf",
      sitzungId: "melle:4711",
      slug: "melle",
      stadt: "Melle",
      kommune: "Melle",
      gremium: "Rat der Stadt Melle",
      sitzungsdatum: "2026-06-18",
      // Freigabedatum DES DOKUMENTS (hier zwei Wochen nach der Sitzung), nicht
      // der Sitzung — die Heute-Ansicht sortiert danach.
      freigabedatum: "2026-07-01",
      detailUrl: "https://ris.melle.example/to0040.asp?SILFDNR=4711",
      doktyp: "protokoll",
      bucket: "protokoll",
      label: "Niederschrift öffentlich",
      url: "https://storage.googleapis.com/bucket/melle/sitzungen/4711__protokoll.pdf",
    });
    expect(flat[1].doktyp).toBe("einladung");
    expect(flat[1].bucket).toBe("einladung");
    // Strukturell kompatibel zu FacetInput (lib/filter-sort.ts) -> stadtFacet/
    // memberFacet direkt anwendbar. Reiner Compile-Time-Check.
    const facetInput: import("./filter-sort").FacetInput = flat[0];
    expect(facetInput.stadt).toBe("Melle");
  });

  it("skips documents without url", () => {
    const s: Sitzung = {
      ...SITZUNG,
      dokumente: [
        { doktyp: "tagesordnung", label: "TO", status: null, freigabedatum: null, url: null },
        SITZUNG.dokumente![0],
      ],
    };
    const flat = flattenSitzungsDokumente([s]);
    expect(flat).toHaveLength(1);
    expect(flat[0].doktyp).toBe("protokoll");
  });

  it("gives multiple documents of the same doktyp distinct keys", () => {
    const dok = (url: string): Sitzung["dokumente"] extends (infer D)[] | undefined ? D : never => ({
      doktyp: "protokoll",
      label: "Niederschrift",
      status: null,
      freigabedatum: null,
      url,
    });
    const s: Sitzung = {
      ...SITZUNG,
      dokumente: [
        dok("https://storage.googleapis.com/bucket/a.pdf"),
        dok("https://storage.googleapis.com/bucket/b.pdf"),
        // URL-Dublette (RIS listet dasselbe PDF doppelt) -> Fallback-Key.
        dok("https://storage.googleapis.com/bucket/a.pdf"),
      ],
    };
    const flat = flattenSitzungsDokumente([s]);
    const keys = flat.map((d) => d.key);
    expect(new Set(keys).size).toBe(3);
    expect(keys[0]).toBe("https://storage.googleapis.com/bucket/a.pdf");
    expect(keys[1]).toBe("https://storage.googleapis.com/bucket/b.pdf");
    expect(keys[2]).toBe("melle:4711__protokoll__2");
  });

  it("handles empty and missing dokumente lists", () => {
    const ohne: Sitzung = { ...SITZUNG, dokumente: undefined };
    const leer: Sitzung = { ...SITZUNG, dokumente: [] };
    expect(flattenSitzungsDokumente([ohne, leer])).toEqual([]);
  });

  it("falls back to stadt when kommune is missing (Alt-Daten)", () => {
    const alt: Sitzung = { ...SITZUNG, kommune: undefined };
    expect(flattenSitzungsDokumente([alt])[0].kommune).toBe("Melle");
  });
});

describe("DOKTYP_BUCKETS / DOKTYP_LABEL", () => {
  it("has a label for every bucket, in fixed pill order", () => {
    expect(DOKTYP_BUCKETS).toEqual([
      "protokoll",
      "protokollauszug",
      "beschlussuebersicht",
      "tagesordnung",
      "einladung",
      "sonstige",
    ]);
    for (const b of DOKTYP_BUCKETS) {
      expect(DOKTYP_LABEL[b]).toBeTruthy();
    }
  });
});

describe("sitzungsDokToHit", () => {
  it("maps a flat document onto the Hit shape of the SitzungCard", () => {
    const [doc, einladung] = flattenSitzungsDokumente([SITZUNG]);
    const hit = sitzungsDokToHit(doc);
    expect(hit).toMatchObject({
      doc_id: doc.key,
      slug: "melle",
      stadt: "Melle",
      vorlagennummer: null, // Sitzungsdok hat keine Eltern-Vorlage
      rolle: "protokoll",
      label: "Niederschrift öffentlich",
      detail_url: "https://ris.melle.example/to0040.asp?SILFDNR=4711",
      pdf_view_url: doc.url,
      gremium: "Rat der Stadt Melle",
      sitzungsdatum: "2026-06-18",
      sitzung_id: "melle:4711",
      snip: "", // Browse-Modus: kein Such-Snippet
      rank: 0,
    });
    // Hit.id ist numerisch (FTS-rowid-Erbe): deterministisch aus dem Key
    // abgeleitet und fuer verschiedene Dokumente verschieden.
    expect(typeof hit.id).toBe("number");
    expect(sitzungsDokToHit(doc).id).toBe(hit.id);
    expect(sitzungsDokToHit(einladung).id).not.toBe(hit.id);
  });
});

describe("Protokollauszug als eigener Doktyp", () => {
  it("bekommt eine eigene Filterpille zwischen Protokoll und Beschlussübersicht", () => {
    // Der Auszug deckt EINEN Tagesordnungspunkt ab, das Protokoll die ganze
    // Sitzung. In einen Topf geworfen könnte eine Redakteurin nicht mehr
    // filtern, welche Sitzungen wirklich schon eine Niederschrift haben.
    expect(DOKTYP_BUCKETS).toContain("protokollauszug");
    expect(doktypBucket("protokollauszug")).toBe("protokollauszug");
    expect(DOKTYP_LABEL.protokollauszug).toBe("Protokollauszug");
  });

  it("fällt für unbekannte Doktypen weiter auf sonstige", () => {
    expect(doktypBucket("anlage")).toBe("sonstige");
    expect(doktypBucket(null)).toBe("sonstige");
  });
});

describe("auszugZusatz", () => {
  it("gibt bei einem Auszug sein Label zurück, sonst nichts", () => {
    // Im Browse-Modus stehen fünf Auszüge derselben Sitzung als fünf Karten
    // untereinander — alle mit demselben Gremium als Titel und demselben
    // Doktyp-Badge. Erst der TOP macht sie unterscheidbar.
    expect(auszugZusatz("protokollauszug", "Auszug Protokoll TOP 5.2.1"))
      .toBe("Auszug Protokoll TOP 5.2.1");
    expect(auszugZusatz("protokoll", "Niederschrift öffentlich")).toBeNull();
    expect(auszugZusatz("protokollauszug", null)).toBeNull();
    expect(auszugZusatz(null, "irgendwas")).toBeNull();
  });
});
