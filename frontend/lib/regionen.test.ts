import { describe, it, expect } from "vitest";
import {
  GEBIET_FACETTEN,
  REGIONEN,
  REGION_WEITERE,
  SCHNELLAUSWAHL,
  SH_PLATZHALTER,
  FRIESLAND_PLATZHALTER,
  EMSLAND_PLATZHALTER,
  PINNEBERG_PLATZHALTER,
  STEINBURG_PLATZHALTER,
  STANDARD_GEBIET,
  applyRegion,
  erfassteGebiete,
  facettenImGebiet,
  gebietFuerFacette,
  gebietsReiter,
  gruppiereKommunen,
  istGebietKey,
  regionFuer,
  schnellauswahlFuer,
} from "./regionen";

// Eingefrorener Stand der Top-Facetten (stadtFacet-Werte) des Gebiets
// Landkreis Osnabrück. Die drei Samtgemeinden bündeln ihre
// Mitgliedsgemeinden, deshalb sind es 15 Kacheln.
const FACETTEN_STAND = [
  "Bad Essen",
  "Bad Laer",
  "Bad Rothenfelde",
  "Belm",
  "Bohmte",
  "Bramsche",
  "Georgsmarienhütte",
  "Glandorf",
  "Hilter a.T.W.",
  "Landkreis Osnabrück",
  "Melle",
  "Samtgemeinde Bersenbrück",
  "Samtgemeinde Fürstenau",
  "Samtgemeinde Neuenkirchen",
];

describe("REGIONEN", () => {
  it("ordnet jede erfasste Kommune genau einer Region zu", () => {
    // Der Test, der eine vergessene Kommune findet: ohne ihn stünde eine neu
    // erfasste Kommune stumm unter „Weitere", ohne dass es jemand merkt.
    for (const facet of FACETTEN_STAND) {
      expect(regionFuer(facet), facet).not.toBe(REGION_WEITERE);
    }
  });

  it("nennt keine Kommune, die es nicht gibt", () => {
    const bekannt = new Set(FACETTEN_STAND);
    for (const region of REGIONEN) {
      for (const k of region.kommunen) expect(bekannt.has(k), k).toBe(true);
    }
  });

  it("nennt keine Kommune doppelt", () => {
    const alle = REGIONEN.flatMap((r) => r.kommunen);
    expect(new Set(alle).size).toBe(alle.length);
  });

  it("deckt den Facettenstand vollständig ab", () => {
    const alle = REGIONEN.flatMap((r) => r.kommunen).sort();
    expect(alle).toEqual([...FACETTEN_STAND].sort());
  });
});

describe("SCHNELLAUSWAHL", () => {
  it("nennt nur bekannte Facetten", () => {
    const bekannt = new Set(FACETTEN_STAND);
    for (const gruppe of SCHNELLAUSWAHL) {
      if (gruppe.kommunen === "alle") continue;
      for (const k of gruppe.kommunen) expect(bekannt.has(k), k).toBe(true);
    }
  });

  it("setzt den Altkreis Bersenbrück auf die drei erfassten Samtgemeinden", () => {
    const altkreis = SCHNELLAUSWAHL.find((g) => g.titel === "Altkreis Bersenbrück");
    expect(altkreis?.kommunen).toEqual([
      "Samtgemeinde Bersenbrück",
      "Samtgemeinde Fürstenau",
      "Samtgemeinde Neuenkirchen",
    ]);
  });

  it("lässt Neuenkirchen-Talfeld aus jeder Schnellauswahl heraus", () => {
    for (const gruppe of SCHNELLAUSWAHL) {
      if (gruppe.kommunen === "alle") continue;
      expect(gruppe.kommunen).not.toContain("Neuenkirchen-Talfeld");
    }
  });

  it("hat genau eine Alles-Auswahl und stellt sie voran", () => {
    expect(SCHNELLAUSWAHL.filter((g) => g.kommunen === "alle")).toHaveLength(1);
    expect(SCHNELLAUSWAHL[0]?.titel).toBe("Alle");
  });

  it("bietet keinen Chip an, der das Gebiet leert", () => {
    // Ein Ein-Klick-„Keine" leert Einstieg, Explorer und Mandatsträgerliste;
    // der Zustand bleibt über die Kacheln erreichbar, nur nicht aus Versehen.
    expect(SCHNELLAUSWAHL.map((g) => g.titel)).not.toContain("Keine");
    for (const gruppe of SCHNELLAUSWAHL) {
      if (gruppe.kommunen === "alle") continue;
      expect(gruppe.kommunen.length).toBeGreaterThan(0);
    }
  });
});

