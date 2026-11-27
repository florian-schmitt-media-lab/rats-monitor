import { describe, it, expect } from "vitest";
import {
  gremiumPfad,
  gremiumAusPfad,
  standAusQuery,
  explorerHrefFuerGremium,
  vorlagenDesGremiums,
} from "./gremium-detail";
import { buildGremiumLookup, type Gremium } from "./gremien";

describe("gremiumPfad", () => {
  it("macht aus der Gremien-Id zwei Pfadsegmente", () => {
    expect(gremiumPfad("musterstadt:gr_9100037")).toBe("/gremium/musterstadt/gr_9100037");
  });

  it("haengt einen Stichtag als ?stand an", () => {
    expect(gremiumPfad("musterstadt:gr_9100037", "2021-06-15")).toBe(
      "/gremium/musterstadt/gr_9100037?stand=2021-06-15",
    );
  });

  it("teilt am ERSTEN Doppelpunkt — die Quell-Kennung darf selbst einen tragen", () => {
    // Manches RIS fuehrt Kennungen wie "VO/2026:12"; der Slug nie.
    expect(gremiumPfad("lindental:12:34")).toBe("/gremium/lindental/12%3A34");
    expect(gremiumAusPfad("lindental", "12:34")).toBe("lindental:12:34");
  });

  it("liefert null statt eines toten Links, wenn die Id kaputt ist", () => {
    expect(gremiumPfad("")).toBeNull();
    expect(gremiumPfad("musterstadt")).toBeNull();
    expect(gremiumPfad("musterstadt:")).toBeNull();
  });

  it("uebernimmt nur einen vollen ISO-Tag als Stichtag, sonst schweigt der Link", () => {
    // Ein halbes Datum wuerde die Seite auf einen Stand schicken, den niemand
    // gemeint hat — dann lieber ohne Stand (= heutiger Stand).
    expect(gremiumPfad("musterstadt:gr_1", "2021-06")).toBe("/gremium/musterstadt/gr_1");
    expect(gremiumPfad("musterstadt:gr_1", null)).toBe("/gremium/musterstadt/gr_1");
    expect(gremiumPfad("musterstadt:gr_1", "2021-13-01")).toBe("/gremium/musterstadt/gr_1");
  });
});

describe("standAusQuery", () => {
  it("nimmt einen vollen ISO-Tag", () => {
    expect(standAusQuery("2021-06-15")).toBe("2021-06-15");
  });

  it("macht aus allem anderen still den heutigen Stand", () => {
    // Kein 400, keine Fehlermeldung: ein kaputter Parameter ist der Seite egal,
    // sie zeigt dann den Stand, den sie ohne Parameter zeigte.
    for (const müll of [undefined, "", "heute", "2021-06", "2021-02-31", "../etc"]) {
      expect(standAusQuery(müll)).toBeNull();
    }
  });

  it("nimmt bei mehrfachem ?stand= den ersten brauchbaren Wert", () => {
    expect(standAusQuery(["2021-06-15", "2024-01-01"])).toBe("2021-06-15");
    expect(standAusQuery(["quatsch", "2024-01-01"])).toBe("2024-01-01");
  });
});

describe("explorerHrefFuerGremium", () => {
  it("fuehrt auf die Vorlagen dieses Gremiums im Explorer", () => {
    expect(explorerHrefFuerGremium("musterstadt:gr_1")).toBe(
      "/explorer?gremium=musterstadt%3Agr_1",
    );
  });
});

const gremium = (id: string, name: string, kommune?: string): Gremium => ({
  id, name, art: null, detail_url: null, vorsitz: null,
  mitglieder: [], fraktionen: [] as unknown as Record<string, number>,
  ...(kommune ? { kommune } : {}),
});

const vorlage = (
  id: string,
  gremiumName: string,
  sitzungsdatum: string | null,
  kommune?: string,
  slug = "amwi",
) => ({
  id, slug, stadt: "Amt", kommune, betreff: `Betreff ${id}`,
  vorlagennummer: id, freigabedatum: "2026-01-01",
  beratungen: [{ gremium: gremiumName, sitzungsdatum, status: null, beschluss: null, oeffentlich: null }],
});

