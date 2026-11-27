import { describe, expect, it } from "vitest";
import {
  HEUTE_KOPF_KEY,
  heuteKopf,
  heuteKopfScript,
  merkeHeuteKopf,
  merkeHeuteStoryalarm,
} from "./heute-kopf";

/** Führt das Head-Script aus wie der Browser beim Parsen (s. darstellung.test). */
function fuehreAus(gespeichert: Record<string, string> | "wirft") {
  const attribute: Record<string, string> = {};
  const localStorage = {
    getItem(key: string) {
      if (gespeichert === "wirft") throw new Error("SecurityError");
      return gespeichert[key] ?? null;
    },
  };
  const document = {
    documentElement: {
      setAttribute(name: string, value: string) {
        attribute[name] = value;
      },
    },
  };
  new Function("localStorage", "document", heuteKopfScript())(localStorage, document);
  return attribute;
}

describe("heuteKopf", () => {
  it("die Frage geht dem Band vor", () => {
    expect(heuteKopf({ frage: true, band: true })).toBe("frage");
  });
  it("Band ohne Frage", () => {
    expect(heuteKopf({ frage: false, band: true })).toBe("band");
  });
  it("sonst die Gebietszeile", () => {
    expect(heuteKopf({ frage: false, band: false })).toBe("zeile");
  });
});

describe("heuteKopfScript — Platz vor dem ersten Paint", () => {
  it("setzt Band und Frage als Attribut", () => {
    expect(fuehreAus({ [HEUTE_KOPF_KEY]: "band" })).toEqual({ "data-heute-kopf": "band" });
    expect(fuehreAus({ [HEUTE_KOPF_KEY]: "frage" })).toEqual({ "data-heute-kopf": "frage" });
  });

  it("lässt die Zeile, unbekannte Werte und Leere ohne Attribut", () => {
    // Die Zeile ist der Standard-Platzhalter, ein Attribut dafür wäre doppelt.
    expect(fuehreAus({ [HEUTE_KOPF_KEY]: "zeile" })).toEqual({});
    expect(fuehreAus({ [HEUTE_KOPF_KEY]: "<script>" })).toEqual({});
    expect(fuehreAus({})).toEqual({});
  });

  it("übersteht einen gesperrten localStorage", () => {
    expect(fuehreAus("wirft")).toEqual({});
  });
});

describe("merkeHeuteKopf", () => {
  it("schreibt den Wert unter den Schlüssel, den das Script liest", () => {
    const daten: Record<string, string> = {};
    merkeHeuteKopf(
      { setItem: (k: string, v: string) => void (daten[k] = v) } as unknown as Storage,
      "band"
    );
    expect(fuehreAus(daten)).toEqual({ "data-heute-kopf": "band" });
  });
});

describe("Storyalarm-Kasten vor dem Profil", () => {
  const speicher = (daten: Record<string, string>) =>
    ({
      setItem: (k: string, v: string) => void (daten[k] = v),
    }) as unknown as Storage;

  it("blendet den Kasten vor dem ersten Paint aus, wenn er beim letzten Besuch fehlte", () => {
    const daten: Record<string, string> = {};
    merkeHeuteStoryalarm(speicher(daten), false);
    expect(fuehreAus(daten)).toEqual({ "data-heute-sa": "aus" });
  });

  it("lässt ihn stehen, wenn er beim letzten Besuch da war oder nichts gemerkt ist", () => {
    const daten: Record<string, string> = {};
    merkeHeuteStoryalarm(speicher(daten), false);
    merkeHeuteStoryalarm(speicher(daten), true);
    expect(fuehreAus(daten)).toEqual({});
    expect(fuehreAus({})).toEqual({});
  });

  it("verträgt sich mit dem gemerkten Gebiets-Hinweis", () => {
    const daten: Record<string, string> = {};
    merkeHeuteKopf(speicher(daten), "band");
    merkeHeuteStoryalarm(speicher(daten), false);
    expect(fuehreAus(daten)).toEqual({ "data-heute-kopf": "band", "data-heute-sa": "aus" });
  });
});
