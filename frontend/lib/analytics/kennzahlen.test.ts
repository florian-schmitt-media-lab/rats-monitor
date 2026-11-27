import { describe, it, expect } from "vitest";
import {
  ARBEIT_MIN_MS,
  RHYTHMUS_FENSTER,
  RHYTHMUS_BAENDER,
  isoWoche,
  wau,
  dauReihe,
  aktiveZeit,
  funnel,
  rechercheOutput,
  kommunenAbdeckung,
  wiederkehrRhythmus,
  archivTiefe,
  erstloginKurve,
  mailKlicks,
  aboWachstum,
  juengsterBestand,
} from "./kennzahlen";
import type { ProfilTag } from "./rollup-lesen";
import {
  normalisiereTagesAggregat,
  normalisiereProfil,
  normalisiereBestand,
  type TagesAggregat,
  type NutzerProfil,
} from "./rollup-lesen";

function agg(tag: string, teil: Record<string, unknown>): TagesAggregat {
  return normalisiereTagesAggregat(teil, tag);
}

function profil(
  pseudonym: string,
  tage: Record<string, Partial<{ zeitMs: number; events: number; arbeit: boolean }>>,
  ersterTag?: string,
): NutzerProfil {
  return normalisiereProfil({ pseudonym, ersterTag, tage }, pseudonym) as NutzerProfil;
}

describe("Konstanten", () => {
  it("hält die Zehn-Minuten-Schwelle an EINER Stelle", () => {
    expect(ARBEIT_MIN_MS).toBe(10 * 60 * 1000);
  });
  it("misst den Rhythmus über 28 Tage", () => {
    expect(RHYTHMUS_FENSTER).toBe(28);
    expect(RHYTHMUS_BAENDER.map((b) => b.min)).toEqual([16, 8, 4, 2, 1]);
  });
});

describe("isoWoche", () => {
  it("beginnt am Montag und endet am Sonntag", () => {
    // 24.08.2026 ist ein Montag, 30.08.2026 der Sonntag derselben Woche.
    expect(isoWoche("2026-08-24")).toBe(isoWoche("2026-08-30"));
    expect(isoWoche("2026-08-23")).not.toBe(isoWoche("2026-08-24"));
  });

  it("zählt den Jahreswechsel nach ISO, nicht nach Kalenderjahr", () => {
    // 31.12.2025 (Mittwoch) gehört noch in die KW 1 des Jahres 2026.
    expect(isoWoche("2025-12-31")).toBe("2026-W01");
    expect(isoWoche("2026-01-01")).toBe("2026-W01");
  });
});

describe("wau", () => {
  it("vereinigt die Nutzer-Listen einer ISO-Woche", () => {
    const reihe = wau([
      agg("2026-08-24", { nutzer: ["a", "b"] }),
      agg("2026-08-25", { nutzer: ["b", "c"] }),
      agg("2026-08-31", { nutzer: ["a"] }),
    ]);
    expect(reihe).toEqual([
      { woche: "2026-W35", von: "2026-08-24", bis: "2026-08-30", nutzer: 3 },
      { woche: "2026-W36", von: "2026-08-31", bis: "2026-09-06", nutzer: 1 },
    ]);
  });

  it("liefert bei leerem Zeitraum eine leere Reihe", () => {
    expect(wau([])).toEqual([]);
  });
});

describe("dauReihe", () => {
  it("zählt distinct Pseudonyme je Tag in der Reihenfolge der Aggregate", () => {
    expect(
      dauReihe([
        agg("2026-08-23", { nutzer: ["a"] }),
        agg("2026-08-24", { nutzer: ["a", "b"] }),
      ]),
    ).toEqual([
      { tag: "2026-08-23", nutzer: 1 },
      { tag: "2026-08-24", nutzer: 2 },
    ]);
  });
});

