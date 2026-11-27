import { describe, expect, it } from "vitest";
import {
  ARCHIV_TEILE,
  archivHinweis,
  archivTeilVon,
  archivVollstaendig,
  manifestFuerGebiet,
  manifestImGebiet,
  archivMonate,
  brauchtArchiv,
  mergeNachId,
  schnittMonat,
  type ArchivInfo,
} from "./explorer-archiv";

/**
 * Der Explorer liefert standardmaessig nur das Aktuell-Fenster aus (seit
 * 2026-09-16 sechs Monate, vorher zwoelf — s. `s3split.AKTUELL_MONATE`)
 * (data/explorer-aktuell.json); alles Aeltere liegt in einer zweiten Datei und
 * wird nachgeladen. Diese Datei haelt die reine Logik dazu: WANN wird
 * nachgeladen, und wie werden beide Staende zusammengefuehrt.
 *
 * Warum ueberhaupt: der volle Index geht als RSC-Payload an jeden Besucher —
 * 10,2 MB bei 7.105 Vorlagen, mit dem Musterstaedter Archiv (ab 2021-06) waeren
 * es ~14 MB. Das Archiv ist Recherche-Material, kein Erstaufruf-Material.
 */

const SCHNITT = "2025-08-01";

describe("brauchtArchiv", () => {
  it("laedt nichts, solange es kein Archiv gibt", () => {
    // schnitt === null heisst: die Pipeline liefert (noch) keine geteilte
    // Fassung, das Frontend hat den vollen Index. Dann gibt es nichts
    // nachzuladen — und ein Ladeversuch liefe ins Leere.
    expect(brauchtArchiv({ q: "kita", mfrom: "2020-01-01", mto: "" }, null)).toBe(false);
  });

  it("laedt nichts im Standardfall (keine Suche, kein Zeitraum)", () => {
    expect(brauchtArchiv({ q: "", mfrom: "", mto: "" }, SCHNITT)).toBe(false);
  });

  it("laedt bei einer Volltextsuche", () => {
    // Die Volltextsuche laeuft server-seitig ueber den GANZEN Bestand — auch
    // ueber das Archiv. Ohne die Archiv-Daten faenden ihre Treffer im Explorer
    // keine Karte und fielen still aus der Trefferliste.
    expect(brauchtArchiv({ q: "Windpark", mfrom: "", mto: "" }, SCHNITT)).toBe(true);
    expect(brauchtArchiv({ q: "   ", mfrom: "", mto: "" }, SCHNITT)).toBe(false);
  });

  it("laedt, sobald der gewaehlte Zeitraum vor den Schnitt reicht", () => {
    expect(brauchtArchiv({ q: "", mfrom: "2022-03-01", mto: "" }, SCHNITT)).toBe(true);
    expect(brauchtArchiv({ q: "", mfrom: "2026-01-01", mto: "" }, SCHNITT)).toBe(false);
  });

  it("laedt bei einer offenen Untergrenze mit gesetzter Obergrenze", () => {
    // "ab Beginn bis Maerz 2024" reicht per Definition ins Archiv.
    expect(brauchtArchiv({ q: "", mfrom: "", mto: "2024-03-31" }, SCHNITT)).toBe(true);
  });

  it("laedt bei einem Monats-Wert ohne Tag", () => {
    // Die Monats-Selects setzen "2022-03"; ein reiner String-Vergleich gegen
    // "2025-08-01" wuerde ohne Normalisierung trotzdem stimmen — dieser Test
    // haelt das fest, damit ein spaeterer Umbau es nicht kaputtmacht.
    expect(brauchtArchiv({ q: "", mfrom: "2022-03", mto: "" }, SCHNITT)).toBe(true);
  });
});