describe("vorlagenDesGremiums", () => {
  it("nimmt nur die Vorlagen, die wirklich durch DIESES Gremium laufen", () => {
    // Der Amtsportal-Fall: Amt Beispielheide fuehrt 13 Gremien namens
    // „Gemeindevertretung". Verglichen wird deshalb die aufgeloeste Id, nicht
    // der Name — sonst zeigte die Seite die Vorlagen einer FREMDEN Gemeinde.
    const beispielsand = gremium("amwi:1", "Gemeindevertretung", "Gemeinde Beispielsand");
    const musterkate = gremium("amwi:2", "Gemeindevertretung", "Gemeinde Musterkate");
    const lookup = buildGremiumLookup([beispielsand, musterkate]);
    const treffer = vorlagenDesGremiums(
      [
        vorlage("V1", "Gemeindevertretung", "2026-03-01", "Gemeinde Beispielsand"),
        vorlage("V2", "Gemeindevertretung", "2026-03-02", "Gemeinde Musterkate"),
      ],
      beispielsand,
      lookup,
    );
    expect(treffer.vorlagen.map((v) => v.id)).toEqual(["V1"]);
  });

  it("nimmt keine Vorlage einer anderen Kommune, auch wenn das Gremium dort gleich heisst", () => {
    // Probeheim und Musterstadt führen beide einen „Verwaltungsausschuss", das
    // Probeheimer Gremium nennt keine Kommune. matchGremium allein liess die
    // 2.100 Musterstädter Vorlagen deshalb auf die Probeheimer Seite durch.
    const probeheim = gremium("probeheim:7", "Verwaltungsausschuss");
    const treffer = vorlagenDesGremiums(
      [
        vorlage("OS1", "Verwaltungsausschuss", "2026-03-01", "Musterstadt", "musterstadt"),
        vorlage("J1", "Verwaltungsausschuss", "2026-02-01", undefined, "probeheim"),
      ],
      probeheim,
      buildGremiumLookup([probeheim]),
    );
    expect(treffer.vorlagen.map((v) => v.id)).toEqual(["J1"]);
    expect(treffer.gesamt).toBe(1);
  });

  it("stellt die juengste Beratung nach oben", () => {
    const rat = gremium("amwi:1", "Rat");
    const lookup = buildGremiumLookup([rat]);
    const treffer = vorlagenDesGremiums(
      [
        vorlage("Alt", "Rat", "2024-05-01"),
        vorlage("Neu", "Rat", "2026-05-01"),
      ],
      rat,
      lookup,
    );
    expect(treffer.vorlagen.map((v) => v.id)).toEqual(["Neu", "Alt"]);
  });

  it("sagt, wie viele es insgesamt sind, wenn die Liste gekappt wird", () => {
    // Nichts still abschneiden: die Zahl gehoert zur gekappten Liste dazu.
    const rat = gremium("amwi:1", "Rat");
    const lookup = buildGremiumLookup([rat]);
    const viele = Array.from({ length: 25 }, (_, i) =>
      vorlage(`V${i}`, "Rat", `2026-01-${String(i + 1).padStart(2, "0")}`));
    const treffer = vorlagenDesGremiums(viele, rat, lookup, 10);
    expect(treffer.vorlagen).toHaveLength(10);
    expect(treffer.gesamt).toBe(25);
  });

  it("gibt nur die Felder mit, die die Kachel zeigt", () => {
    const rat = gremium("amwi:1", "Rat");
    const treffer = vorlagenDesGremiums(
      [vorlage("V1", "Rat", "2026-03-01")], rat, buildGremiumLookup([rat]));
    expect(Object.keys(treffer.vorlagen[0]).sort()).toEqual(
      ["betreff", "id", "sitzungsdatum", "vorlagennummer"],
    );
  });
});