describe("gruppiereKommunen", () => {
  it("liefert die Regionen in fester Reihenfolge", () => {
    expect(gruppiereKommunen(FACETTEN_STAND).map((g) => g.titel)).toEqual([
      "Kreis",
      "Nördlicher Landkreis",
      "Wittlager Land",
      "Südlicher Landkreis",
    ]);
  });

  it("lässt leere Gruppen weg", () => {
    expect(gruppiereKommunen(["Landkreis Osnabrück"]).map((g) => g.titel)).toEqual([
      "Kreis",
    ]);
  });

  it("zeigt eine unbekannte Kommune sichtbar unter Weitere", () => {
    // Genau der Nachrücker-Fall: neue Kommune, noch keine Region.
    const gruppen = gruppiereKommunen(["Melle", "Wietmarschen"]);
    expect(gruppen[gruppen.length - 1]).toEqual({
      titel: REGION_WEITERE,
      kommunen: ["Wietmarschen"],
    });
  });

  it("verliert keine Kommune", () => {
    const drin = gruppiereKommunen(FACETTEN_STAND).flatMap((g) => g.kommunen);
    expect(drin.sort()).toEqual([...FACETTEN_STAND].sort());
  });
});

describe("SH_PLATZHALTER — Platzhalter-Registry Kreis Nordfriesland", () => {
  it("hat zwei Gruppen mit zusammen 2 Kommunen", () => {
    expect(SH_PLATZHALTER).toHaveLength(2);
    const gesamt = SH_PLATZHALTER.reduce((n, g) => n + g.kommunen.length, 0);
    expect(gesamt).toBe(2);
  });

  it("nennt beide Gruppen beim Namen", () => {
    expect(SH_PLATZHALTER.map((g) => g.titel)).toEqual(["Ämter", "Amtsfreie Gemeinden"]);
  });

  it("hinterlegt zu jeder Kommune eine gueltige https-RIS-URL", () => {
    // `ris` ist am Typ optional (Emsland hat noch keine); fuer Nordfriesland
    // ist die Adresse recherchiert und muss dableiben.
    for (const g of SH_PLATZHALTER) {
      for (const k of g.kommunen) {
        expect(k.name.trim()).not.toBe("");
        expect(typeof k.ris, k.name).toBe("string");
        expect(() => new URL(k.ris as string)).not.toThrow();
        expect(new URL(k.ris as string).protocol).toBe("https:");
      }
    }
  });

  it("enthaelt keine doppelten Kommunennamen", () => {
    const namen = SH_PLATZHALTER.flatMap((g) => g.kommunen.map((k) => k.name));
    expect(new Set(namen).size).toBe(namen.length);
  });

  it("laesst leere Hinweise weg statt sie als Leerstring zu fuehren", () => {
    for (const g of SH_PLATZHALTER) {
      for (const k of g.kommunen) {
        if (k.hinweis !== undefined) expect(k.hinweis.trim()).not.toBe("");
      }
    }
  });
});

// Die Top-Facetten, die Friesland und Wilhelmshaven mitbringen: `stadt` aus
// `adapter_session.CITIES` (die Mandantenspalte ist dort leer, live geprüft
// 2026-09-23). Zweite Meinung zu `FRIESLAND_PLATZHALTER`.
const FRIESLAND_FACETTEN_STAND = [
  "Gemeinde Sande",
  "Gemeinde Wangerland",
  "Stadt Wilhelmshaven",
];

describe("FRIESLAND_PLATZHALTER — Registry Friesland und Wilhelmshaven", () => {
  it("führt genau die drei erfassten Kommunen, jede mit https-RIS", () => {
    const kommunen = FRIESLAND_PLATZHALTER.flatMap((g) => g.kommunen);
    expect(kommunen.map((k) => k.name).sort()).toEqual([...FRIESLAND_FACETTEN_STAND].sort());
    for (const k of kommunen) {
      expect(new URL(k.ris as string).protocol, k.name).toBe("https:");
    }
  });

  it("ordnet jede Kommune dem Gebiet Friesland zu, keine Osnabrück", () => {
    for (const facet of FRIESLAND_FACETTEN_STAND) {
      expect(gebietFuerFacette(facet), facet).toBe("friesland");
      expect(FACETTEN_STAND).not.toContain(facet);
    }
  });

  it("wird mit dem ersten Datensatz zum erfassten Gebiet", () => {
    const reiter = gebietsReiter([...FACETTEN_STAND, "Gemeinde Sande"]);
    const friesland = reiter.find((r) => r.key === "friesland");
    expect(friesland).toMatchObject({
      label: "Friesland/Wilhelmshaven",
      anzahl: 1,
      platzhalter: null,
    });
  });
});

