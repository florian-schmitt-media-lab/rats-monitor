import { describe, expect, test } from "vitest";
import {
  KACHELN_STANDARD,
  blendeAus,
  blendeEin,
  gewaehlteKachel,
  istStandard,
  kachelStaende,
  normalisiereKacheln,
  sichtbareKacheln,
  verschiebe,
} from "./mandatstraeger-kacheln";
import type { MandatstraegerTeil, Veraenderung } from "./mandatstraeger";
import { fenster, tagKurz } from "./veraenderungen";

describe("Anordnung", () => {
  test("Standard: vier Kacheln sichtbar, Spitzenämter ausgeblendet", () => {
    expect(sichtbareKacheln(KACHELN_STANDARD)).toEqual(["veraenderungen", "ansichten", "raete", "beobachtet"]);
  });

  test("Unbekanntes fällt weg, Fehlendes kommt an seinen Standardplatz, im Standard Verstecktes bleibt versteckt", () => {
    const s = normalisiereKacheln({ reihenfolge: ["raete", "quatsch", "veraenderungen"], ausgeblendet: ["x"] });
    expect(s.reihenfolge).toEqual(["raete", "ansichten", "veraenderungen", "beobachtet", "spitzenaemter"]);
    expect(s.ausgeblendet).toEqual(["spitzenaemter"]);
    expect(normalisiereKacheln(null)).toEqual(KACHELN_STANDARD);
  });

  test("verschieben unter den sichtbaren, ein-/ausblenden, Standard erkennen", () => {
    const rechts = verschiebe(KACHELN_STANDARD, "veraenderungen", "rechts");
    expect(sichtbareKacheln(rechts)).toEqual(["ansichten", "veraenderungen", "raete", "beobachtet"]);
    expect(verschiebe(KACHELN_STANDARD, "veraenderungen", "links")).toBe(KACHELN_STANDARD);
    const mitSpitze = blendeEin(KACHELN_STANDARD, "spitzenaemter");
    expect(sichtbareKacheln(mitSpitze)).toHaveLength(5);
    expect(istStandard(mitSpitze)).toBe(false);
    expect(istStandard(blendeAus(mitSpitze, "spitzenaemter"))).toBe(true);
  });

  test("gewählte Kachel: gespeicherte, wenn sichtbar, sonst die erste", () => {
    expect(gewaehlteKachel("raete", KACHELN_STANDARD)).toBe("raete");
    expect(gewaehlteKachel("spitzenaemter", KACHELN_STANDARD)).toBe("veraenderungen");
    expect(gewaehlteKachel(null, verschiebe(KACHELN_STANDARD, "ansichten", "links"))).toBe("ansichten");
  });
});

