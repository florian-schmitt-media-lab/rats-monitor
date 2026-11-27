import { expect, test } from "vitest";
import { ansichtsName, entferneAnsicht, merkeAngesehen, speichereAnsicht } from "./mandatstraeger-konto";
import { LEERER_FILTER } from "./mandatstraeger-filter";

test("Zuletzt angesehen: neueste vorn, ohne Doppel, gekappt", () => {
  const vorher = Array.from({ length: 12 }, (_, i) => ({ id: `p-00000${i.toString(16)}`, am: "2026-10-01T00:00:00Z" }));
  const nachher = merkeAngesehen(vorher, "p-000003", "2026-10-07T00:00:00Z");
  expect(nachher[0]).toEqual({ id: "p-000003", am: "2026-10-07T00:00:00Z" });
  expect(nachher).toHaveLength(12);
  expect(nachher.filter((e) => e.id === "p-000003")).toHaveLength(1);
  expect(merkeAngesehen(nachher, "p-ffffff", "2026-10-07T01:00:00Z")).toHaveLength(12);
});

test("eigene Ansichten speichern und entfernen", () => {
  const eins = speichereAnsicht([], { name: "CDU im Kreis", query: "fraktion=CDU" }, "2026-10-07T00:00:00Z", "a1");
  const zwei = speichereAnsicht(eins, { name: "Bürgermeister", query: "amt=1" }, "2026-10-07T01:00:00Z", "a2");
  expect(zwei.map((a) => a.name)).toEqual(["Bürgermeister", "CDU im Kreis"]);
  expect(entferneAnsicht(zwei, "a2").map((a) => a.id)).toEqual(["a1"]);
});

test("Name einer Ansicht aus dem Filter", () => {
  expect(
    ansichtsName(
      { ...LEERER_FILTER, fraktionen: ["CDU"], raenge: [4], kommunen: ["Landkreis Osnabrück"] },
      { gremien: {} },
    ),
  ).toBe("CDU, Fraktionsvorsitz, Landkreis Osnabrück");
  expect(ansichtsName({ ...LEERER_FILTER, gremium: "os:g1", q: "meyer" }, { gremien: { "os:g1": "Rat der Stadt" } })).toBe(
    "Rat der Stadt, „meyer“",
  );
});