// Die Top-Facetten von Emsland, Kreis Pinneberg und Kreis Steinburg: `stadt`
// aus den Registries von adapter_gremieninfo und adapter_session. Zweite
// Meinung zu den drei Registries unten.
const EMSLAND_FACETTEN_STAND = ["Stadt Papenburg"];
const PINNEBERG_FACETTEN_STAND = ["Stadt Uetersen"];
const STEINBURG_FACETTEN_STAND = ["Amt Itzehoe-Land"];

describe.each([
  ["emsland", "Emsland", EMSLAND_PLATZHALTER, EMSLAND_FACETTEN_STAND],
  ["pinneberg", "Kreis Pinneberg", PINNEBERG_PLATZHALTER, PINNEBERG_FACETTEN_STAND],
  ["steinburg", "Kreis Steinburg", STEINBURG_PLATZHALTER, STEINBURG_FACETTEN_STAND],
] as const)("Registry %s", (key, label, registry, stand) => {
  it("führt genau die erfassten Portale, jedes mit https-RIS", () => {
    const kommunen = registry.flatMap((g) => g.kommunen);
    expect(kommunen.map((k) => k.name).sort()).toEqual([...stand].sort());
    for (const k of kommunen) {
      expect(new URL(k.ris as string).protocol, k.name).toBe("https:");
    }
  });

  it("ordnet jedes Portal seinem Gebiet zu, keines Osnabrück", () => {
    for (const facet of stand) {
      expect(gebietFuerFacette(facet), facet).toBe(key);
      expect(FACETTEN_STAND).not.toContain(facet);
    }
  });

  it("wird mit dem ersten Datensatz zum erfassten Gebiet", () => {
    const reiter = gebietsReiter([...FACETTEN_STAND, stand[0]]);
    expect(reiter.find((r) => r.key === key)).toMatchObject({
      label,
      anzahl: 1,
      platzhalter: null,
    });
  });
});

describe("gebietsReiter", () => {
  it("fuehrt Osnabrueck voran und zaehlt die tatsaechlich erfassten Kommunen", () => {
    const reiter = gebietsReiter(FACETTEN_STAND);
    expect(reiter.map((r) => r.label)).toEqual([
      "Landkreis Osnabrück",
      "Nordfriesland",
      "Friesland/Wilhelmshaven",
      "Emsland",
      "Kreis Pinneberg",
      "Kreis Steinburg",
      "Landkreis Aurich",
    ]);
    expect(reiter[0]).toMatchObject({ key: "osnabrueck", anzahl: 14, platzhalter: null });
  });

  it("haengt an jedes geplante Gebiet seine Registry und zaehlt sie daraus", () => {
    // Die Zahl am Reiter darf nicht neben der Liste stehen, sonst driftet sie:
    // Die Zahlen sind gezaehlt, nicht eingetippt.
    const [, sh, , emsland] = gebietsReiter(FACETTEN_STAND);
    expect(sh.platzhalter).toBe(SH_PLATZHALTER);
    expect(sh.anzahl).toBe(SH_PLATZHALTER.flatMap((g) => g.kommunen).length);
    expect(emsland.platzhalter).toBe(EMSLAND_PLATZHALTER);
    expect(emsland.anzahl).toBe(EMSLAND_PLATZHALTER.flatMap((g) => g.kommunen).length);
  });

  it("laesst genau ein Gebiet als erfasst gelten", () => {
    // `platzhalter === null` ist die Marke „hier gibt es wirklich etwas zu
    // waehlen". Zwei erfasste Gebiete waeren heute eine Luege.
    const erfasst = gebietsReiter(FACETTEN_STAND).filter((r) => r.platzhalter === null);
    expect(erfasst.map((r) => r.key)).toEqual(["osnabrueck"]);
  });
});

// ---------------------------------------------------------------------------
// Gebiet einer Kommune (Osnabrück / Schleswig-Holstein / Emsland)
// ---------------------------------------------------------------------------

// Die Top-Facetten, die der Kreis Nordfriesland mitbringen wird. Sie stehen
// namentlich in `SH_PLATZHALTER` — dieser eingefrorene Stand ist die zweite
// Meinung dazu: fällt ein Name auseinander, bricht der Test und nicht die
// Trennung der Gebiete im Betrieb.
const SH_FACETTEN_STAND = ["Amt Landschaft Sylt", "Gemeinde Sylt"];