describe("mergeNachId", () => {
  const a = (id: string, d: string) => ({ id, freigabedatum: d });

  it("haengt das Archiv an und sortiert neueste zuerst", () => {
    const out = mergeNachId([a("1", "2026-05-01")], [a("2", "2022-03-04")],
                            (r) => r.freigabedatum);
    expect(out.map((r) => r.id)).toEqual(["1", "2"]);
  });

  it("der aktuelle Stand gewinnt bei gleicher id", () => {
    // Der Grenzmonat liegt mit Absicht in BEIDEN Dateien (Lueckenfreiheit beim
    // Monatswechsel, s. s3split.py). Der aktuelle Stand ist der frischere.
    const out = mergeNachId([{ id: "1", freigabedatum: "2025-08-15", v: "neu" }],
                            [{ id: "1", freigabedatum: "2025-08-15", v: "alt" }],
                            (r) => r.freigabedatum);
    expect(out).toHaveLength(1);
    expect(out[0].v).toBe("neu");
  });

  it("Eintraege ohne Datum verschwinden nicht", () => {
    const out = mergeNachId<{ id: string; freigabedatum: string | null }>(
      [{ id: "1", freigabedatum: null }], [a("2", "2022-01-01")],
      (r) => r.freigabedatum);
    expect(out.map((r) => r.id).sort()).toEqual(["1", "2"]);
  });
});

describe("archivMonate", () => {
  it("zaehlt die Monate der Archiv-Spanne auf", () => {
    // Ohne diese Monate stuenden sie gar nicht in den Zeitraum-Selects — und
    // niemand koennte das Nachladen ueberhaupt ausloesen.
    const info: ArchivInfo[] = [{ key: "k", von: "2022-11", bis: "2023-02", anzahl: 9 }];
    expect(archivMonate(info)).toEqual(["2022-11", "2022-12", "2023-01", "2023-02"]);
  });

  it("kommt mit leerem oder unvollstaendigem Manifest klar", () => {
    expect(archivMonate([])).toEqual([]);
    expect(archivMonate([{ key: "k", von: null, bis: null, anzahl: 0 } as ArchivInfo])).toEqual([]);
  });
});

describe("archivHinweis", () => {
  const info: ArchivInfo[] = [{ key: "k", von: "2021-06", bis: "2025-07", anzahl: 3274 }];

  it("zeigt ohne Archiv keinen Knopf", () => {
    // Ein Knopf, der nichts nachlaedt, ist schlimmer als keiner.
    expect(archivHinweis([], "idle").art).toBe("keins");
    expect(archivHinweis([{ key: "k", von: "2021-06", bis: "2021-06", anzahl: 0 }],
                         "idle").art).toBe("keins");
  });

  it("nennt Spanne und Anzahl, solange nichts geladen ist", () => {
    // Die Zahl gehoert in den Knopf: "Archiv laden" allein verschweigt, ob
    // dahinter zwanzig oder dreitausend Vorlagen liegen.
    expect(archivHinweis(info, "idle")).toEqual({
      art: "ladbar", von: "2021-06", bis: "2025-07", anzahl: 3274,
    });
  });

  it("unterscheidet laedt, geladen und Fehler", () => {
    expect(archivHinweis(info, "laedt").art).toBe("laedt");
    expect(archivHinweis(info, "da").art).toBe("geladen");
    expect(archivHinweis(info, "fehler").art).toBe("fehler");
  });
});

// ---- schnittMonat ----------------------------------------------------------
describe("schnittMonat", () => {
  /**
   * Die Hinweiszeile im Explorer sagte bis zum 2026-09-16 als FESTER TEXT
   * „Angezeigt sind zunaechst die letzten 12 Monate" — und log ab dem Tag, an
   * dem `s3split.AKTUELL_MONATE` auf 6 fiel. Genau die Zeile ist der einzige
   * Ort, an dem ein Nutzer erfaehrt, dass die Trefferzahl nicht ueber dem
   * ganzen Bestand steht; sie darf deshalb keine Zahl behaupten, die woanders
   * gepflegt wird. Der Monat kommt jetzt aus dem `schnitt` der Daten.
   */
  it("nennt den Monat, ab dem die Seite ausliefert", () => {
    expect(schnittMonat("2026-03-01")).toBe("2026-03");
  });

  it("schweigt ohne Schnitt — dann liegt ohnehin der volle Index vor", () => {
    expect(schnittMonat(null)).toBe(null);
    expect(schnittMonat("")).toBe(null);
  });

  it("schweigt bei Unfug statt einen falschen Monat zu behaupten", () => {
    expect(schnittMonat("Maerz")).toBe(null);
    expect(schnittMonat("2026-3-1")).toBe(null);
  });
});

