// Der Sidecar-Key-Port ist ein Python↔TS-Vertrag: er muss exakt das liefern,
// was build_fulltext_db.py (_sanitize + _docid_from_url + _text_key) beim
// Schreiben der Sidecars herleitet — jede Abweichung heißt 404 statt Volltext.
// Die Fälle spiegeln test_build_fulltext_db.py und realistische URLs aus explorer.json.
import { describe, expect, it } from "vitest";
import { PUBLIC_BASE, type Dokument, type Vorlage } from "./explorer-data";
import {
  OCR_BLANK_BESTAETIGT,
  anlagenFuerDeckblatt,
  docIdFromUrl,
  mainDocument,
  sanitizeKey,
  sidecarMarkupUrl,
  sidecarTextUrl,
  sitzungsSidecarTextUrl,
} from "./text-sidecar";

const BASE = PUBLIC_BASE;

function rec(slug: string, over: Partial<Vorlage> = {}): Vorlage {
  return {
    id: `${slug}:1`,
    slug,
    stadt: null,
    vorlagennummer: null,
    betreff: null,
    dienststelle: null,
    vorlagenart: null,
    freigabedatum: null,
    detail_url: null,
    pdf_view_url: null,
    dokumente: [],
    ...over,
  };
}

function doc(url: string | null, over: Partial<Dokument> = {}): Dokument {
  return { rolle: "vorlage", label: "Vorlage", url, reihenfolge: 0, ...over };
}

describe("sanitizeKey (Port von build_fulltext_db._sanitize)", () => {
  it("ersetzt Slashes/Backslashes und Whitespace durch Unterstriche", () => {
    expect(sanitizeKey("a/b\\c d\te")).toBe("a_b_c_d_e");
  });

  it("entfernt alles außer [A-Za-z0-9._-] (Umlaute fallen weg)", () => {
    expect(sanitizeKey("Anlage Übersicht (2)")).toBe("Anlage_bersicht_2");
  });

  it("fällt bei leerem Ergebnis auf 'vorlage' zurück (wie Python `or 'vorlage'`)", () => {
    expect(sanitizeKey("")).toBe("vorlage");
    expect(sanitizeKey("äöü§")).toBe("vorlage");
  });
});

describe("docIdFromUrl (Port von build_fulltext_db._docid_from_url)", () => {
  it("leitet die docid aus einer Ordner-pro-Vorlage-URL ab (Stem__Datei)", () => {
    const v = rec("melle");
    const d = doc(`${BASE}/melle/vorlagen/15442/00_vorlage.pdf`);
    expect(docIdFromUrl(v, d)).toBe("15442__00_vorlage");
  });

  it("streift .PDF case-insensitiv", () => {
    const v = rec("melle");
    const d = doc(`${BASE}/melle/vorlagen/15442/01_anlage.PDF`);
    expect(docIdFromUrl(v, d)).toBe("15442__01_anlage");
  });

  it("behält Punkte im Stem (Ergänzungsvorlage)", () => {
    const v = rec("musterstadt");
    const d = doc(`${BASE}/musterstadt/vorlagen/BV-31_2025_Erg._1./00_vorlage.pdf`);
    expect(docIdFromUrl(v, d)).toBe("BV-31_2025_Erg._1.__00_vorlage");
  });

  it("Fallback bei fremder URL: id + reihenfolge + label", () => {
    const v = rec("melle", { id: "melle:0042" });
    const d = doc("https://example.com/x.pdf", { reihenfolge: 3, label: "Anlage 1" });
    expect(docIdFromUrl(v, d)).toBe("melle0042__03_Anlage_1");
  });

  it("Fallback ohne reihenfolge nutzt 'xx'; leeres Label wird wie in Python zu 'vorlage'", () => {
    const v = rec("melle", { id: "", vorlagennummer: "V-7" });
    const d = doc("https://example.com/x.pdf", { reihenfolge: null, label: null, rolle: null });
    expect(docIdFromUrl(v, d)).toBe("V-7__xx_vorlage");
  });
});

describe("mainDocument (Port von build_summaries._vorlage_doc)", () => {
  it("bevorzugt rolle=='vorlage'", () => {
    const anlage = doc("u1", { rolle: "anlage" });
    const vorlage = doc("u2", { rolle: "vorlage" });
    expect(mainDocument(rec("melle", { dokumente: [anlage, vorlage] }))).toBe(vorlage);
  });

  it("synthetisiert pdf_view_url als Vorlage-Dokument, wenn nicht in dokumente[]", () => {
    const anlage = doc("u1", { rolle: "anlage" });
    const v = rec("melle", { dokumente: [anlage], pdf_view_url: "u9" });
    expect(mainDocument(v)?.url).toBe("u9");
    expect(mainDocument(v)?.rolle).toBe("vorlage");
  });

  it("fällt aufs erste Dokument zurück, null ohne Dokumente", () => {
    const anlage = doc("u1", { rolle: "anlage" });
    expect(mainDocument(rec("melle", { dokumente: [anlage] }))).toBe(anlage);
    expect(mainDocument(rec("melle"))).toBeNull();
  });
});

