import { describe, expect, it } from "vitest";
import {
  aktiverReiter,
  mussHochscrollen,
  nachbarReiter,
  sichtbareReiter,
  type ReiterInfo,
} from "./dossier-reiter";

const REITER: ReiterInfo[] = [
  { id: "aktuell", titel: "Aktuelle Gremien", anzahl: 34 },
  { id: "meldungen", titel: "Seit du beobachtest", verborgen: true },
  { id: "funde", titel: "Im Volltext" },
  { id: "quellen", titel: "Quellen", anzahl: 3 },
];

describe("sichtbareReiter", () => {
  it("zeigt die vom Server bekannten Reiter in ihrer Reihenfolge, verborgene nicht", () => {
    expect(sichtbareReiter(REITER, {}).map((r) => r.id)).toEqual([
      "aktuell",
      "funde",
      "quellen",
    ]);
  });

  it("ein Abschnitt, der sich meldet, blendet seinen Reiter an seinem Platz ein", () => {
    const r = sichtbareReiter(REITER, { meldungen: { verborgen: false, anzahl: 4 } });
    expect(r.map((x) => x.id)).toEqual(["aktuell", "meldungen", "funde", "quellen"]);
    expect(r[1].anzahl).toBe(4);
  });

  it("die Zahl eines Reiters kommt nach, sobald der Abschnitt sie kennt", () => {
    const r = sichtbareReiter(REITER, { funde: { anzahl: 97 } });
    expect(r.find((x) => x.id === "funde")?.anzahl).toBe(97);
  });

  it("eine Meldung ohne Angabe zur Sichtbarkeit blendet einen verborgenen Reiter nicht ein", () => {
    const r = sichtbareReiter(REITER, { meldungen: { anzahl: 2, verborgen: undefined } });
    expect(r.map((x) => x.id)).not.toContain("meldungen");
  });

  it("eine Meldung zu einem unbekannten Reiter erfindet keinen neuen", () => {
    expect(sichtbareReiter(REITER, { fremd: { verborgen: false } })).toHaveLength(3);
  });
});

describe("aktiverReiter", () => {
  const sichtbar = sichtbareReiter(REITER, {});

  it("bleibt beim gewählten Reiter, solange es ihn gibt", () => {
    expect(aktiverReiter(sichtbar, "quellen")).toBe("quellen");
  });

  it("fällt auf den ersten zurück, wenn der gewählte verschwindet (Abo beendet)", () => {
    expect(aktiverReiter(sichtbar, "meldungen")).toBe("aktuell");
  });

  it("ohne Reiter gibt es keinen aktiven", () => {
    expect(aktiverReiter([], "aktuell")).toBeNull();
  });
});

describe("nachbarReiter (Pfeiltasten in der Leiste)", () => {
  const ids = ["aktuell", "funde", "quellen"];

  it("Pfeil rechts/links wandert und läuft an den Enden herum", () => {
    expect(nachbarReiter(ids, "aktuell", "ArrowRight")).toBe("funde");
    expect(nachbarReiter(ids, "quellen", "ArrowRight")).toBe("aktuell");
    expect(nachbarReiter(ids, "aktuell", "ArrowLeft")).toBe("quellen");
  });

  it("Pos1/Ende springen an den Anfang bzw. ans Ende", () => {
    expect(nachbarReiter(ids, "funde", "Home")).toBe("aktuell");
    expect(nachbarReiter(ids, "funde", "End")).toBe("quellen");
  });

  it("andere Tasten tun nichts", () => {
    expect(nachbarReiter(ids, "funde", "Enter")).toBeNull();
  });
});

describe("mussHochscrollen", () => {
  // Gemessen wird in Bildschirm-Koordinaten (getBoundingClientRect().top).
  it("klebt die Leiste (der Bereich beginnt oberhalb von ihr), geht es an den Anfang", () => {
    expect(mussHochscrollen(-800, 54)).toBe(true);
  });

  it("steht die Leiste noch an ihrem Platz, springt nichts", () => {
    expect(mussHochscrollen(300, 300)).toBe(false);
  });

  it("Rundungsreste unter einem Pixel zählen nicht als Kleben", () => {
    expect(mussHochscrollen(53.6, 54)).toBe(false);
  });
});