describe("gebietFuerFacette", () => {
  it("ordnet jede erfasste Osnabrücker Kommune dem Gebiet Osnabrück zu", () => {
    for (const facet of FACETTEN_STAND) {
      expect(gebietFuerFacette(facet), facet).toBe("osnabrueck");
    }
  });

  it("ordnet jede Nordfriesland-Kommune dem Gebiet Schleswig-Holstein zu", () => {
    for (const facet of SH_FACETTEN_STAND) {
      expect(gebietFuerFacette(facet), facet).toBe("sh");
    }
  });

  it("kennt die Emsland-Stadt", () => {
    for (const facet of EMSLAND_FACETTEN_STAND) {
      expect(gebietFuerFacette(facet), facet).toBe("emsland");
    }
  });

  it("schlägt eine unbekannte Kommune dem Standard-Gebiet zu", () => {
    // Eine neu erfasste Kommune darf NICHT still aus der Oberfläche fallen.
    // Sie landet deshalb im Standard-Gebiet (Osnabrück) und wird dort in der
    // Auswahl unter „Weitere" sichtbar, statt nirgends aufzutauchen.
    expect(gebietFuerFacette("Wietmarschen")).toBe(STANDARD_GEBIET);
    expect(STANDARD_GEBIET).toBe("osnabrueck");
  });

  it("führt keine Kommune in zwei Gebieten", () => {
    const alle = [
      ...GEBIET_FACETTEN.sh,
      ...GEBIET_FACETTEN.friesland,
      ...GEBIET_FACETTEN.emsland,
      ...GEBIET_FACETTEN.pinneberg,
      ...GEBIET_FACETTEN.steinburg,
      ...GEBIET_FACETTEN.aurich,
    ];
    expect(new Set(alle).size).toBe(alle.length);
    for (const k of alle) expect(FACETTEN_STAND).not.toContain(k);
  });

  it("nennt für Schleswig-Holstein genau die Namen der Platzhalter-Registry", () => {
    // Eine ZWEITE Namensliste würde beim Anschluss der Kommunen auseinander
    // laufen: die Registry zeigt die geplanten Kommunen an, die Facetten-Liste
    // trennt die Gebiete. Beide müssen dieselben Namen führen.
    const ausRegistry = SH_PLATZHALTER.flatMap((g) => g.kommunen.map((k) => k.name));
    expect([...GEBIET_FACETTEN.sh].sort()).toEqual([...ausRegistry].sort());
    expect([...GEBIET_FACETTEN.sh].sort()).toEqual([...SH_FACETTEN_STAND].sort());
  });
});

describe("istGebietKey", () => {
  it("erkennt die vier Gebiete", () => {
    expect(istGebietKey("osnabrueck")).toBe(true);
    expect(istGebietKey("sh")).toBe(true);
    expect(istGebietKey("friesland")).toBe(true);
    expect(istGebietKey("emsland")).toBe(true);
  });

  it("weist alles andere ab", () => {
    for (const wert of [null, undefined, "", "OSNABRUECK", 1, {}, ["sh"]]) {
      expect(istGebietKey(wert), String(wert)).toBe(false);
    }
  });
});

describe("facettenImGebiet", () => {
  it("lässt aus dem Osnabrücker Bestand alles stehen", () => {
    expect(facettenImGebiet(FACETTEN_STAND, "osnabrueck")).toEqual(FACETTEN_STAND);
  });

  it("trennt einen gemischten Bestand sauber", () => {
    const gemischt = ["Melle", "Gemeinde Sylt", "Bramsche", "Amt Landschaft Sylt"];
    expect(facettenImGebiet(gemischt, "osnabrueck")).toEqual(["Melle", "Bramsche"]);
    expect(facettenImGebiet(gemischt, "sh")).toEqual(["Gemeinde Sylt", "Amt Landschaft Sylt"]);
    expect(facettenImGebiet(gemischt, "emsland")).toEqual([]);
  });
});