describe("sidecarTextUrl", () => {
  it("baut die öffentliche Sidecar-URL <base>/<slug>/text/<docid>.txt", () => {
    const v = rec("melle");
    const d = doc(`${BASE}/melle/vorlagen/15442/00_vorlage.pdf`);
    expect(sidecarTextUrl(v, d)).toBe(`${BASE}/melle/text/15442__00_vorlage.txt`);
  });
});

describe("sidecarMarkupUrl", () => {
  it("baut die Markup-URL <base>/<slug>/markup/<docid>.txt aus derselben docid", () => {
    // Beide Artefakte eines Dokuments teilen sich die docid — sonst fände das
    // Frontend zu einem vorhandenen Klartext-Sidecar kein Markup.
    const v = rec("melle");
    const d = doc(`${BASE}/melle/vorlagen/15442/00_vorlage.pdf`);
    expect(sidecarMarkupUrl(v, d)).toBe(`${BASE}/melle/markup/15442__00_vorlage.txt`);
    expect(sidecarMarkupUrl(v, d).replace("/markup/", "/text/")).toBe(
      sidecarTextUrl(v, d),
    );
  });
});

// ---------------------------------------------------------------------------
// Sitzungs-PDFs: eigener Namensraum (Praefix "sitzung__")
// ---------------------------------------------------------------------------
describe("sitzungsSidecarTextUrl", () => {
  // Referenzwerte aus der Python-Seite gezogen
  // (build_sitzungs_summaries._sidecar), nicht nachgerechnet.
  it("spiegelt den sitzungen/-Pfad ins text/-Layout", () => {
    expect(
      sitzungsSidecarTextUrl(
        "melle",
        `${PUBLIC_BASE}/melle/sitzungen/2026-09-24_BAU/einladung_123.pdf`,
      ),
    ).toBe(
      `${PUBLIC_BASE}/melle/text/sitzung__2026-09-24_BAU__einladung_123.txt`,
    );
  });

  it("normalisiert Leerzeichen und die Endung wie Python", () => {
    expect(
      sitzungsSidecarTextUrl(
        "musterstadt",
        `${PUBLIC_BASE}/musterstadt/sitzungen/4417/einladung 1.PDF`,
      ),
    ).toBe(`${PUBLIC_BASE}/musterstadt/text/sitzung__4417__einladung_1.txt`);
  });

  it("gibt leer zurück, wenn der Slug im Pfad fehlt", () => {
    // Lieber kein Sidecar als eines, das auf ein fremdes Dokument zeigt.
    expect(sitzungsSidecarTextUrl("melle", "https://x/andere/pfad.pdf")).toBe("");
    expect(sitzungsSidecarTextUrl("melle", "")).toBe("");
  });
});

// Zwilling von build_summaries._anlagen_text (test_summaries_deckblatt.py):
// ein von der OCR als „blank" bestätigtes Deckblatt nimmt den Text der Anlagen.
describe("anlagenFuerDeckblatt", () => {
  const base = `${PUBLIC_BASE}/musterstadt/vorlagen/3150/`;
  const v = {
    id: "musterstadt:3150",
    slug: "musterstadt",
    pdf_view_url: `${base}00_vorlage.pdf`,
    dokumente: [
      { rolle: "vorlage", label: "Vorlage", url: `${base}00_vorlage.pdf`, reihenfolge: 0 },
      { rolle: "anlage", label: "Anfrage", url: `${base}01_Anfrage.pdf`, reihenfolge: 1 },
      { rolle: "anlage", label: "Antwort", url: `${base}02_Antwort.pdf`, reihenfolge: 2 },
    ],
  } as unknown as Vorlage;

  it("liefert die Anlagen in Reihenfolge, wenn die OCR das Deckblatt bestätigt hat", () => {
    const blank = new Map([["musterstadt/text/3150__00_vorlage.txt", 2]]);
    expect(anlagenFuerDeckblatt(v, blank).map((d) => d.url)).toEqual([
      `${base}01_Anfrage.pdf`,
      `${base}02_Antwort.pdf`,
    ]);
  });

  it("liefert nichts ohne OCR-Beleg (Scan, dessen OCR noch aussteht)", () => {
    expect(anlagenFuerDeckblatt(v, new Map())).toEqual([]);
  });
});

describe("anlagenFuerDeckblatt – Schwelle", () => {
  it("braucht die bestätigte Zahl leerer OCR-Läufe", () => {
    const base = `${PUBLIC_BASE}/musterstadt/vorlagen/3150/`;
    const v = {
      id: "musterstadt:3150",
      slug: "musterstadt",
      dokumente: [
        { rolle: "vorlage", label: "Vorlage", url: `${base}00_vorlage.pdf`, reihenfolge: 0 },
        { rolle: "anlage", label: "Anfrage", url: `${base}01_Anfrage.pdf`, reihenfolge: 1 },
      ],
    } as unknown as Vorlage;
    const key = "musterstadt/text/3150__00_vorlage.txt";
    expect(anlagenFuerDeckblatt(v, new Map([[key, 1]]))).toEqual([]);
    expect(anlagenFuerDeckblatt(v, new Map([[key, OCR_BLANK_BESTAETIGT]]))).toHaveLength(1);
  });
});