// Der Archiv-Endpunkt liefert in Teilen aus, weil Vercel eine vorgerenderte
// Antwort ueber 19,07 MB beim Deploy abweist (am 2026-09-23 wog der eine
// Endpunkt 21,31 MB). Die Zuordnung Id -> Teil muss STABIL sein: die Teile
// revalidieren unabhaengig voneinander, und haengt die Zuordnung am Bestand
// (etwa Array-Scheiben), rutscht beim Wachsen ein Eintrag zwischen zwei
// Teilen durch und fehlt still.
describe("archivTeilVon", () => {
  it("liegt immer im Bereich der Teile", () => {
    for (let i = 0; i < 1000; i++) {
      const t = archivTeilVon(`musterstadt:${i}`);
      expect(Number.isInteger(t)).toBe(true);
      expect(t).toBeGreaterThanOrEqual(0);
      expect(t).toBeLessThan(ARCHIV_TEILE);
    }
  });

  it("haengt nur an der Id", () => {
    expect(archivTeilVon("melle:4711")).toBe(archivTeilVon("melle:4711"));
  });

  it("verteilt gleichmaessig genug, dass kein Teil die Grenze erbt", () => {
    const zaehler = new Array(ARCHIV_TEILE).fill(0);
    const n = 20000;
    for (let i = 0; i < n; i++) zaehler[archivTeilVon(`kommune${i % 59}:${100000 + i}`)]++;
    const schnitt = n / ARCHIV_TEILE;
    for (const z of zaehler) expect(z).toBeLessThan(schnitt * 1.25);
  });
});

// Ein leerer Archiv-Teil darf nie als „Das Archiv ist geladen" durchgehen:
// die Trefferzahl laese sich dann wie ein endgueltiges Ergebnis, und genau das
// passierte, wenn GCS beim Neubau eines Teils nicht lesbar war.
describe("archivVollstaendig", () => {
  const n = ARCHIV_TEILE;
  // Jeder Teil nennt `gesamt`: die Zahl der Archiv-Vorlagen in der Datei, aus
  // der er gebaut wurde. Stimmen alle Teile darin ueberein, muss die Summe
  // genau diese Zahl sein.
  const teile = (anzahlen: number[], gesamt?: number) =>
    anzahlen.map((anzahl) => ({ anzahl, gesamt }));
  const voll = teile(new Array(n).fill(1400), 1400 * n);

  it("nimmt ein vollstaendiges Archiv an", () => {
    expect(archivVollstaendig(voll, 1400 * n)).toBe(true);
  });

  it("verlangt die Summe, die die Teile selbst nennen", () => {
    const zuWenig = teile([...new Array(n - 1).fill(1400), 700], 1400 * n);
    expect(archivVollstaendig(zuWenig, 1400 * n)).toBe(false);
  });

  it("lehnt ein ganz leeres Archiv ab, wenn das Manifest Eintraege verspricht", () => {
    expect(archivVollstaendig(teile(new Array(n).fill(0)), 11_196)).toBe(false);
  });

  it("lehnt einen einzelnen leeren Teil bei grossem Archiv ab", () => {
    const einerLeer = teile(new Array(n).fill(1400));
    einerLeer[3] = { anzahl: 0, gesamt: undefined };
    expect(archivVollstaendig(einerLeer, 11_196)).toBe(false);
  });

  // Teile revalidieren unabhaengig: nennen sie verschiedene `gesamt`, stammen
  // sie aus zwei Dateifassungen (ein paar Minuten nach einem Pipeline-Lauf).
  // Dann gilt die Summe gegen die kleinste Fassung, als Untergrenze.
  it("toleriert Teile aus zwei Fassungen, solange die kleinere erreicht ist", () => {
    const gemischt = voll.map((t, i) => (i === 0 ? { anzahl: 1450, gesamt: 1400 * n + 50 } : t));
    expect(archivVollstaendig(gemischt, 1400 * n)).toBe(true);
    const gemischtZuWenig = gemischt.map((t, i) => (i === 1 ? { ...t, anzahl: 100 } : t));
    expect(archivVollstaendig(gemischtZuWenig, 1400 * n)).toBe(false);
  });

  it("laesst leere Teile bei kleinem Archiv zu", () => {
    expect(archivVollstaendig(teile([3, 0, 2, 0, 1, 0, 0, 1], 7), 7)).toBe(true);
  });

  it("verlangt nichts, wenn weder Manifest noch Teile ein Archiv kennen", () => {
    expect(archivVollstaendig(teile(new Array(n).fill(0), 0), 0)).toBe(true);
  });
});

