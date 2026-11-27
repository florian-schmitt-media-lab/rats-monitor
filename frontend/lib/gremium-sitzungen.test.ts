import { describe, it, expect } from "vitest";
import { sitzungenDesGremiums } from "./gremium-sitzungen";
import { buildGremiumLookup, type Gremium } from "./gremien";
import type { Sitzung } from "./sitzungen";

function gremium(id: string, name: string, extra: Partial<Gremium> = {}): Gremium {
  return {
    id,
    name,
    art: "Ausschuss",
    detail_url: null,
    vorsitz: null,
    mitglieder: [],
    fraktionen: {},
    ...extra,
  };
}

function sitzung(id: string, gremiumName: string, datum: string | null, extra: Partial<Sitzung> = {}): Sitzung {
  const slug = id.split(":")[0];
  return {
    id,
    slug,
    stadt: "Musterstadt",
    gremium: gremiumName,
    sitzungsdatum: datum,
    oeffentlich: 1,
    detail_url: null,
    ...extra,
  };
}

const schule = gremium("musterstadt:gr_1", "Schul- und Sportausschuss");
const rat = gremium("musterstadt:gr_2", "Rat der Stadt Musterstadt");
const lookups = { musterstadt: buildGremiumLookup([schule, rat]) };
const HEUTE = "2026-09-23";

describe("sitzungenDesGremiums", () => {
  it("findet die Sitzungen des Gremiums im Zeitraum, neueste zuerst, mit Sprung zur Sitzungsseite", () => {
    const sitzungen = [
      sitzung("musterstadt:s1", "Schul- und Sportausschuss", "2026-08-27"),
      sitzung("musterstadt:s2", "Rat der Stadt Musterstadt", "2026-09-01"),
      sitzung("musterstadt:s3", "Schul- und Sportausschuss", "2026-09-17", { uhrzeit: "17:00" }),
      sitzung("musterstadt:s0", "Schul- und Sportausschuss", "2026-06-11"),
    ];
    const res = sitzungenDesGremiums(sitzungen, schule, lookups, { mfrom: "2026-08-24", mto: "" }, HEUTE);
    expect(res.map((s) => s.id)).toEqual(["musterstadt:s3", "musterstadt:s1"]);
    expect(res[0]).toMatchObject({
      pfad: "/sitzung/musterstadt/s3",
      datum: "2026-09-17",
      uhrzeit: "17:00",
      anstehend: false,
    });
  });

  it("erkennt die Schreibweisen des Sitzungskalenders und lässt gleichnamige Gremien anderer Kommunen draußen", () => {
    const melleSchule = gremium("melle:gr_9", "Schul- und Sportausschuss");
    const sitzungen = [
      sitzung("musterstadt:s1", "Schul- und Sportausschuss, 4/2026", "2026-09-10"),
      sitzung("musterstadt:s2", "Sitzung des Schul- und Sportausschusses", "2026-09-03"),
      sitzung("melle:s3", "Schul- und Sportausschuss", "2026-09-04", { stadt: "Melle" }),
    ];
    const res = sitzungenDesGremiums(
      sitzungen,
      schule,
      { ...lookups, melle: buildGremiumLookup([melleSchule]) },
      { mfrom: "", mto: "" },
      HEUTE,
    );
    expect(res.map((s) => s.id)).toEqual(["musterstadt:s1", "musterstadt:s2"]);
  });

  it("markiert Sitzungen nach heute als anstehend", () => {
    const sitzungen = [
      sitzung("musterstadt:s1", "Schul- und Sportausschuss", "2026-09-23"),
      sitzung("musterstadt:s2", "Schul- und Sportausschuss", "2026-10-08"),
    ];
    const res = sitzungenDesGremiums(sitzungen, schule, lookups, { mfrom: "", mto: "" }, HEUTE);
    expect(res.map((s) => [s.id, s.anstehend])).toEqual([
      ["musterstadt:s2", true],
      ["musterstadt:s1", false],
    ]);
  });

  it("nennt im Amtsportal die Gemeinde je Sitzung und lässt Sitzungen ohne sichere Zuordnung weg", () => {
    // Amt Beispielheide: dieselbe "Gemeindevertretung" je Mitgliedsgemeinde. Die
    // Filter-Option bündelt sie, die Historie muss sagen, welche getagt hat.
    const musterkate = gremium("heide:gr_1", "Gemeindevertretung", { kommune: "Gemeinde Musterkate" });
    const talort = gremium("heide:gr_2", "Gemeindevertretung", { kommune: "Gemeinde Talort" });
    const sitzungen = [
      sitzung("heide:s1", "Gemeindevertretung", "2026-09-10", { kommune: "Gemeinde Talort" }),
      sitzung("heide:s2", "Gemeindevertretung", "2026-09-05", { kommune: "Gemeinde Musterkate" }),
      // Ohne Kommune ist nicht zu sagen, welche Gemeindevertretung das war.
      sitzung("heide:s3", "Gemeindevertretung", "2026-09-01"),
    ];
    const res = sitzungenDesGremiums(
      sitzungen,
      musterkate,
      { heide: buildGremiumLookup([musterkate, talort]) },
      { mfrom: "", mto: "" },
      HEUTE,
    );
    expect(res.map((s) => [s.id, s.kommune])).toEqual([
      ["heide:s1", "Gemeinde Talort"],
      ["heide:s2", "Gemeinde Musterkate"],
    ]);
  });
});
