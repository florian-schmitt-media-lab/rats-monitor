import { expect, test } from "vitest";
import { erkenne } from "./suche-erkennung";

const ANGEBOT = {
  kommunen: ["Bramsche", "Melle", "Fürstenau", "Samtgemeinde Fürstenau", "Samtgemeinde Lindental"],
  fraktionen: ["CDU", "SPD", "Grüne", "UWG"],
};

const kurz = (q: string) => erkenne(q, ANGEBOT).map((v) => `${v.rubrik}:${v.label}<${v.wort}`);

test("erkennt Kommune, Fraktion und Amt im Getippten", () => {
  expect(kurz("cdu bram vorsitz")).toEqual([
    "fraktion:CDU<cdu",
    "kommune:Bramsche<bram",
    "amt:Vorsitz (Rat, Fraktion, Ausschuss)<vorsitz",
  ]);
});

test("Kommune auch ohne Vorsatz und mit Umlaut-Ersatz, mehrdeutig beide", () => {
  expect(kurz("lindental")).toEqual(["kommune:Samtgemeinde Lindental<lindental"]);
  expect(kurz("fuerstenau")).toEqual(["kommune:Fürstenau<fuerstenau", "kommune:Samtgemeinde Fürstenau<fuerstenau"]);
});

test("Namen und zu kurze Wörter bleiben Suche", () => {
  expect(kurz("meyer")).toEqual([]);
  expect(kurz("me")).toEqual([]);
  expect(kurz("grün")).toEqual(["fraktion:Grüne<grün"]);
});

test("Ämter", () => {
  expect(kurz("bürgermeister")).toEqual(["amt:Bürgermeister, Landrat<bürgermeister"]);
  expect(kurz("Fraktionsvorsitzende")).toEqual(["amt:Fraktionsvorsitz<Fraktionsvorsitzende"]);
  expect(erkenne("ausschussvorsitz", ANGEBOT)[0]).toMatchObject({ raenge: [5] });
});