describe("manifestFuerGebiet", () => {
  // Seit 2026-09-23 laedt jeder nur das Archiv seines Gebiets; das Manifest
  // zaehlt aber alle Gebiete. Es darf deshalb nur noch den einen Fall
  // abfangen, fuer den es da ist: die fehlende Archiv-Datei. Ob die fehlt,
  // sagen die Teile selbst (`datei`: Archiv-Vorlagen der ganzen Datei).
  it("schweigt, wenn die Datei Eintraege hat — auch fuer ein Gebiet ohne Archiv", () => {
    const teile = [{ datei: 11_196 }, { datei: 11_196 }];
    expect(manifestFuerGebiet(teile, 11_196)).toBe(0);
    // Ein Gebiet ohne einen einzigen Archiv-Eintrag ist damit vollstaendig.
    const leer = [{ anzahl: 0, gesamt: 0 }, { anzahl: 0, gesamt: 0 }];
    expect(archivVollstaendig(leer, manifestFuerGebiet(teile, 11_196))).toBe(true);
  });

  it("gibt das Manifest weiter, wenn die Datei leer oder unbekannt ist", () => {
    expect(manifestFuerGebiet([{ datei: 0 }, { datei: 0 }], 11_196)).toBe(11_196);
    expect(manifestFuerGebiet([{}, {}], 11_196)).toBe(11_196);
    const leer = [{ anzahl: 0, gesamt: 0 }, { anzahl: 0, gesamt: 0 }];
    expect(archivVollstaendig(leer, manifestFuerGebiet([{ datei: 0 }], 11_196))).toBe(false);
  });
});

describe("manifestImGebiet", () => {
  // Das Manifest der Pipeline zaehlt alle Gebiete. Knopf („Archiv laden (N
  // Vorlagen)"), Monatsauswahl und Vollstaendigkeitspruefung sollen aber vom
  // eigenen Gebiet sprechen: die Aktuell-Route zaehlt deshalb selbst nach.
  const manifest = [{ key: "data/explorer-archiv.json", von: "2021-05", bis: "2026-03", anzahl: 11_196 }];
  const v = (freigabedatum: string | null) => ({ freigabedatum });

  it("zaehlt und spannt nur die Archiv-Vorlagen des Gebiets", () => {
    expect(manifestImGebiet(manifest, [v("2025-02-10"), v("2024-11-03"), v("2026-03-31")], 11_196)).toEqual([
      { key: "data/explorer-archiv.json", von: "2024-11", bis: "2026-03", anzahl: 3 },
    ]);
  });

  it("ist leer, wenn das Gebiet kein Archiv hat — dann gibt es keinen Knopf", () => {
    expect(manifestImGebiet(manifest, [], 11_196)).toEqual([]);
  });

  it("ist leer ohne Manifest (kein Zeit-Split)", () => {
    expect(manifestImGebiet([], [v("2025-02-10")], 1)).toEqual([]);
  });

  // Die Pipeline laesst Eintraege ohne Datum im Aktuell-Fenster; sollte doch
  // einer im Archiv stehen, zaehlt er mit, nur die Spanne kennt ihn nicht.
  it("zaehlt auch Eintraege ohne Datum", () => {
    expect(manifestImGebiet(manifest, [v(null), v("2025-01-01")], 11_196)[0]).toMatchObject({
      von: "2025-01",
      bis: "2025-01",
      anzahl: 2,
    });
  });

  // Fehlt die Archiv-Datei (404), liest die Route ein leeres Archiv. Ein
  // leeres Manifest liesse den Knopf dann still verschwinden; das
  // Pipeline-Manifest laesst ihn stehen, und das Laden scheitert sichtbar
  // (manifestFuerGebiet).
  it("behaelt das Pipeline-Manifest, wenn die Archiv-Datei leer ist", () => {
    expect(manifestImGebiet(manifest, [], 0)).toBe(manifest);
  });

  // Mehrere Archiv-Dateien (Sharding je Jahrgang) kann der Zuschnitt nicht
  // zuordnen, weil ein Eintrag seine Datei nicht nennt. Dann bleibt das
  // Manifest wie es ist — lieber die bisherige Gesamtzahl als eine geratene.
  it("laesst ein Manifest mit mehreren Dateien unveraendert", () => {
    const zwei = [...manifest, { ...manifest[0], key: "data/explorer-archiv-2.json" }];
    expect(manifestImGebiet(zwei, [v("2025-02-10")], 11_196)).toBe(zwei);
  });
});
