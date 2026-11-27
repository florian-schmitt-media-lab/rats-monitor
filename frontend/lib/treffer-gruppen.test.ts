import { describe, it, expect } from "vitest";
import {
  dokumentLabel,
  gruppeFuer,
  gruppenLabel,
  startetOffen,
  type ArtAngabe,
} from "./treffer-gruppen";

const vorlage = (
  vorlagenart: string | null | undefined,
  rolle?: string | null,
  slug?: string | null
): ArtAngabe => ({ familie: "vorlage", vorlagenart, rolle, slug });
const sitzung = (doktyp: string | null, label: string | null = null): ArtAngabe =>
  ({ familie: "sitzung", doktyp, label });

describe("gruppeFuer", () => {
  it("gibt jeder Anzeige-Art eine eigene Gruppe", () => {
    // Ohne Kommune greift keine Zuordnung je Kommune: der RIS-Name bleibt
    // stehen — die Sidebar-Pille schneidet genauso.
    for (const art of [
      "Beschlussvorlage", "Antrag", "Anfrage", "Änderungsantrag", "Vorlage",
      "Orientierungsvorlage", "Sitzungsvorlage", "Tischvorlage",
    ]) {
      expect(gruppeFuer(vorlage(art))).toBe(`vorlage:${art}`);
    }
  });

  it("gruppiert nach der Anzeige-Art der Kommune, nicht nach dem RIS-Namen", () => {
    // Fürstenaus Tischvorlage IST eine Beschlussvorlage, Wangerlands
    // Sitzungsvorlage ist ungetrennt; Sandes Berichtsvorlage ist ein Bericht.
    const beschluss = gruppeFuer(vorlage("Beschlussvorlage"));
    expect(gruppeFuer(vorlage("Sitzungsvorlage", null, "wangerland")))
      .toBe(gruppeFuer(vorlage("Vorlage (allgemein)")));
    expect(gruppeFuer(vorlage("Tischvorlage Fürstenau", null, "fuerstenau"))).toBe(beschluss);
    expect(gruppeFuer(vorlage("Berichtsvorlage", null, "sande")))
      .toBe(gruppeFuer(vorlage("Mitteilungsvorlage")));
    expect(gruppenLabel(gruppeFuer(vorlage("Mitteilungsvorlage")))).toBe("Mitteilung / Bericht");
  });

  it("trimmt die Art", () => {
    expect(gruppeFuer(vorlage("  Antrag "))).toBe("vorlage:Antrag");
  });

  it("unterscheidet „der Index sagt: keine Art\" von „nicht nachgesehen\"", () => {
    // Zwei verschiedene Wahrheiten, deshalb zwei Gruppen: null/"" heißt, der
    // Index führt keine Art; undefined heißt, der Join ist nicht gelaufen oder
    // gescheitert. Sie zusammenzuwerfen wäre eine Tatsachenbehauptung.
    const ohne = gruppeFuer(vorlage(null));
    const unbekannt = gruppeFuer(vorlage(undefined));
    expect(ohne).not.toBe(unbekannt);
    expect(gruppeFuer(vorlage(""))).toBe(ohne);
    expect(gruppeFuer(vorlage("   "))).toBe(ohne);
  });

  it("kann nie mit einer echten Vorlagenart kollidieren", () => {
    // Die Sentinel-Keys tragen ein Zeichen, das in keinem RIS-Wert steht.
    expect(gruppeFuer(vorlage(null))).toContain("\u0000");
    expect(gruppeFuer(vorlage(undefined))).toContain("\u0000");
    expect(gruppeFuer(vorlage("ohne"))).not.toContain("\u0000");
  });

  it("gruppiert Sitzungsunterlagen über den bestehenden Doktyp-Bucket", () => {
    expect(gruppeFuer(sitzung("protokoll"))).toBe("sitzung:protokoll");
    expect(gruppeFuer(sitzung("beschlussuebersicht"))).toBe("sitzung:beschlussuebersicht");
    expect(gruppeFuer(sitzung("anlage"))).toBe("sitzung:sonstige");
    expect(gruppeFuer(sitzung(null))).toBe("sitzung:sonstige");
  });

  it("hält Vorlagenart und Doktyp getrennt, auch bei gleichem Namen", () => {
    // Eine Kommune könnte eine Vorlagenart „Protokoll" einführen.
    expect(gruppeFuer(vorlage("Protokoll"))).not.toBe(gruppeFuer(sitzung("protokoll")));
  });
});