describe("aktiveZeit", () => {
  it("summiert je Nutzer über den Zeitraum und rechnet Median und Mittel", () => {
    const z = aktiveZeit([
      agg("2026-08-23", { zeitMsJeNutzer: { a: 1000, b: 3000 } }),
      agg("2026-08-24", { zeitMsJeNutzer: { a: 1000, c: 9000 } }),
    ]);
    // a=2000, b=3000, c=9000 -> gesamt 14000, Median 3000, Mittel 14000/3
    expect(z.gesamtMs).toBe(14000);
    expect(z.aktiveNutzer).toBe(3);
    expect(z.medianMs).toBe(3000);
    expect(z.mittelMs).toBeCloseTo(14000 / 3, 5);
    // Die Verteilung ist eine ANONYME, aufsteigend sortierte Liste von Werten:
    // kein Pseudonym verlässt diese Funktion.
    expect(z.verteilungMs).toEqual([2000, 3000, 9000]);
  });

  it("mittelt bei gerader Anzahl die beiden mittleren Werte", () => {
    const z = aktiveZeit([agg("2026-08-24", { zeitMsJeNutzer: { a: 1000, b: 2000 } })]);
    expect(z.medianMs).toBe(1500);
  });

  it("ist bei leerem Zeitraum überall null statt NaN", () => {
    const z = aktiveZeit([]);
    expect(z).toEqual({
      gesamtMs: 0,
      aktiveNutzer: 0,
      medianMs: 0,
      mittelMs: 0,
      verteilungMs: [],
    });
  });
});

describe("funnel", () => {
  const tage = ["2026-08-23", "2026-08-24"];

  it("verlangt für 'gearbeitet' Aktion UND zehn Minuten", () => {
    const f = funnel({
      aggregate: [
        agg("2026-08-23", { nutzer: ["a", "b", "c"], zeitMsJeNutzer: { a: 700000, b: 700000, c: 60000 } }),
      ],
      profile: [
        // a: Aktion + Zeit -> gearbeitet
        profil("a", { "2026-08-23": { arbeit: true, events: 5 } }),
        // b: Zeit, aber keine Arbeitsaktion
        profil("b", { "2026-08-23": { arbeit: false, events: 5 } }),
        // c: Aktion, aber nur eine Minute
        profil("c", { "2026-08-23": { arbeit: true, events: 5 } }),
      ],
      bestand: null,
      tage,
    });
    expect(f.besucht).toBe(3);
    expect(f.gearbeitet).toBe(1);
  });

  it("summiert die Zeit über den Zeitraum, nicht je Tag", () => {
    const haelfte = ARBEIT_MIN_MS / 2 + 1;
    const f = funnel({
      aggregate: [
        agg("2026-08-23", { nutzer: ["a"], zeitMsJeNutzer: { a: haelfte } }),
        agg("2026-08-24", { nutzer: ["a"], zeitMsJeNutzer: { a: haelfte } }),
      ],
      profile: [profil("a", { "2026-08-24": { arbeit: true } })],
      bestand: null,
      tage,
    });
    expect(f.gearbeitet).toBe(1);
  });

  it("zählt Arbeitstage AUSSERHALB des Zeitraums nicht mit", () => {
    const f = funnel({
      aggregate: [agg("2026-08-24", { nutzer: ["a"], zeitMsJeNutzer: { a: 900000 } })],
      profile: [profil("a", { "2026-01-01": { arbeit: true } })],
      bestand: null,
      tage,
    });
    expect(f.gearbeitet).toBe(0);
  });

  it("schneidet 'abonniert' gegen die Besucher des Zeitraums", () => {
    const f = funnel({
      aggregate: [agg("2026-08-24", { nutzer: ["a", "b"] })],
      profile: [],
      bestand: normalisiereBestand({ nutzerMitAbo: ["a", "z"] }, "2026-08-24"),
      tage,
    });
    // z hat ein Abo, war im Zeitraum aber nicht da -> nicht im Trichter.
    expect(f.abonniert).toBe(1);
    expect(f.abonniertGesamt).toBe(2);
  });

  it("ist ohne Bestands-Snapshot bei 'abonniert' ehrlich null", () => {
    const f = funnel({
      aggregate: [agg("2026-08-24", { nutzer: ["a"] })],
      profile: [],
      bestand: null,
      tage,
    });
    expect(f.abonniert).toBe(0);
    expect(f.abonniertGesamt).toBe(0);
  });
});

