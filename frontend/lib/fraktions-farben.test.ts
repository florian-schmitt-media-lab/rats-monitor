import { expect, test } from "vitest";
import { fraktionsFarbe, parteienDerGruppe, sitzFarben } from "./fraktions-farben";

test("bekannte Parteien haben ihre Farbe, alles andere die neutrale", () => {
  expect(fraktionsFarbe("CDU")).toBe("var(--frak-cdu)");
  expect(fraktionsFarbe("Grüne")).toBe("var(--frak-gruene)");
  expect(fraktionsFarbe("SSW")).toBe("var(--frak-ssw)");
  expect(fraktionsFarbe("Freie Wähler")).toBe("var(--frak-fw)");
  expect(fraktionsFarbe("UWG")).toBe("var(--frak-andere)");
  expect(fraktionsFarbe(null)).toBe("var(--frak-andere)");
});

test("eine Gruppe trägt die Farbe der ersten Partei ihres Namens, die eine hat", () => {
  expect(fraktionsFarbe("Gruppe FDP/BfB", ["FDP", "BfB"])).toBe("var(--frak-fdp)");
  expect(fraktionsFarbe("UWG/DIE LINKE", ["UWG", "Linke"])).toBe("var(--frak-linke)");
  expect(fraktionsFarbe("Gruppe Gemeinsam", [])).toBe("var(--frak-andere)");
});

const gruppe = { key: "Gruppe Grüne/Volt", label: "Gruppe Grüne/Volt", sitze: 3, parteien: ["Grüne", "Volt"] };
const fdp = { key: "Gruppe FDP/BfB", label: "Gruppe FDP/BfB", sitze: 2, parteien: ["FDP", "BfB"] };
const m = (fraktion_key: string, partei?: string, partei_erschlossen?: boolean) => ({
  person_ref: null, name: "x", fraktion: fraktion_key, fraktion_key, rollen: [], amt: null,
  ...(partei ? { partei } : {}), ...(partei_erschlossen ? { partei_erschlossen } : {}),
});

test("im Halbrund trägt jeder Sitz die Partei seines Mitglieds, sonst die der Gruppe", () => {
  const mitglieder = [m("Gruppe Grüne/Volt", "Volt", true), m("Gruppe Grüne/Volt", "Grüne"), m("Gruppe FDP/BfB"),
    m("Gruppe Grüne/Volt", "Grüne"), m("Gruppe FDP/BfB")];
  expect(sitzFarben([gruppe, fdp], mitglieder)).toEqual([
    "var(--frak-gruene)", "var(--frak-gruene)", "var(--frak-volt)", "var(--frak-fdp)", "var(--frak-fdp)",
  ]);
});

test("kennt eine Gruppe die Parteien einiger Mitglieder, bleiben die übrigen neutral", () => {
  // Zwei Grüne bekannt, einer ohne Angabe: er ist nicht sicher grün, also nicht gefärbt.
  const mitglieder = [m("Gruppe Grüne/Volt", "Grüne"), m("Gruppe Grüne/Volt"), m("Gruppe Grüne/Volt", "Grüne")];
  expect(sitzFarben([gruppe], mitglieder)).toEqual(["var(--frak-gruene)", "var(--frak-gruene)", "var(--frak-andere)"]);
});

test("die Legende schlüsselt eine Gruppe nur auf, wenn ihre Mitglieder Parteien tragen", () => {
  const mitglieder = [m("Gruppe Grüne/Volt", "Grüne"), m("Gruppe Grüne/Volt", "Volt", true), m("Gruppe Grüne/Volt", "Grüne"),
    m("Gruppe FDP/BfB"), m("Gruppe FDP/BfB")];
  expect(parteienDerGruppe(gruppe, mitglieder)).toEqual([
    { partei: "Grüne", sitze: 2, erschlossen: false },
    { partei: "Volt", sitze: 1, erschlossen: true },
  ]);
  expect(parteienDerGruppe(fdp, mitglieder)).toEqual([]);
});