describe("gruppenLabel", () => {
  it("nennt die Vorlagenart wörtlich", () => {
    expect(gruppenLabel(gruppeFuer(vorlage("Beschlussvorlage")))).toBe("Beschlussvorlage");
    expect(gruppenLabel(gruppeFuer(vorlage("Bericht des Bürgermeisters"))))
      .toBe("Bericht des Bürgermeisters");
  });

  it("benennt die beiden Sonderfälle unterscheidbar", () => {
    expect(gruppenLabel(gruppeFuer(vorlage(null)))).toBe("Vorlagen ohne Angabe der Art");
    expect(gruppenLabel(gruppeFuer(vorlage(undefined)))).toBe("Vorlagen, Art nicht ermittelt");
  });

  it("nutzt die kanonischen Doktyp-Labels", () => {
    expect(gruppenLabel("sitzung:protokoll")).toBe("Protokoll");
    expect(gruppenLabel("sitzung:beschlussuebersicht")).toBe("Beschlussübersicht");
  });

  it("macht aus dem nackten „Sonstige\" eine zuordenbare Überschrift", () => {
    // In einer gemischten Liste sagt „Sonstige" allein nicht, wovon.
    expect(gruppenLabel("sitzung:sonstige")).toBe("Sonstige Sitzungsunterlagen");
  });
});

describe("dokumentLabel", () => {
  it("löst die drei bisherigen Fassungen ab und stimmt mit den Karten überein", () => {
    // Bisher: PersonFundstellen.doktypLabel, der Badge-Block in SitzungCard und
    // eine abweichende dritte Fassung in heute.ts (die bei „sonstige" das
    // generische „Sonstige" zeigte statt des RIS-Labels).
    expect(dokumentLabel(sitzung("protokoll"))).toBe("Protokoll");
    expect(dokumentLabel(sitzung("einladung"))).toBe("Einladung");
    expect(dokumentLabel(sitzung("anlage", "Anlage 3 Lageplan"))).toBe("Anlage 3 Lageplan");
    expect(dokumentLabel(sitzung(null, null))).toBe("Sitzungsdokument");
  });

  it("zeigt am Vorlagen-Treffer die Art statt des generischen „Vorlage\"", () => {
    expect(dokumentLabel(vorlage("Beschlussvorlage"))).toBe("Beschlussvorlage");
    expect(dokumentLabel(vorlage(null))).toBe("Vorlage");
    expect(dokumentLabel(vorlage(undefined))).toBe("Vorlage");
  });

  it("hält den Anlagen-Treffer als solchen erkennbar", () => {
    // Der Fund steckt in einer Anlage, nicht in der Vorlage selbst — das ist
    // für die Einordnung der Fundstelle wichtiger als die Art, die ohnehin
    // schon in der Gruppenüberschrift steht.
    expect(dokumentLabel(vorlage("Beschlussvorlage", "anlage"))).toBe("Anlage");
  });
});

// ---------------------------------------------------------------------------
import {
  ausHit,
  ausSitzungsDok,
  ausVorlage,
  gruppiere,
  zaehleFamilien,
  type TrefferEintrag,
} from "./treffer-gruppen";
import type { Hit } from "./fulltext-search";
import type { SitzungsDokFlat } from "./sitzungen";