describe("rechercheOutput", () => {
  it("zieht die Zähler aus den Tages-Aggregaten", () => {
    const r = rechercheOutput([
      agg("2026-08-23", {
        suchen: 4,
        features: {
          pdf_opened: 3,
          person_opened: 1,
          summary_regenerated: 2,
          feedback_sent: 1,
          abo_angelegt: 1,
        },
      }),
      agg("2026-08-24", { suchen: 5, features: { pdf_opened: 2 } }),
    ]);
    expect(r).toEqual({
      suchen: 9,
      pdfGeoeffnet: 5,
      personenGeoeffnet: 1,
      zusammenfassungenNeu: 2,
      feedback: 1,
      aboAnlagen: 1,
    });
  });
});

describe("kommunenAbdeckung", () => {
  const tage = [
    agg("2026-08-23", { topKommunen: [{ slug: "melle", n: 5 }, { slug: "bramsche", n: 1 }] }),
    agg("2026-08-24", { topKommunen: [{ slug: "melle", n: 2 }] }),
  ];

  it("vereinigt die Slugs der Tage und misst gegen die übergebene Portalzahl", () => {
    // Der Nenner kommt aus dem Bestand (lib/kommunen-zahl-server.portaleZahl),
    // nicht aus einer Konstante: dort stand bis 2026-09-23 „28", als es
    // längst mehr Portale waren.
    const a = kommunenAbdeckung(tage, 45);
    expect(a.anzahl).toBe(2);
    expect(a.gesamt).toBe(45);
    expect(a.anteil).toBeCloseTo(2 / 45, 5);
    expect(a.slugs).toEqual(["bramsche", "melle"]);
  });

  it("rechnet keinen Anteil, wenn die Portalzahl fehlt", () => {
    const a = kommunenAbdeckung(tage, null);
    expect(a.anzahl).toBe(2);
    expect(a.gesamt).toBeNull();
    expect(a.anteil).toBeNull();
  });
});

describe("wiederkehrRhythmus", () => {
  it("sortiert jeden Nutzer nach aktiven Tagen im Fenster in ein Band", () => {
    const fenster: string[] = [];
    for (let i = 1; i <= 28; i++) fenster.push(`2026-08-${String(i).padStart(2, "0")}`);

    const tageMit = (n: number) =>
      Object.fromEntries(fenster.slice(0, n).map((t) => [t, { events: 1 }]));

    const bänder = wiederkehrRhythmus(
      [
        profil("taeglich", tageMit(20)),
        profil("mehrmals", tageMit(10)),
        profil("woechentlich", tageMit(5)),
        profil("gelegentlich", tageMit(3)),
        profil("einmalig", tageMit(1)),
        profil("gar-nicht", {}),
      ],
      fenster,
    );
    expect(bänder.map((b) => b.nutzer)).toEqual([1, 1, 1, 1, 1]);
    expect(bänder[0].label).toBe("praktisch täglich");
    expect(bänder[4].label).toBe("einmalig");
  });

  it("zählt einen Tag ohne Ereignisse nicht als aktiven Tag", () => {
    const bänder = wiederkehrRhythmus(
      [profil("a", { "2026-08-24": { events: 0 }, "2026-08-23": { events: 2 } })],
      ["2026-08-23", "2026-08-24"],
    );
    expect(bänder.find((b) => b.min === 1)?.nutzer).toBe(1);
  });
});

