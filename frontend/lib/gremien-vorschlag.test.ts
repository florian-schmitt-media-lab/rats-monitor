import { describe, it, expect } from "vitest";
import { gremienVorschlaege, naechsteSitzung, type GremiumKandidat } from "./gremien-vorschlag";

// Echte Gremiennamen aus gremien.json (Stand 2026-09-29).
let n = 0;
function k(name: string, slug: string, kommune: string, vorlagen = 1, extra: object = {}): GremiumKandidat {
  n += 1;
  return { gremium: { id: `${slug}:${n}`, name, ...extra }, slug, kommune, vorlagen };
}

const MELLE = [
  k("Ausschuss für Soziales, Sport und ehrenamtliches Engagement", "melle", "Melle", 12),
  k("Ausschuss für Planen und Stadtentwicklung", "melle", "Melle", 30),
  k("Ortsrat Buer", "melle", "Melle", 4),
  k("Ortsrat Gesmold", "melle", "Melle", 3),
  k("Rat der Stadt Melle", "melle", "Melle", 80),
  k("Verwaltungsausschuss", "melle", "Melle", 60),
  k("Seniorenbeirat", "melle", "Melle", 1),
];
const ANDERE = [
  k("Sozial- und Gesundheitsausschuss", "georgsmarienhuette", "Georgsmarienhütte", 9),
  k("Bau- und Planungsausschuss", "georgsmarienhuette", "Georgsmarienhütte", 25),
  k("Schul-, Jugend- und Sozialausschuss", "beispielfelde", "Beispielfelde", 7),
  k("Ausschuss für Stadtentwicklung und Umwelt", "musterstadt", "Stadt Musterstadt", 40),
  k("Sozialdemokratische Partei Deutschlands", "lindenstadt", "Lindenstadt", 2),
  k("Fachbereich Soziales", "musterstadt", "Stadt Musterstadt", 5),
];

const namen = (eingabe: string, liste = [...MELLE, ...ANDERE]) =>
  gremienVorschlaege(eingabe, liste).vorschlaege.map((v) => v.gremium.name);

