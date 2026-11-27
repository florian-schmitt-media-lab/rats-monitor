import { describe, expect, it } from "vitest";
import type { Gremium, GremienIndex } from "./gremien";
import { sucheGremien, SUCHE_MAX } from "./gremien-suche";

const g = (id: string, name: string, extra: Partial<Gremium> = {}): Gremium => ({
  id,
  name,
  art: "Ausschuss",
  detail_url: null,
  vorsitz: null,
  mitglieder: [],
  fraktionen: {},
  ...extra,
});

const INDEX: GremienIndex = {
  melle: [g("melle:1", "Bau- und Umweltausschuss"), g("melle:2", "Rat der Stadt Melle", { art: "Rat" })],
  musterstadt: [
    g("musterstadt:3", "Ausschuss für Stadtentwicklung und Umwelt"),
    g("musterstadt:4", "Umweltausschuss (alt)", { aufgeloest: true }),
  ],
  heide: [
    g("heide:5", "Bauausschuss", { kommune: "Gemeinde Musterkate" }),
    g("heide:6", "Bauausschuss", { kommune: "Gemeinde Talort" }),
  ],
};
const NAMEN = { melle: "Melle", musterstadt: "Musterstadt", heide: "Amt Beispielheide" };

describe("sucheGremien", () => {
  it("findet über Teile des Namens, ohne Groß- und Kleinschreibung", () => {
    const t = sucheGremien(INDEX, "umwelt", { namen: NAMEN });
    expect(t.map((x) => x.id)).toEqual(["musterstadt:3", "melle:1"]);
    expect(t[1]).toEqual({
      slug: "melle",
      stadt: "Melle",
      id: "melle:1",
      name: "Bau- und Umweltausschuss",
      kommune: null,
      art: "Ausschuss",
    });
  });

  it("lässt aufgelöste Gremien weg, sie tagen nicht mehr", () => {
    expect(sucheGremien(INDEX, "umweltausschuss", { namen: NAMEN }).map((x) => x.id)).not.toContain(
      "musterstadt:4",
    );
  });

  it("verlangt jedes Wort, auch die Kommune („bau melle“)", () => {
    expect(sucheGremien(INDEX, "bau melle", { namen: NAMEN }).map((x) => x.id)).toEqual(["melle:1"]);
    expect(sucheGremien(INDEX, "bauausschuss talort", { namen: NAMEN }).map((x) => x.id)).toEqual(["heide:6"]);
  });

  it("grenzt auf ein Portal ein und führt gleichnamige Gremien mit ihrer Kommune", () => {
    const t = sucheGremien(INDEX, "bauaus", { slug: "heide", namen: NAMEN });
    expect(t.map((x) => [x.id, x.kommune])).toEqual([
      ["heide:5", "Gemeinde Musterkate"],
      ["heide:6", "Gemeinde Talort"],
    ]);
  });

  it("stellt Treffer am Namensanfang vor Treffer mitten im Namen", () => {
    const t = sucheGremien(INDEX, "ausschuss", { namen: NAMEN });
    expect(t[0].id).toBe("musterstadt:3");
    expect(t.slice(1).map((x) => x.id)).toEqual(["melle:1", "heide:5", "heide:6"]);
  });

  it("antwortet erst ab zwei Zeichen und höchstens mit SUCHE_MAX Treffern", () => {
    expect(sucheGremien(INDEX, "b", { namen: NAMEN })).toEqual([]);
    const viele: GremienIndex = {
      x: Array.from({ length: 40 }, (_, i) => g(`x:${i}`, `Ausschuss ${i}`)),
    };
    expect(sucheGremien(viele, "ausschuss", {})).toHaveLength(SUCHE_MAX);
  });

  it("fällt ohne Namenstabelle auf den Slug als Stadt zurück", () => {
    expect(sucheGremien(INDEX, "rat der stadt", {})[0].stadt).toBe("melle");
  });
});