describe("archivTiefe", () => {
  it("summiert die Altersklassen und rechnet den Anteil über 90 Tage", () => {
    const t = archivTiefe([
      agg("2026-08-23", { archivTiefe: { u7t: 4, u30t: 2, u90t: 2, u365t: 1, mehr_als_1j: 1 } }),
      agg("2026-08-24", { archivTiefe: { u7t: 2, unbekannt: 3 } }),
    ]);
    expect(t.buckets.u7t).toBe(6);
    expect(t.buckets.unbekannt).toBe(3);
    expect(t.gesamt).toBe(15);
    // Älter als 90 Tage = u365t + mehr_als_1j; "unbekannt" zählt nicht mit,
    // weder oben noch unten.
    expect(t.aelterAls90).toBe(2);
    expect(t.bekannt).toBe(12);
    expect(t.anteilAelterAls90).toBeCloseTo(2 / 12, 5);
  });

  it("liefert bei fehlenden Daten 0 statt NaN", () => {
    expect(archivTiefe([]).anteilAelterAls90).toBe(0);
  });
});

describe("erstloginKurve", () => {
  it("kumuliert die Erstlogins über die ganze Geschichte", () => {
    const kurve = erstloginKurve([
      profil("a", {}, "2026-08-01"),
      profil("b", {}, "2026-08-01"),
      profil("c", {}, "2026-08-03"),
    ]);
    expect(kurve).toEqual([
      { tag: "2026-08-01", neu: 2, kumuliert: 2 },
      { tag: "2026-08-03", neu: 1, kumuliert: 3 },
    ]);
  });

  it("zeigt auf Wunsch nur den Zeitraum, rechnet die Vorgeschichte aber mit", () => {
    const kurve = erstloginKurve(
      [profil("a", {}, "2026-07-01"), profil("b", {}, "2026-08-24")],
      ["2026-08-23", "2026-08-24"],
    );
    expect(kurve).toEqual([
      { tag: "2026-08-23", neu: 0, kumuliert: 1 },
      { tag: "2026-08-24", neu: 1, kumuliert: 2 },
    ]);
  });

  it("ignoriert Profile ohne ersten Tag", () => {
    expect(erstloginKurve([profil("a", {})])).toEqual([]);
  });
});