describe("applyRegion", () => {
  const daten = [
    { facet: "Melle" },
    { facet: "Gemeinde Sylt" },
    { facet: "Bramsche" },
  ];
  const facetOf = (d: { facet: string }) => d.facet;

  it("behält nur, was zum Gebiet gehört", () => {
    expect(applyRegion(daten, "sh", facetOf)).toEqual([{ facet: "Gemeinde Sylt" }]);
  });

  it("gibt die identische Referenz zurück, wenn nichts wegfällt", () => {
    // Stabile useMemo-Abhängigkeiten — dieselbe Zusage wie `applyGebiet` bei
    // „nie gewählt". Solange nur Osnabrück erfasst ist, kostet die Trennung
    // damit keinen einzigen zusätzlichen Render.
    const nurOsna = [{ facet: "Melle" }, { facet: "Bramsche" }];
    expect(applyRegion(nurOsna, "osnabrueck", facetOf)).toBe(nurOsna);
  });

  it("lässt einen Datensatz ohne Kommune im Standard-Gebiet stehen", () => {
    // Er verschwindet heute nirgends; die Gebietstrennung schneidet die SICHT,
    // nicht den Bestand. In einem fremden Gebiet hat er trotzdem nichts zu
    // suchen.
    const ohne = [{ facet: "" }];
    expect(applyRegion(ohne, "osnabrueck", facetOf)).toBe(ohne);
    expect(applyRegion(ohne, "sh", facetOf)).toEqual([]);
  });
});

describe("erfassteGebiete", () => {
  it("nennt heute nur Osnabrück", () => {
    expect(erfassteGebiete(FACETTEN_STAND)).toEqual(["osnabrueck"]);
  });

  it("nimmt Schleswig-Holstein auf, sobald eine einzige Kommune Daten liefert", () => {
    expect(erfassteGebiete([...FACETTEN_STAND, "Gemeinde Sylt"])).toEqual([
      "osnabrueck",
      "sh",
    ]);
  });

  it("meldet ohne jede Kommune gar kein Gebiet", () => {
    expect(erfassteGebiete([])).toEqual([]);
  });
});

describe("gebietsReiter — datengetriebene Marke „geplant“", () => {
  it("macht aus Schleswig-Holstein ein erfasstes Gebiet, sobald Daten da sind", () => {
    const reiter = gebietsReiter([...FACETTEN_STAND, ...SH_FACETTEN_STAND]);
    const sh = reiter.find((r) => r.key === "sh");
    expect(sh?.platzhalter).toBeNull();
    expect(sh?.anzahl).toBe(SH_FACETTEN_STAND.length);
    // Ein Gebiet ohne Datensatz im Facettenstand (hier Emsland) bleibt geplant:
    // die Platzhalter-Liste ist NUR für Gebiete ohne Daten da.
    expect(reiter.find((r) => r.key === "emsland")?.platzhalter).toBe(
      EMSLAND_PLATZHALTER
    );
  });

  it("zählt am Osnabrück-Reiter nur die Osnabrücker Kommunen", () => {
    const reiter = gebietsReiter([...FACETTEN_STAND, ...SH_FACETTEN_STAND]);
    expect(reiter[0].anzahl).toBe(FACETTEN_STAND.length);
  });
});

describe("gruppiereKommunen je Gebiet", () => {
  it("gruppiert Nordfriesland nach Ämtern und amtsfreien Kommunen", () => {
    const gruppen = gruppiereKommunen(SH_FACETTEN_STAND, "sh");
    expect(gruppen.map((g) => g.titel)).toEqual(["Ämter", "Amtsfreie Gemeinden"]);
    expect(gruppen.flatMap((g) => g.kommunen).sort()).toEqual(
      [...SH_FACETTEN_STAND].sort()
    );
  });

  it("lässt eine fremde Kommune aus dem Gebiet heraus", () => {
    // Ohne diese Regel stünde Melle im Panel von Schleswig-Holstein unter
    // „Weitere" — die Trennung wäre schon in der Auswahl gebrochen.
    expect(gruppiereKommunen(["Melle", "Gemeinde Sylt"], "sh")).toEqual([
      { titel: "Amtsfreie Gemeinden", kommunen: ["Gemeinde Sylt"] },
    ]);
  });

  it("bleibt ohne Gebietsangabe bei Osnabrück", () => {
    expect(gruppiereKommunen(FACETTEN_STAND)).toEqual(
      gruppiereKommunen(FACETTEN_STAND, "osnabrueck")
    );
  });
});

describe("schnellauswahlFuer", () => {
  it("gibt für Osnabrück die gewachsene Landkarte zurück", () => {
    expect(schnellauswahlFuer("osnabrueck")).toBe(SCHNELLAUSWAHL);
  });

  it("bietet in einem Gebiet ohne redaktionelle Landkarte nur „Alle“ an", () => {
    // Welche Nordfriesland-Kommunen redaktionell zusammengehören, weiß hier
    // niemand. Geratene Chips wären schlimmer als keine; die Gruppen tragen
    // ohnehin je ein „alle auswählen".
    expect(schnellauswahlFuer("sh")).toEqual([{ titel: "Alle", kommunen: "alle" }]);
  });
});