function eintrag(
  id: string,
  art: ArtAngabe,
  teil: Partial<Omit<TrefferEintrag<string>, "id" | "art" | "nutzlast">> = {}
): TrefferEintrag<string> {
  return {
    id,
    art,
    nutzlast: id,
    datum: null,
    vorlagennummer: null,
    dienststelle: null,
    rang: null,
    vorrang: 0,
    ...teil,
  };
}

describe("gruppiere", () => {
  it("stellt Vorlagen-Gruppen vor Sitzungs-Gruppen", () => {
    const g = gruppiere(
      [
        eintrag("p", sitzung("protokoll")),
        eintrag("b", vorlage("Beschlussvorlage")),
      ],
      "date_desc"
    );
    expect(g.map((x) => x.familie)).toEqual(["vorlage", "sitzung"]);
  });

  it("ordnet die Vorlagen-Gruppen: fünf feste, dann alphabetisch, dann die Sonderfälle", () => {
    const g = gruppiere(
      [
        eintrag("1", vorlage(undefined)),
        eintrag("2", vorlage("Tischvorlage")),
        eintrag("3", vorlage("Antrag")),
        eintrag("4", vorlage(null)),
        eintrag("5", vorlage("Allgemeine Vorlage")),
        eintrag("6", vorlage("Beschlussvorlage")),
        eintrag("7", vorlage("Änderungsantrag")),
        eintrag("8", vorlage("Berichtsvorlage", null, "sande")),
      ],
      "date_desc"
    );
    expect(g.map((x) => x.label)).toEqual([
      "Beschlussvorlage",
      "Mitteilung / Bericht",
      "Antrag",
      "Änderungsantrag",
      "Allgemeine Vorlage",
      "Tischvorlage",
      "Vorlagen ohne Angabe der Art",
      "Vorlagen, Art nicht ermittelt",
    ]);
  });

  it("ordnet die Sitzungs-Gruppen nach der bestehenden Doktyp-Reihenfolge", () => {
    const g = gruppiere(
      [
        eintrag("e", sitzung("einladung")),
        eintrag("s", sitzung("anlage")),
        eintrag("p", sitzung("protokoll")),
        eintrag("t", sitzung("tagesordnung")),
      ],
      "date_desc"
    );
    expect(g.map((x) => x.label)).toEqual([
      "Protokoll",
      "Tagesordnung",
      "Einladung",
      "Sonstige Sitzungsunterlagen",
    ]);
  });

  it("gibt keine leeren Gruppen aus", () => {
    const g = gruppiere([eintrag("a", vorlage("Antrag"))], "date_desc");
    expect(g).toHaveLength(1);
  });

  it("sortiert innerhalb der Gruppe mit der gewählten Sortierung", () => {
    const g = gruppiere(
      [
        eintrag("alt", vorlage("Antrag"), { datum: "2025-01-01" }),
        eintrag("neu", vorlage("Antrag"), { datum: "2026-06-06" }),
      ],
      "date_desc"
    );
    expect(g[0].eintraege.map((e) => e.id)).toEqual(["neu", "alt"]);
    expect(gruppiere(g[0].eintraege, "date_asc")[0].eintraege.map((e) => e.id))
      .toEqual(["alt", "neu"]);
  });

  it("weist aus, wenn die gewählte Sortierung in dieser Gruppe gar nicht greift", () => {
    // „Vorlagennummer" hat an einem Protokoll keine Entsprechung. Die Gruppe
    // steht dann nach Datum — und sagt das, statt scheinbar sortiert dazustehen.
    const g = gruppiere(
      [
        eintrag("p1", sitzung("protokoll"), { datum: "2026-01-01" }),
        eintrag("p2", sitzung("protokoll"), { datum: "2026-05-05" }),
      ],
      "vnr"
    );
    expect(g[0].sortiertNach).toBe("date_desc");
    expect(g[0].eintraege.map((e) => e.id)).toEqual(["p2", "p1"]);
  });

  it("behält die gewählte Sortierung, sobald wenigstens ein Eintrag sie trägt", () => {
    const g = gruppiere(
      [
        eintrag("mit", vorlage("Antrag"), { vorlagennummer: "A-1" }),
        eintrag("ohne", vorlage("Antrag"), { datum: "2026-09-09" }),
      ],
      "vnr"
    );
    expect(g[0].sortiertNach).toBe("vnr");
    expect(g[0].eintraege.map((e) => e.id)).toEqual(["mit", "ohne"]);
    expect(g[0].ohneSchluessel).toBe(1);
  });

  it("zählt die Einträge ohne Datum", () => {
    const g = gruppiere(
      [
        eintrag("a", vorlage("Antrag"), { datum: "2026-01-01" }),
        eintrag("b", vorlage("Antrag")),
        eintrag("c", vorlage("Antrag")),
      ],
      "date_desc"
    );
    expect(g[0].ohneDatum).toBe(2);
  });
});

