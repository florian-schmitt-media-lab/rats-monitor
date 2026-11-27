import { describe, it, expect } from "vitest";
import {
  dokumentName,
  einladungsDokumente,
  linkFuerTop,
  sitzungPfad,
  sitzungAusPfad,
  sortierteDokumente,
  sortierteTops,
  standSatz,
  terminSatz,
  topKennzeichen,
  zeigtLeerzustand,
} from "./sitzung-detail";
import type { SitzungsTop } from "./sitzungen";

const top = (over: Partial<SitzungsTop> = {}): SitzungsTop => ({
  nummer: "1.",
  betreff: "Eröffnung",
  oeffentlich: true,
  reihenfolge: 0,
  vorlage_source_id: null,
  vorlagennummer: null,
  vorlage_id: null,
  beschlussart: null,
  bemerkung: null,
  ...over,
});

describe("sitzungPfad / sitzungAusPfad", () => {
  it("zerlegt die Id in zwei Pfadsegmente", () => {
    // Zwei Segmente statt eines Doppelpunkts: der wird von Encodern und
    // Copy-Paste-Kontexten uneinheitlich behandelt (mal %3A, mal roh), und
    // dieselbe Sitzung hätte zwei Schreibweisen.
    expect(sitzungPfad("musterstadt:9100296")).toBe("/sitzung/musterstadt/9100296");
  });

  it("kodiert Sonderzeichen in der Quell-Kennung", () => {
    expect(sitzungPfad("melle:2026-06-30_rat der stadt")).toBe(
      "/sitzung/melle/2026-06-30_rat%20der%20stadt"
    );
  });

  it("setzt die Id aus den Segmenten wieder zusammen", () => {
    expect(sitzungAusPfad("musterstadt", "9100296")).toBe("musterstadt:9100296");
  });

  it("ist ein Roundtrip", () => {
    const id = "lindental:2026-05-12_rat";
    const pfad = sitzungPfad(id)!;
    const [, , slug, sourceId] = pfad.split("/");
    expect(sitzungAusPfad(slug, decodeURIComponent(sourceId))).toBe(id);
  });

  it("liefert für eine Id ohne Doppelpunkt keinen Pfad", () => {
    expect(sitzungPfad("kaputt")).toBeNull();
    expect(sitzungPfad("")).toBeNull();
  });

  it("teilt nur am ERSTEN Doppelpunkt", () => {
    expect(sitzungPfad("melle:a:b")).toBe("/sitzung/melle/a%3Ab");
  });
});

describe("sortierteTops", () => {
  it("sortiert nach reihenfolge, nicht nach der Nummer", () => {
    // "Ö 10" stünde als String vor "Ö 2".
    const tops = [
      top({ nummer: "Ö 10", reihenfolge: 9 }),
      top({ nummer: "Ö 2", reihenfolge: 1 }),
    ];
    expect(sortierteTops(tops).map((t) => t.nummer)).toEqual(["Ö 2", "Ö 10"]);
  });

  it("lässt die Eingabe unverändert", () => {
    const tops = [top({ reihenfolge: 2 }), top({ reihenfolge: 1 })];
    sortierteTops(tops);
    expect(tops[0].reihenfolge).toBe(2);
  });

  it("verträgt fehlende Tops", () => {
    expect(sortierteTops(undefined)).toEqual([]);
    expect(sortierteTops([])).toEqual([]);
  });
});

describe("zeigtLeerzustand", () => {
  it("meldet den Leerzustand, wenn die Quelle keine Tagesordnung hergibt", () => {
    // Feld fehlt = nie nachgesehen (vergangene Sitzung, nur Dokumente erfasst).
    expect(zeigtLeerzustand(undefined)).toBe(true);
    // Leere Liste = nachgesehen, nichts gefunden.
    expect(zeigtLeerzustand([])).toBe(true);
  });

  it("meldet ihn nicht, sobald ein Punkt vorliegt", () => {
    expect(zeigtLeerzustand([top()])).toBe(false);
  });
});

describe("linkFuerTop", () => {
  it("verlinkt eine aufgelöste Vorlage auf ihre Detailseite", () => {
    // Vorher zeigte der Link auf /explorer?q=<id>. Der Metadaten-Haystack des
    // Explorers kennt die interne Id aber gar nicht (recordMatchesText liest
    // Betreff, Vorlagennummer und Kommune) — der Link lief in null Treffer.
    expect(linkFuerTop(top({ vorlage_id: "musterstadt:9100444" }), null)).toEqual({
      art: "vorlage",
      href: "/vorlage/musterstadt/9100444",
    });
  });

  it("nimmt bei kaputter Vorlagen-Id den RIS-Link statt eines toten Links", () => {
    expect(linkFuerTop(top({ vorlage_id: "kaputt" }), "https://example.invalid/x")).toEqual({
      art: "extern",
      href: "https://example.invalid/x",
    });
  });

  it("fällt auf den externen RIS-Link zurück", () => {
    expect(linkFuerTop(top(), "https://example.invalid/to010?SILFDNR=1")).toEqual({
      art: "extern",
      href: "https://example.invalid/to010?SILFDNR=1",
    });
  });

  it("liefert ohne beides gar keinen Link", () => {
    expect(linkFuerTop(top(), null)).toBeNull();
  });

  it("bevorzugt die Vorlage vor dem externen Link", () => {
    const l = linkFuerTop(top({ vorlage_id: "melle:1" }), "https://example.invalid/x");
    expect(l?.art).toBe("vorlage");
  });
});

