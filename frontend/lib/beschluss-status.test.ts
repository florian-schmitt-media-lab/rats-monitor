import { describe, expect, it } from "vitest";
import {
  ERGEBNIS_LABEL,
  ERGEBNIS_REIHENFOLGE,
  badgeText,
  ergebnisFacette,
  mehrheitFacette,
  type StatusEintrag,
} from "./beschluss-status";

const ARTEN = new Set(["Beschlussvorlage", "Antrag", "Änderungsantrag"]);
const HEUTE = "2026-08-24";

function V(
  over: {
    vorlagenart?: string | null;
    beratungen?: { sitzungsdatum?: string | null }[];
  } = {}
) {
  return {
    vorlagenart: "Beschlussvorlage",
    beratungen: [] as { sitzungsdatum?: string | null }[],
    ...over,
  };
}

const BESCHLOSSEN: StatusEintrag = { ergebnis: "angenommen", mehrheit: "einstimmig" };

describe("ergebnisFacette", () => {
  it("nimmt das belegte Ergebnis, egal wann die Sitzungen lagen", () => {
    expect(ergebnisFacette(V(), BESCHLOSSEN, HEUTE, ARTEN)).toBe("angenommen");
  });

  it("liefert nichts für Arten, die gar nicht beschlossen werden", () => {
    // Eine Mitteilungsvorlage soll nicht als „noch nicht beraten" mitgezählt
    // werden — sonst besteht die Facette zur Hälfte aus Rauschen.
    expect(ergebnisFacette(V({ vorlagenart: "Mitteilungsvorlage" }), undefined, HEUTE, ARTEN))
      .toBeNull();
  });

  it("ohne Eintrag und ohne vergangene Station: noch nicht beraten", () => {
    expect(ergebnisFacette(V(), undefined, HEUTE, ARTEN)).toBe("geplant");
    expect(
      ergebnisFacette(V({ beratungen: [{ sitzungsdatum: "2026-09-10" }] }), undefined, HEUTE, ARTEN)
    ).toBe("geplant");
  });

  it("ohne Eintrag, aber mit vergangener Station: beraten, Ergebnis offen", () => {
    expect(
      ergebnisFacette(V({ beratungen: [{ sitzungsdatum: "2026-06-17" }] }), undefined, HEUTE, ARTEN)
    ).toBe("beraten");
  });

  it("eine bereits gelaufene Vorberatung zählt, auch wenn der Rat erst noch tagt", () => {
    // Die Vorlage WAR im Ausschuss; „noch nicht beraten" wäre schlicht falsch.
    expect(
      ergebnisFacette(
        V({ beratungen: [{ sitzungsdatum: "2026-06-17" }, { sitzungsdatum: "2026-09-10" }] }),
        undefined,
        HEUTE,
        ARTEN
      )
    ).toBe("beraten");
  });

  it("die Sitzung von heute gilt noch als anstehend", () => {
    expect(
      ergebnisFacette(V({ beratungen: [{ sitzungsdatum: HEUTE }] }), undefined, HEUTE, ARTEN)
    ).toBe("geplant");
  });

  it("undatierte Stationen entscheiden nichts", () => {
    // Musterstadts Verwaltungsausschuss tagt nichtöffentlich, die Quelle nennt
    // dazu nie einen Termin. Eine solche Zeile darf den Stand nicht kippen.
    expect(
      ergebnisFacette(V({ beratungen: [{ sitzungsdatum: null }] }), undefined, HEUTE, ARTEN)
    ).toBe("geplant");
  });

  it("ein unklares Urteil ist beraten, nicht geplant", () => {
    // Das Modell hat den Auszug gesehen und nichts Belastbares gefunden — die
    // Vorlage war also in jedem Fall auf der Tagesordnung.
    expect(
      ergebnisFacette(V(), { ergebnis: "unklar", mehrheit: "unklar" }, HEUTE, ARTEN)
    ).toBe("beraten");
  });

  it("kennt für jeden Facettenwert eine Beschriftung", () => {
    for (const wert of ERGEBNIS_REIHENFOLGE) {
      expect(ERGEBNIS_LABEL[wert]).toBeTruthy();
    }
  });
});

describe("mehrheitFacette", () => {
  it("gibt das Abstimmungsverhältnis eines belegten Ergebnisses", () => {
    expect(mehrheitFacette(BESCHLOSSEN)).toBe("einstimmig");
  });

  it("liefert nichts, wo kein Ergebnis belegt ist", () => {
    // Sonst zöge „unklar" alle 2.000 unbelegten Vorlagen an und die Facette
    // sagte nichts mehr aus.
    expect(mehrheitFacette(undefined)).toBeNull();
    expect(mehrheitFacette({ ergebnis: "unklar", mehrheit: "unklar" })).toBeNull();
  });

  it("fällt auf unklar zurück, wenn das Protokoll nicht abstimmte", () => {
    expect(mehrheitFacette({ ergebnis: "angenommen", mehrheit: "" })).toBe("unklar");
  });
});

describe("badgeText", () => {
  it("setzt das Abstimmungsverhältnis vor das Ergebnis", () => {
    expect(badgeText({ ergebnis: "angenommen", mehrheit: "einstimmig" }))
      .toBe("einstimmig angenommen");
    expect(badgeText({ ergebnis: "empfohlen", mehrheit: "mehrheitlich" }))
      .toBe("mehrheitlich empfohlen");
  });

  it("lässt die Mehrheit weg, wenn das Protokoll keine nennt", () => {
    expect(badgeText({ ergebnis: "angenommen", mehrheit: "unklar" })).toBe("angenommen");
  });

  it("zeigt kein Etikett, wo nichts belegt ist", () => {
    // Abwesenheit von Wissen gehört in den Filter, nicht auf die Karte.
    expect(badgeText(undefined)).toBeNull();
    expect(badgeText({ ergebnis: "unklar", mehrheit: "unklar" })).toBeNull();
  });
});