describe("zaehleFamilien", () => {
  it("zählt Vorlagen und Sitzungsunterlagen getrennt", () => {
    expect(
      zaehleFamilien([
        eintrag("a", vorlage("Antrag")),
        eintrag("b", vorlage(null)),
        eintrag("c", sitzung("protokoll")),
      ])
    ).toEqual({ vorlagen: 2, sitzungen: 1 });
  });
});

describe("Adapter", () => {
  it("ausVorlage nimmt das Freigabedatum als Sortierdatum", () => {
    const e = ausVorlage(
      {
        id: "v1", vorlagenart: "Antrag", freigabedatum: "2026-02-02",
        vorlagennummer: "A-7", dienststelle: "Bauamt",
      },
      "karte",
      { vorrang: 1, rang: -3.2 }
    );
    expect(e).toMatchObject({
      id: "v1", datum: "2026-02-02", vorlagennummer: "A-7",
      dienststelle: "Bauamt", rang: -3.2, vorrang: 1, nutzlast: "karte",
    });
    expect(gruppeFuer(e.art)).toBe("vorlage:Antrag");
  });

  it("ausVorlage und ausHit geben die Kommune an die Gruppe weiter", () => {
    const v = ausVorlage(
      {
        id: "sande:1", slug: "sande", vorlagenart: "Berichtsvorlage",
        freigabedatum: null, vorlagennummer: null, dienststelle: null,
      },
      "karte"
    );
    const bericht = gruppeFuer(vorlage("Mitteilungsvorlage"));
    expect(gruppeFuer(v.art)).toBe(bericht);
    // Das Etikett auf der Karte bleibt der RIS-Name.
    expect(dokumentLabel(v.art)).toBe("Berichtsvorlage");

    const h = hit({ id: 3, slug: "sande", rolle: "vorlage" });
    const e = ausHit(h, h, { vorlagenart: "Berichtsvorlage", freigabedatum: null });
    expect(gruppeFuer(e.art)).toBe(bericht);
  });

  it("ausSitzungsDok nimmt das Freigabedatum, sonst das Sitzungsdatum", () => {
    // Wann das Dokument ERSCHIENEN ist, nicht wann die Sitzung war:
    // Niederschriften kommen regelmäßig Wochen später. Dieselbe Regel wie im
    // Heute-Feed, die bisher nur dort stand — sitzungsDokToHit verliert das
    // Freigabedatum auf dem Weg in den Hit.
    const basis: SitzungsDokFlat = {
      key: "k1", sitzungId: "s1", slug: "melle", stadt: "Melle", kommune: "Melle",
      gremium: "Rat", sitzungsdatum: "2026-01-10", freigabedatum: "2026-03-04",
      detailUrl: null, doktyp: "protokoll", bucket: "protokoll", label: null,
      url: "https://example.test/p.pdf",
    };
    expect(ausSitzungsDok(basis, "karte").datum).toBe("2026-03-04");
    expect(ausSitzungsDok({ ...basis, freigabedatum: null }, "karte").datum)
      .toBe("2026-01-10");
  });

  it("ausHit erkennt den Sitzungs-Treffer am sitzung_id", () => {
    const h = hit({ id: 7, sitzung_id: "s9", rolle: "protokoll", sitzungsdatum: "2026-04-04", rank: -5 });
    const e = ausHit(h, h);
    expect(gruppeFuer(e.art)).toBe("sitzung:protokoll");
    expect(e).toMatchObject({ datum: "2026-04-04", rang: -5 });
  });

  it("ausHit lässt die Vorlagenart ohne Zusatz auf „nicht ermittelt\" stehen", () => {
    // Der Hit selbst trägt für Vorlagen keine Art — die kommt per Route dazu.
    const h = hit({ id: 3, rolle: "vorlage", rank: -1 });
    expect(gruppeFuer(ausHit(h, h).art)).toBe(gruppeFuer(vorlage(undefined)));
  });

  it("ausHit übernimmt Art und Datum aus dem Zusatz", () => {
    const h = hit({ id: 3, rolle: "vorlage", vorlagennummer: "B-2", rank: -1 });
    const e = ausHit(h, h, { vorlagenart: "Beschlussvorlage", freigabedatum: "2026-07-07" });
    expect(gruppeFuer(e.art)).toBe("vorlage:Beschlussvorlage");
    expect(e).toMatchObject({ datum: "2026-07-07", vorlagennummer: "B-2" });
  });

  it("ausHit unterscheidet „Zusatz sagt: keine Art\" von „kein Zusatz\"", () => {
    const h = hit({ id: 3, rolle: "vorlage" });
    const ohneArt = ausHit(h, h, { vorlagenart: null, freigabedatum: null });
    expect(gruppeFuer(ohneArt.art)).toBe(gruppeFuer(vorlage(null)));
    expect(gruppeFuer(ausHit(h, h, undefined).art)).toBe(gruppeFuer(vorlage(undefined)));
  });
});

