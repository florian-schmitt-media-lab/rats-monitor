import { expect, test } from "vitest";
import { filterAusUrl, filterInUrl } from "./mandatstraeger-url";
import { LEERER_FILTER } from "./mandatstraeger-filter";

test("ein gesetzter Filter übersteht den Weg durch die URL", () => {
  const f = {
    ...LEERER_FILTER,
    q: "meyer",
    kommunen: ["Melle", "Samtgemeinde Lindental"],
    fraktionen: ["CDU"],
    raenge: [1, 4],
    gremium: "musterstadt:g1",
    status: ["ehemalig" as const],
    merkmale: ["kontakt" as const],
  };
  const url = filterInUrl(f, new URLSearchParams("p=p-abc123"));
  expect(url.get("p")).toBe("p-abc123");
  expect(filterAusUrl(url)).toEqual(f);
});

test("leerer Filter hinterlässt keine Parameter, Müll fällt weg", () => {
  expect(filterInUrl(LEERER_FILTER, new URLSearchParams("fraktion=SPD")).toString()).toBe("");
  expect(filterAusUrl(new URLSearchParams("amt=x,9,2&status=quatsch&merkmal=foto,nix"))).toEqual({
    ...LEERER_FILTER,
    raenge: [2],
    merkmale: ["foto"],
  });
});

test("ganzes Gebiet", () => {
  const url = filterInUrl({ ...LEERER_FILTER, ganzesGebiet: true }, new URLSearchParams());
  expect(url.toString()).toBe("kommune=alle");
  expect(filterAusUrl(url).ganzesGebiet).toBe(true);
});