describe("topKennzeichen", () => {
  it("kennzeichnet einen nichtöffentlichen Punkt", () => {
    expect(topKennzeichen(top({ oeffentlich: false }))).toBe("nichtöffentlich");
  });

  it("kennzeichnet einen öffentlichen Punkt gar nicht", () => {
    // Öffentlich ist der Normalfall; ein Etikett daran wäre Rauschen.
    expect(topKennzeichen(top({ oeffentlich: true }))).toBeNull();
  });

  it("sagt nichts, wenn die Quelle nichts hergibt", () => {
    // regisafe trägt keine Markierung — dort wäre jede Aussage geraten.
    expect(topKennzeichen(top({ oeffentlich: null }))).toBeNull();
  });
});

describe("standSatz", () => {
  it("nennt den Stand der Tagesordnung", () => {
    expect(standSatz("2026-06-28")).toBe("Tagesordnung, Stand 28.06.2026");
  });

  it("formuliert über dem Leerzustand anders", () => {
    // „Tagesordnung, Stand 11.08." direkt über „liegt keine Tagesordnung vor"
    // liest sich wie ein Widerspruch.
    expect(standSatz("2026-08-11", true)).toBe("Zuletzt nachgesehen am 11.08.2026");
  });

  it("lässt den Satz weg, wenn kein Stand bekannt ist", () => {
    expect(standSatz(null)).toBeNull();
    expect(standSatz(undefined)).toBeNull();
    expect(standSatz("")).toBeNull();
  });
});

// ---------------------------------------------------------------------------
// Termin-Satz (Datum + Uhrzeit)
// ---------------------------------------------------------------------------
describe("terminSatz", () => {
  it("haengt die Uhrzeit an das Datum", () => {
    expect(terminSatz("2026-08-20", "16:30")).toBe("20.08.2026, 16:30 Uhr");
  });

  it("nennt nur das Datum, wenn die Quelle keine Zeit hergibt", () => {
    // 18 der 28 Kommunen liefern zwar eine, aber laengst nicht zu jeder Sitzung
    // — eine erfundene Anfangszeit waere schlimmer als gar keine.
    expect(terminSatz("2026-08-20", null)).toBe("20.08.2026");
    expect(terminSatz("2026-08-20", undefined)).toBe("20.08.2026");
  });

  it("sagt offen, wenn nicht einmal der Termin bekannt ist", () => {
    expect(terminSatz(null, "16:30")).toBe("Termin unbekannt");
    expect(terminSatz(null, null)).toBe("Termin unbekannt");
  });
});

describe("Unterlagen-Liste mit Protokollauszügen", () => {
  const d = (doktyp: string, label: string) => ({ doktyp, label, url: `https://x/${label}.pdf` });

  it("nennt einen Auszug bei seinem TOP, alle anderen bei ihrem Doktyp", () => {
    // "Protokollauszug" 74× untereinander sagt nichts. Die Information steht im
    // Label, das adapter_oparl aus TOP-Nummer und Betreff baut.
    expect(dokumentName(d("protokollauszug", "TOP 2.1 · Stadtbücherei")))
      .toBe("TOP 2.1 · Stadtbücherei");
    expect(dokumentName(d("protokoll", "Niederschrift öffentlich"))).toBe("Protokoll");
    expect(dokumentName(d("einladung", "Einladung"))).toBe("Einladung");
  });

  it("fällt für einen Auszug ohne Label auf den Doktyp zurück", () => {
    expect(dokumentName({ doktyp: "protokollauszug", label: null, url: "https://x/y.pdf" }))
      .toBe("Protokollauszug");
  });

  it("sortiert Auszüge hinter die sitzungsweiten Unterlagen", () => {
    // Eine Musterstädter Ratssitzung bringt bis zu 74 Auszüge mit; stünden sie
    // vorn, wäre die Niederschrift nicht mehr zu finden.
    const docs = [
      d("protokollauszug", "TOP 1 · Ladung"),
      d("protokoll", "Niederschrift"),
      d("protokollauszug", "TOP 2 · Haushalt"),
      d("einladung", "Einladung"),
    ];
    expect(sortierteDokumente(docs).map((x) => x.label)).toEqual([
      "Niederschrift", "Einladung", "TOP 1 · Ladung", "TOP 2 · Haushalt",
    ]);
  });
});

// --- Sitzungsvorschau: welche Dokumente sie speisen ------------------------
describe("einladungsDokumente", () => {
  const einladung = { doktyp: "einladung", label: "Bekanntmachung", url: "a.pdf" };
  const protokoll = { doktyp: "protokoll", label: "Niederschrift", url: "b.pdf" };

  it("liefert nur Einladungen, in Quell-Reihenfolge", () => {
    const zweite = { doktyp: "einladung", label: "Nachtrag", url: "c.pdf" };
    expect(einladungsDokumente([protokoll, einladung, zweite])).toEqual([einladung, zweite]);
  });

  it("lässt Einladungen ohne URL aus", () => {
    expect(einladungsDokumente([{ doktyp: "einladung", label: "x", url: null }])).toEqual([]);
  });

  it("verträgt eine fehlende Dokumentliste", () => {
    expect(einladungsDokumente(undefined)).toEqual([]);
  });
});