describe("gremienVorschlaege", () => {
  it("findet den Sozialausschuss auch unter anderem Namen", () => {
    expect(namen("Sozialausschuss")).toEqual([
      "Ausschuss für Soziales, Sport und ehrenamtliches Engagement",
      "Sozial- und Gesundheitsausschuss",
      "Schul-, Jugend- und Sozialausschuss",
    ]);
  });

  it("ignoriert Beiwerk wie „Tagesordnung“ im Suchbegriff", () => {
    expect(namen("Sozialausschuss Tagesordnung")).toContain("Sozial- und Gesundheitsausschuss");
  });

  it("schlägt für ein Wortbruchstück nichts vor", () => {
    expect(namen("Bau")).toEqual([]);
    expect(namen("Sozial")).toEqual([]);
    expect(namen("Soziales")).toEqual([]);
    expect(namen("Ausschuss")).toEqual([]);
    expect(namen("Rat")).toEqual([]);
  });

  it("verwechselt ähnliche Wörter nicht (Sozialdemokratie, Fachbereich)", () => {
    expect(namen("Sozialausschuss")).not.toContain("Sozialdemokratische Partei Deutschlands");
    expect(namen("Sozialausschuss")).not.toContain("Fachbereich Soziales");
  });

  it("löst zusammengezogene Namen auf („Bau- und Planungsausschuss“)", () => {
    expect(namen("Bauausschuss")).toEqual(["Bau- und Planungsausschuss"]);
    expect(namen("Planungsausschuss")).toEqual(["Bau- und Planungsausschuss"]);
  });

  it("versteht „Ausschuss für …“ als Suchform", () => {
    expect(namen("Ausschuss für Stadtentwicklung")).toEqual([
      "Ausschuss für Stadtentwicklung und Umwelt",
    ]);
  });

  it("zieht den vollen Namen jeder bloßen Wortverwandtschaft vor", () => {
    expect(namen("Ortsrat Buer")).toEqual(["Ortsrat Buer"]);
  });

  it("zieht Gremien der im Suchbegriff genannten Kommune vor", () => {
    expect(namen("Sozialausschuss Beispielfelde")).toEqual(["Schul-, Jugend- und Sozialausschuss"]);
  });

  it("weicht nicht auf fremde Kommunen aus, wenn die genannte kein passendes Gremium hat", () => {
    expect(namen("Bauausschuss Melle")).toEqual([]);
  });

  it("lässt einen vollen Namen gelten, auch wenn er zugleich eine Kommune nennt", () => {
    const liste = [
      k("Ortsrat Neuenkirchen", "melle", "Melle", 2),
      k("Bauausschuss", "neuenkirchen", "Samtgemeinde Neuenkirchen", 5),
    ];
    expect(namen("Ortsrat Neuenkirchen", liste)).toEqual(["Ortsrat Neuenkirchen"]);
  });

  it("zeigt beim vollen Namen nur dieses Gremium, nicht alle mit gleichem Anfang", () => {
    const raete = [
      k("Rat der Stadt Melle", "melle", "Melle", 80),
      k("Rat der Stadt Musterstadt", "musterstadt", "Stadt Musterstadt", 90),
      k("Rat der Stadt Probeheim", "probeheim", "Probeheim", 20),
    ];
    expect(namen("Rat der Stadt Musterstadt", raete)).toEqual(["Rat der Stadt Musterstadt"]);
    // Nur der Anfang, aber mit Kommune: auch dann nur deren Rat.
    expect(namen("Rat der Stadt Tagesordnung Probeheim", raete)).toEqual(["Rat der Stadt Probeheim"]);
  });

  it("zeigt höchstens drei und sagt, wie viele weitere passen", () => {
    const viele = ["Melle", "Bramsche", "Belm", "Hilter", "Probetal"].map((ort, i) =>
      k("Sozialausschuss", `s${i}`, ort, 10 - i),
    );
    const r = gremienVorschlaege("Sozialausschuss", viele);
    expect(r.vorschlaege.map((v) => v.kommune)).toEqual(["Melle", "Bramsche", "Belm"]);
    expect(r.weitere).toBe(2);
  });

  it("schweigt bei gleichnamigen Gremien einer Kommune (Amtsportal) und bei aufgelösten", () => {
    const amt = [
      k("Finanzausschuss", "beispielheide", "Amt Beispielheide", 3),
      k("Finanzausschuss", "beispielheide", "Amt Beispielheide", 2),
      k("Sozialausschuss", "melle", "Melle", 0, { aufgeloest: true }),
    ];
    expect(namen("Finanzausschuss", amt)).toEqual([]);
    expect(namen("Sozialausschuss", amt)).toEqual([]);
  });

  it("unterscheidet gleichnamige Gremien eines Amtsportals über ihre Gemeinde", () => {
    const amt = [
      k("Finanzausschuss", "beispielheide", "Gemeinde Heidekamp", 3),
      k("Finanzausschuss", "beispielheide", "Gemeinde Musterkate", 2),
    ];
    expect(gremienVorschlaege("Finanzausschuss", amt).vorschlaege.map((v) => v.kommune)).toEqual([
      "Gemeinde Heidekamp",
      "Gemeinde Musterkate",
    ]);
  });

  it("schweigt bei leerer Eingabe", () => {
    expect(gremienVorschlaege("  ", MELLE)).toEqual({ vorschlaege: [], weitere: 0 });
  });
});

describe("naechsteSitzung", () => {
  // Datumswerte relativ zu „heute", damit der Test nicht altert.
  const tag = (versatz: number) => {
    const d = new Date(Date.UTC(2030, 0, 15 + versatz));
    return d.toISOString().slice(0, 10);
  };
  const heute = tag(0);
  const s = (datum: string) => ({ id: datum, pfad: `/sitzung/x/${datum}`, datum, uhrzeit: null, kommune: null, anstehend: datum > heute });

  it("nimmt die früheste Sitzung ab heute, eine heutige eingeschlossen", () => {
    const liste = [s(tag(20)), s(tag(3)), s(tag(0)), s(tag(-5))];
    expect(naechsteSitzung(liste, heute)?.datum).toBe(tag(0));
    expect(naechsteSitzung([s(tag(20)), s(tag(3)), s(tag(-5))], heute)?.datum).toBe(tag(3));
  });

  it("schweigt, wenn keine Sitzung ansteht", () => {
    expect(naechsteSitzung([s(tag(-1))], heute)).toBeNull();
    expect(naechsteSitzung([], heute)).toBeNull();
  });
});