describe("mailKlicks", () => {
  it("summiert die Klicks und stellt sie den versandten Mails gegenüber", () => {
    const k = mailKlicks([
      agg("2026-08-23", {
        klicksMail: { gesamt: 3, jeMail: { "20260823-a1": 3 } },
        versand: { mails: 10, empfaenger: 4, dokumente: 12 },
      }),
      agg("2026-08-24", {
        klicksMail: { gesamt: 1, jeMail: { "20260823-a1": 1 } },
        versand: { mails: 2, empfaenger: 1, dokumente: 3 },
      }),
    ]);
    expect(k.gesamt).toBe(4);
    expect(k.versandteMails).toBe(12);
    expect(k.rate).toBeCloseTo(4 / 12, 5);
    expect(k.jeTag).toEqual([
      { tag: "2026-08-23", klicks: 3 },
      { tag: "2026-08-24", klicks: 1 },
    ]);
    expect(k.jeMail).toEqual([{ mail: "20260823-a1", klicks: 4 }]);
  });

  it("teilt nicht durch null", () => {
    expect(mailKlicks([]).rate).toBe(0);
    expect(mailKlicks([]).jeArt.thema.rate).toBe(0);
    expect(mailKlicks([]).jeArt.person.rate).toBe(0);
  });

  it("schlüsselt Klicks und Mails nach Abo-Art auf", () => {
    const k = mailKlicks([
      agg("2026-09-24", {
        klicksMail: { gesamt: 4, jeMail: {}, jeArt: { thema: 2, person: 1, unbekannt: 1 } },
        versand: { mails: 6, mails_thema: 4, mails_person: 2 },
      }),
      agg("2026-09-25", {
        klicksMail: { gesamt: 2, jeMail: {}, jeArt: { thema: 1, person: 1 } },
        versand: { mails: 4, mails_thema: 1, mails_person: 3 },
      }),
    ]);
    expect(k.jeArtVollstaendig).toBe(true);
    expect(k.jeArt.thema).toEqual({ klicks: 3, mails: 5, rate: 3 / 5 });
    expect(k.jeArt.person).toEqual({ klicks: 2, mails: 5, rate: 2 / 5 });
    // Klicks aus alten Mails ohne Art bleiben sichtbar, statt einer Art
    // zugeschlagen zu werden.
    expect(k.jeArt.unbekannt).toEqual({ klicks: 1 });
  });

  it("gilt als unvollständig, sobald ein Tag von vor der Aufteilung im Zeitraum liegt", () => {
    // 23.09.: Rollup kannte die Art noch nicht, Mails ohne Teilsummen. Die
    // Art-Raten wären hier zu klein, also schweigt die Ansicht.
    const k = mailKlicks([
      agg("2026-09-23", {
        klicksMail: { gesamt: 3, jeMail: {} },
        versand: { mails: 10 },
      }),
      agg("2026-09-24", {
        klicksMail: { gesamt: 1, jeMail: {}, jeArt: { thema: 1 } },
        versand: { mails: 2, mails_thema: 2 },
      }),
    ]);
    expect(k.jeArtVollstaendig).toBe(false);
  });

  it("gilt auch dann als unvollständig, wenn nur die Klicks eines Alt-Tags fehlen", () => {
    // Alt-Tag ohne Versand, aber mit Klicks: die Mails summieren sich, die
    // Klick-Teile aber nicht auf die Gesamtzahl.
    const k = mailKlicks([
      agg("2026-09-23", { klicksMail: { gesamt: 5, jeMail: {} } }),
      agg("2026-09-24", {
        klicksMail: { gesamt: 1, jeMail: {}, jeArt: { person: 1 } },
        versand: { mails: 2, mails_person: 2 },
      }),
    ]);
    expect(k.jeArtVollstaendig).toBe(false);
  });

  it("ist ohne versandte Mails nicht vollständig — es gibt nichts aufzuschlüsseln", () => {
    expect(mailKlicks([]).jeArtVollstaendig).toBe(false);
  });
});

describe("aboWachstum", () => {
  it("formt die Snapshots zu einer Zeitreihe", () => {
    const reihe = aboWachstum([
      normalisiereBestand(
        { themenAbos: 3, personenAbos: 1, aktiveAbos: 4, nutzerMitAbo: ["a", "b"] },
        "2026-08-23",
      ),
      normalisiereBestand({ themenAbos: 5, nutzerMitAbo: ["a"] }, "2026-08-24"),
    ]);
    expect(reihe).toMatchObject([
      { tag: "2026-08-23", themenAbos: 3, personenAbos: 1, aktiveAbos: 4, nutzerMitAbo: 2 },
      { tag: "2026-08-24", themenAbos: 5, personenAbos: 0, aktiveAbos: 0, nutzerMitAbo: 1 },
    ]);
  });

  it("zählt die Abonnenten je Abo-Art, wer beides hat, in beiden", () => {
    const [punkt] = aboWachstum([
      normalisiereBestand(
        {
          nutzerMitAbo: ["a", "b", "c"],
          nutzerMitThemenAbo: ["a", "b"],
          nutzerMitPersonenAbo: ["b", "c"],
        },
        "2026-09-25",
      ),
    ]);
    expect(punkt.nutzerMitAbo).toBe(3);
    expect(punkt.nutzerMitThemenAbo).toBe(2);
    expect(punkt.nutzerMitPersonenAbo).toBe(2);
    expect(punkt.jeArtVollstaendig).toBe(true);
  });

  it("schweigt bei Snapshots von vor der Aufteilung", () => {
    // Alt-Snapshot: Abonnenten bekannt, Art-Listen fehlen. „0 mit Themen-Abo"
    // wäre eine falsche Tatsachenbehauptung.
    const [alt, teilweise, leer] = aboWachstum([
      normalisiereBestand({ nutzerMitAbo: ["a", "b"] }, "2026-09-01"),
      normalisiereBestand(
        { nutzerMitAbo: ["a", "b"], nutzerMitThemenAbo: ["a"] },
        "2026-09-02",
      ),
      normalisiereBestand({}, "2026-09-03"),
    ]);
    expect(alt.jeArtVollstaendig).toBe(false);
    expect(teilweise.jeArtVollstaendig).toBe(false);
    expect(leer.jeArtVollstaendig).toBe(false);
  });

  it("findet den jüngsten Snapshot, auch bei unsortierter Eingabe", () => {
    const alt = normalisiereBestand({}, "2026-08-01");
    const neu = normalisiereBestand({}, "2026-08-24");
    expect(juengsterBestand([neu, alt])?.tag).toBe("2026-08-24");
    expect(juengsterBestand([])).toBeNull();
  });
});