describe("kachelStaende", () => {
  const heute = new Date();
  const vor = (tage: number) => new Date(heute.getTime() - tage * 86400000).toISOString();
  const ereignis = (id: string, tage: number, kommune = "Melle"): Veraenderung => ({
    id, erkannt: vor(tage), typ: "vorsitz", person_id: "p-1", name: "A", kommune,
    gremium: null, gremium_art: null, alt: null, neu: null, text: "x",
  });
  const teil = (extra: Partial<MandatstraegerTeil> = {}): MandatstraegerTeil => ({
    v: 1, gebiet: "osnabrueck", zeilen: [], gremien: [], raete: [], veraenderungen: [], geprueft: null, erfasstSeit: null, ...extra,
  });

  test("leere Kacheln sagen, wie man sie füllt, statt nur 0", () => {
    const s = kachelStaende({ teil: teil({ geprueft: vor(1), erfasstSeit: vor(60) }), heute, ansichten: 0, beobachtet: 0, neueMeldungen: 0 });
    expect(s.ansichten).toMatchObject({ leer: true, status: "Noch keine. Filter setzen und speichern" });
    expect(s.beobachtet).toMatchObject({ leer: true, status: "Noch niemand. Im Dossier beobachten" });
    expect(s.veraenderungen).toMatchObject({ leer: true, zahl: 0 });
    expect(s.veraenderungen.status).toMatch(/^Seit 30 Tagen keine erkannt, geprüft am /);
  });

  test("ohne Journal schweigt die Kachel statt 0 zu behaupten", () => {
    const s = kachelStaende({ teil: teil(), heute, ansichten: 0, beobachtet: 0, neueMeldungen: 0 });
    expect(s.veraenderungen).toMatchObject({ zahl: null, status: "Der erste Abgleich steht noch aus" });
  });

  test("Veränderungen zählen nur 30 Tage, Räte mit Veränderungen", () => {
    const rat = { slug: "melle", stadt: "Melle", kommune: null, gremium_id: "r", name: "Rat", sitze: 1,
      vorsitz: null, spitze: [], fraktionen: [], mitglieder: [], kuenftig: null };
    const s = kachelStaende({
      teil: teil({ geprueft: vor(1), erfasstSeit: vor(60), veraenderungen: [ereignis("a", 2), ereignis("b", 40)], raete: [
        rat,
        { ...rat, stadt: "Bramsche" },
        // Gemeindevertretung eines Amtsportals: das Journal kennt nur das
        // Portal, also keine Zahl statt einer geratenen.
        { ...rat, stadt: "Melle", kommune: "Gemeinde Buer" },
      ] }),
      heute, ansichten: 2, beobachtet: 3, neueMeldungen: 2,
    });
    expect(s.veraenderungen.zahl).toBe(1);
    expect(s.raete).toMatchObject({ zahl: 3, status: "1 mit Veränderungen in 30 Tagen" });
    expect(s.beobachtet).toMatchObject({ zahl: 3, status: "2 neue Meldungen" });
    expect(s.ansichten).toMatchObject({ zahl: 2, leer: false });
  });

  test("ein Journal jünger als das Fenster behauptet keine 30 Tage", () => {
    const seit = tagKurz(vor(5));
    const rat = { slug: "melle", stadt: "Melle", kommune: null, gremium_id: "r", name: "Rat", sitze: 1,
      vorsitz: null, spitze: [], fraktionen: [], mitglieder: [], kuenftig: null };
    const leer = kachelStaende({
      teil: teil({ geprueft: vor(1), erfasstSeit: vor(5), raete: [rat] }),
      heute, ansichten: 0, beobachtet: 0, neueMeldungen: 0,
    });
    expect(leer.veraenderungen).toMatchObject({
      zahl: 0, einheit: `seit ${seit}`, status: `Seit ${seit} keine erkannt, geprüft am ${tagKurz(vor(1))}`,
    });
    expect(leer.raete.status).toBe(`Keine Veränderung seit ${seit}`);
    const voll = kachelStaende({
      teil: teil({ geprueft: vor(1), erfasstSeit: vor(5), veraenderungen: [ereignis("a", 2)], raete: [rat] }),
      heute, ansichten: 0, beobachtet: 0, neueMeldungen: 0,
    });
    expect(voll.veraenderungen).toMatchObject({ zahl: 1, einheit: `seit ${seit}` });
    expect(voll.raete.status).toBe(`1 mit Veränderungen seit ${seit}`);
  });
});

describe("fenster", () => {
  const heute = new Date("2026-10-08T10:00:00Z");
  test("das Fenster beginnt frühestens mit dem ersten Lauf", () => {
    expect(fenster("2026-10-07T18:22:08Z", heute)).toBe("seit 07.10.");
    expect(fenster("2026-08-01T05:00:00Z", heute)).toBe("in 30 Tagen");
    // Ältere Teile ohne die Angabe: wie bisher.
    expect(fenster(null, heute)).toBe("in 30 Tagen");
    expect(fenster(undefined, heute)).toBe("in 30 Tagen");
  });
});