function hit(teil: Partial<Hit> & { id: number }): Hit {
  return {
    doc_id: null, slug: null, stadt: null, vorlagennummer: null, rolle: null,
    label: null, detail_url: null, pdf_view_url: null, gremium: null,
    sitzungsdatum: null, sitzung_id: null, snip: "", rank: 0, ...teil,
  };
}

describe("Gruppe.sortAbweichend", () => {
  it("meldet die Abweichung direkt, statt sie aus ohneSchluessel zu erraten", () => {
    // Regression: der Hinweis „steht nach Datum" wurde vorher daraus abgeleitet,
    // dass ALLE Einträge den Schlüssel von `sortiertNach` vermissen. Nach dem
    // Rückfall auf date_desc ist `sortiertNach` aber das Datum — und das HABEN
    // die Sitzungsunterlagen. Der Zähler war also 0 und der Hinweis blieb aus,
    // genau in dem Fall, für den er gedacht war (gemessen 2026-09-16 an einer
    // Protokollauszug-Gruppe unter „Vorlagennummer").
    const [g] = gruppiere(
      [
        eintrag("p1", sitzung("protokollauszug"), { datum: "2026-01-01" }),
        eintrag("p2", sitzung("protokollauszug"), { datum: "2026-05-05" }),
      ],
      "vnr"
    );
    expect(g.sortiertNach).toBe("date_desc");
    expect(g.sortAbweichend).toBe(true);
    expect(g.ohneSchluessel).toBe(0);
  });

  it("meldet keine Abweichung, wenn die Sortierung greift", () => {
    const [g] = gruppiere(
      [eintrag("v", vorlage("Antrag"), { vorlagennummer: "A-1" })],
      "vnr"
    );
    expect(g.sortAbweichend).toBe(false);
  });
});

describe("startetOffen", () => {
  it("die einzige Gruppe steht offen: es gibt nichts zu wählen", () => {
    expect(startetOffen(1)).toBe(true);
  });

  it("mehrere Gruppen bleiben zu, damit man sich eine aussucht", () => {
    expect(startetOffen(2)).toBe(false);
    expect(startetOffen(5)).toBe(false);
  });
});