describe("Funnel: was als Arbeit zählt", () => {
  function profil(tage: Record<string, Partial<ProfilTag>>): NutzerProfil {
    const voll: Record<string, ProfilTag> = {};
    for (const [t, w] of Object.entries(tage)) {
      voll[t] = { zeitMs: 0, events: 0, suchen: 0, pdf: 0, arbeit: false, features: {}, ...w };
    }
    const k = Object.keys(voll).sort();
    return { v: 1, pseudonym: "p1", ersterTag: k[0], letzterTag: k[k.length - 1], tage: voll };
  }
  const agg = (tag: string, zeitMs: number) =>
    normalisiereTagesAggregat({ nutzer: ["p1"], zeitMsJeNutzer: { p1: zeitMs } }, tag);

  it("zählt Anmelden und einen Mail-Klick NICHT als Arbeit", () => {
    // Beide tragen im Rollup `arbeit: true` (er kennt die Registry nicht).
    // Ohne die Registry-Prüfung im Leser genügte ein Login plus ein offener
    // Tab, um im Funnel als „gearbeitet" zu erscheinen.
    const f = funnel({
      aggregate: [agg("2026-08-24", 30 * 60_000)],
      profile: [profil({ "2026-08-24": { arbeit: true, features: { login: 1, abo_klick: 2 } } })],
      bestand: null,
      tage: ["2026-08-24"],
    });
    expect(f.besucht).toBe(1);
    expect(f.gearbeitet).toBe(0);
  });

  it("zählt eine Volltextsuche als Arbeit", () => {
    const f = funnel({
      aggregate: [agg("2026-08-24", 30 * 60_000)],
      profile: [profil({ "2026-08-24": { arbeit: true, features: { search_performed: 1 } } })],
      bestand: null,
      tage: ["2026-08-24"],
    });
    expect(f.gearbeitet).toBe(1);
  });

  it("verlangt zusätzlich die Zehn-Minuten-Schwelle", () => {
    const f = funnel({
      aggregate: [agg("2026-08-24", 5 * 60_000)],
      profile: [profil({ "2026-08-24": { arbeit: true, features: { search_performed: 1 } } })],
      bestand: null,
      tage: ["2026-08-24"],
    });
    expect(f.gearbeitet).toBe(0);
  });

  it("fällt bei Alt-Profilen ohne features auf das gröbere Flag zurück", () => {
    // Rückwirkend auf null zu setzen wäre schlimmer als die alte Ungenauigkeit.
    const f = funnel({
      aggregate: [agg("2026-08-24", 30 * 60_000)],
      profile: [profil({ "2026-08-24": { arbeit: true } })],
      bestand: null,
      tage: ["2026-08-24"],
    });
    expect(f.gearbeitet).toBe(1);
  });
});
