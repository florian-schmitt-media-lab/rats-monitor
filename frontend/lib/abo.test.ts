import { describe, it, expect } from "vitest";
import {
  dienstKonfiguriert,
  basisUrl,
  normalisiereRegel,
  normalisiereTreffer,
  trefferDokumentId,
  normalisiereEntwurf,
  normalisiereAbo,
  normalisiereAbos,
  normalisiereRueckblick,
  rhythmusLabel,
  RHYTHMEN,
  portalLabel,
  slugLabel,
  begriffLabel,
  chipGruppen,
  regelKurzfassung,
  aufzaehlung,
  konfidenzLabel,
  sekundenText,
  laufHinweis,
  istGesperrt,
  emailPlausibel,
  abonnierenMoeglich,
  fehlerText,
  netzFehlerText,
  parseJsonSicher,
  AboFehler,
  abosPfad,
  leereListeText,
  teileAbos,
  rueckblickZusammenfassung,
  type AboRegel,
} from "./abo";

function regel(over: Partial<AboRegel> = {}): AboRegel {
  return {
    titel: "Windpark",
    slugs: [],
    orte: [],
    any_of: [],
    not: [],
    begruendung: "",
    rueckfrage: "",
    satz: "",
    ...over,
  };
}

describe("dienstKonfiguriert", () => {
  it("akzeptiert http und https", () => {
    expect(dienstKonfiguriert("http://127.0.0.1:5055")).toBe(true);
    expect(dienstKonfiguriert("https://abo.run.app")).toBe(true);
  });
  it("lehnt leer, undefined und Nicht-URLs ab", () => {
    expect(dienstKonfiguriert("")).toBe(false);
    expect(dienstKonfiguriert("   ")).toBe(false);
    expect(dienstKonfiguriert(undefined)).toBe(false);
    expect(dienstKonfiguriert(null)).toBe(false);
    expect(dienstKonfiguriert("abo.run.app")).toBe(false);
  });
});

describe("basisUrl", () => {
  it("schneidet abschliessende Schraegstriche ab", () => {
    expect(basisUrl("https://abo.run.app/")).toBe("https://abo.run.app");
    expect(basisUrl("  https://abo.run.app//  ")).toBe("https://abo.run.app");
    expect(basisUrl("http://127.0.0.1:5055")).toBe("http://127.0.0.1:5055");
  });
});

describe("normalisiereRegel", () => {
  it("fuellt fehlende Felder mit sicheren Defaults", () => {
    const r = normalisiereRegel(undefined);
    expect(r).toEqual({
      titel: "",
      slugs: [],
      orte: [],
      any_of: [],
      not: [],
      begruendung: "",
      rueckfrage: "",
      satz: "",
    });
  });
  it("uebernimmt gelieferte Felder und wirft leere Gruppen weg", () => {
    const r = normalisiereRegel({
      titel: "Windpark",
      slugs: ["bad-musterquell"],
      orte: ["Glane"],
      any_of: [["Windpark", "Windenergie"], [], ["Bebauungsplan"]],
      not: ["Solarpark"],
      begruendung: "weil",
      rueckfrage: "Meinst du auch Solar?",
      satz: "Windpark in Bad Musterquell",
    });
    expect(r.any_of).toEqual([["Windpark", "Windenergie"], ["Bebauungsplan"]]);
    expect(r.slugs).toEqual(["bad-musterquell"]);
    expect(r.not).toEqual(["Solarpark"]);
  });
  it("haelt eine flache Begriffsliste aus (Gruppe ohne Verschachtelung)", () => {
    expect(normalisiereRegel({ any_of: ["Windpark"] }).any_of).toEqual([["Windpark"]]);
  });
});

describe("normalisiereTreffer", () => {
  it("normalisiert Konfidenz und fehlende Strings", () => {
    const t = normalisiereTreffer({ id: "a", betreff: "B", konfidenz: 0.8 });
    expect(t.id).toBe("a");
    expect(t.betreff).toBe("B");
    expect(t.gremium).toBe("");
    expect(t.konfidenz).toBe(0.8);
  });
  it("setzt Konfidenz auf null, wenn sie fehlt oder Unsinn ist", () => {
    expect(normalisiereTreffer({}).konfidenz).toBeNull();
    expect(normalisiereTreffer({ konfidenz: "hoch" }).konfidenz).toBeNull();
  });

  it("gibt Alt-Treffern leere Zusatzfelder statt undefined", () => {
    const t = normalisiereTreffer({ id: "a", betreff: "B", fundstelle: "x" });
    expect(t.titel).toBe("");
    expect(t.doktyp_label).toBe("");
    expect(t.vorlagenart).toBe("");
    expect(t.sitzungsdatum).toBe("");
    expect(t.fundstelle_geprueft).toBeNull();
    expect(t.inhalt).toBeNull();
  });

  it("übernimmt die neuen Felder", () => {
    const t = normalisiereTreffer({
      titel: "Protokoll: Rat der Stadt, 03.08.2026",
      doktyp_label: "Protokoll",
      vorlagenart: "Beschlussvorlage",
      sitzungsdatum: "2026-08-03",
      fundstelle_geprueft: false,
      inhalt: {
        version: 2,
        stellen: [{ top: "TOP 4", zusammenfassung: "Freibad wird saniert.", zitat: "Die Sanierung" }],
      },
    });
    expect(t.titel).toBe("Protokoll: Rat der Stadt, 03.08.2026");
    expect(t.doktyp_label).toBe("Protokoll");
    expect(t.vorlagenart).toBe("Beschlussvorlage");
    expect(t.sitzungsdatum).toBe("2026-08-03");
    expect(t.fundstelle_geprueft).toBe(false);
    expect(t.inhalt).toEqual({
      version: 2,
      stellen: [{ top: "TOP 4", zusammenfassung: "Freibad wird saniert.", zitat: "Die Sanierung" }],
    });
  });

  it("nimmt fundstelle_geprueft nur als echten Wahrheitswert", () => {
    expect(normalisiereTreffer({ fundstelle_geprueft: true }).fundstelle_geprueft).toBe(true);
    expect(normalisiereTreffer({ fundstelle_geprueft: "false" }).fundstelle_geprueft).toBeNull();
  });

  it("entzitiert die Fundstelle, auch im Altbestand", () => {
    expect(normalisiereTreffer({ fundstelle: "„„Punkt Ö 9. Sanierung““" }).fundstelle).toBe(
      "Punkt Ö 9. Sanierung",
    );
  });

  it("filtert kaputte Stellen aus dem Inhalt und entzitiert deren Zitate", () => {
    const t = normalisiereTreffer({
      inhalt: {
        version: 1,
        stellen: [
          null,
          "Unsinn",
          { top: "", zusammenfassung: "", zitat: "" },
          { zusammenfassung: "Nur Zusammenfassung." },
          { top: 7, zusammenfassung: "Mit Zitat.", zitat: "„Wörtlich“" },
        ],
      },
    });
    expect(t.inhalt?.stellen).toEqual([
      { top: "", zusammenfassung: "Nur Zusammenfassung.", zitat: "" },
      { top: "7", zusammenfassung: "Mit Zitat.", zitat: "Wörtlich" },
    ]);
  });

  it("macht aus einem Inhalt ohne Stellenliste null", () => {
    expect(normalisiereTreffer({ inhalt: null }).inhalt).toBeNull();
    expect(normalisiereTreffer({ inhalt: "kaputt" }).inhalt).toBeNull();
    expect(normalisiereTreffer({ inhalt: { version: 1 } }).inhalt).toBeNull();
  });
});

describe("normalisiereEntwurf", () => {
  it("liefert leere Listen und Nullzaehler bei Muellantwort", () => {
    const d = normalisiereEntwurf(null);
    expect(d.vorschau).toEqual([]);
    expect(d.knapp_daneben).toEqual([]);
    expect(d.kandidaten).toBe(0);
    expect(d.dauer_ms).toBe(0);
  });
  it("uebernimmt Zaehler und Trefferlisten", () => {
    const d = normalisiereEntwurf({
      regel: { titel: "X" },
      vorschau: [{ id: "1" }],
      knapp_daneben: [{ id: "2" }, { id: "3" }],
      kandidaten: 120,
      gefiltert: 30,
      geprueft: 12,
      dauer_ms: 64000,
    });
    expect(d.regel.titel).toBe("X");
    expect(d.vorschau).toHaveLength(1);
    expect(d.knapp_daneben).toHaveLength(2);
    expect(d.geprueft).toBe(12);
  });
});

describe("normalisiereAbo / normalisiereAbos", () => {
  it("faellt fuer den Titel auf die Regel zurueck", () => {
    const a = normalisiereAbo({ id: "x", regel: { titel: "Windpark" } });
    expect(a.titel).toBe("Windpark");
  });
  it("liest das Anlagedatum aus `erstellt` und ersatzweise aus `erstellt_am`", () => {
    expect(normalisiereAbo({ id: "x", erstellt: "2026-08-06T09:00:00Z" }).erstellt).toBe(
      "2026-08-06T09:00:00Z"
    );
    expect(normalisiereAbo({ id: "x", erstellt_am: "2026-08-05" }).erstellt).toBe("2026-08-05");
  });
  it("gilt als aktiv, solange aktiv nicht ausdruecklich false ist", () => {
    expect(normalisiereAbo({ id: "x" }).aktiv).toBe(true);
    expect(normalisiereAbo({ id: "x", aktiv: true }).aktiv).toBe(true);
    expect(normalisiereAbo({ id: "x", aktiv: false }).aktiv).toBe(false);
  });
  it("uebernimmt einen am Abo persistierten Rueckblick", () => {
    const a = normalisiereAbo({
      id: "x",
      rueckblick: { status: "fertig", geprueft: 3, treffer: [{ id: "1" }] },
    });
    expect(a.rueckblick?.geprueft).toBe(3);
    expect(normalisiereAbo({ id: "x" }).rueckblick).toBeNull();
  });
  it("nutzt einen Platzhalter, wenn nirgends ein Titel steht", () => {
    expect(normalisiereAbo({ id: "x" }).titel).toBe("Ohne Titel");
  });
  it("liest die Liste aus {abos:[…]} und wirft Eintraege ohne id weg", () => {
    const liste = normalisiereAbos({ abos: [{ id: "a" }, { titel: "kein id" }, { id: "b" }] });
    expect(liste.map((a) => a.id)).toEqual(["a", "b"]);
  });
  it("akzeptiert auch ein blankes Array", () => {
    expect(normalisiereAbos([{ id: "a" }])).toHaveLength(1);
  });
  it("liefert bei Muell eine leere Liste", () => {
    expect(normalisiereAbos(null)).toEqual([]);
  });
  it("merkt sich, ob ein Abo ein kuratiertes Beispiel ist", () => {
    // Die Abo-Seite zeigt Beispiel-Abos samt fertigem Rueckblick. Sie sind
    // gemeinsame Daten: der Dienst laesst sie nicht loeschen und rechnet ihren
    // Rueckblick nie neu. Ohne diese Flagge im Client bietet die Oberflaeche
    // Knoepfe an, die nur in einer 403-Meldung enden koennen.
    expect(normalisiereAbo({ id: "x", beispiel: true }).beispiel).toBe(true);
    expect(normalisiereAbo({ id: "x" }).beispiel).toBe(false);
  });
  it("behält den Typ eines Gremien- und eines Sitzungs-Abos samt Daten", () => {
    // Vorher wurde jeder unbekannte Typ zum Thema: ein Gremien-Abo stünde
    // dann als Thema ohne Regel in „Meine Themen".
    const g = normalisiereAbo({
      id: "g1",
      typ: "gremium",
      gremium: { slug: "melle", stadt: "Melle", name: "Bau- und Umweltausschuss" },
    });
    expect(g.typ).toBe("gremium");
    expect(g.gremien?.gremium.name).toBe("Bau- und Umweltausschuss");
    expect(g.titel).toBe("Bau- und Umweltausschuss");
    const s = normalisiereAbo({
      id: "s1",
      typ: "sitzung",
      gremium: { slug: "bramsche", name: "Rat der Stadt Bramsche" },
      sitzung: { id: "bramsche:4711", sitzungsdatum: "2026-10-22" },
    });
    expect(s.typ).toBe("sitzung");
    expect(s.gremien?.sitzung?.id).toBe("bramsche:4711");
    expect(normalisiereAbo({ id: "t1" }).gremien).toBeNull();
  });
});

describe("teileAbos", () => {
  const beispiel = { id: "b", beispiel: true, titel: "Windraeder" };
  const eigenes = { id: "e", titel: "Freibad" };

  it("trennt die Kuratierte Beispiele von den eigenen Abos", () => {
    // Sie stehen in zwei Abschnitten mit verschiedener Ueberschrift: die
    // Beispiele zeigen, was das Werkzeug leistet, die eigenen gehoeren dem
    // Besucher. In einer gemeinsamen Liste waere beides nicht zu unterscheiden.
    const geteilt = teileAbos(normalisiereAbos({ abos: [beispiel, eigenes] }));
    expect(geteilt.beispiele.map((a) => a.id)).toEqual(["b"]);
    expect(geteilt.eigene.map((a) => a.id)).toEqual(["e"]);
  });

  it("laesst beide Seiten leer sein, ohne zu kippen", () => {
    expect(teileAbos([])).toEqual({ beispiele: [], eigene: [] });
  });
});

describe("rueckblickZusammenfassung", () => {
  it("nennt Treffer, gepruefte Dokumente und den Zeitraum", () => {
    // Der Satz steht am eingeklappten Beispiel und muss allein schon den Nutzen
    // zeigen: so viele Dokumente waeren per Mail gekommen.
    const rb = normalisiereRueckblick({ tage: 90, geprueft: 60, treffer: [{ id: "1" }] });
    expect(rueckblickZusammenfassung(rb)).toBe(
      "1 passendes Dokument in 90 Tagen, aus 60 geprüften"
    );
  });

  it("beugt bei mehreren Treffern richtig", () => {
    const rb = normalisiereRueckblick({ tage: 90, geprueft: 56, treffer: [{ id: "1" }, { id: "2" }] });
    expect(rueckblickZusammenfassung(rb)).toBe(
      "2 passende Dokumente in 90 Tagen, aus 56 geprüften"
    );
  });

  it("sagt bei null Treffern klar, dass nichts kam", () => {
    const rb = normalisiereRueckblick({ tage: 90, geprueft: 12, treffer: [] });
    expect(rueckblickZusammenfassung(rb)).toBe(
      "kein passendes Dokument in 90 Tagen, aus 12 geprüften"
    );
  });

  it("faellt auf 90 Tage zurueck, wenn der Dienst den Zeitraum nicht mitschickt", () => {
    const rb = normalisiereRueckblick({ geprueft: 3, treffer: [{ id: "1" }] });
    expect(rueckblickZusammenfassung(rb)).toContain("in 90 Tagen");
  });
});

describe("normalisiereRueckblick", () => {
  it("packt die verschachtelte Antwort aus", () => {
    const r = normalisiereRueckblick({
      rueckblick: {
        status: "fertig",
        tage: 90,
        kandidaten: 41,
        geprueft: 9,
        treffer: [{ id: "1" }],
        stand: "2026-08-06T09:00:00Z",
      },
    });
    expect(r.status).toBe("fertig");
    expect(r.tage).toBe(90);
    expect(r.kandidaten).toBe(41);
    expect(r.geprueft).toBe(9);
    expect(r.treffer).toHaveLength(1);
    expect(r.stand).toBe("2026-08-06T09:00:00Z");
  });
  it("kommt auch mit einer flachen Antwort klar", () => {
    expect(normalisiereRueckblick({ status: "leer", geprueft: 0 }).status).toBe("leer");
  });
});

describe("RHYTHMEN", () => {
  it("bietet nur täglich und wöchentlich an", () => {
    // „sofort" ist seit 2026-08-11 weg: der Zustell-Lauf geht einmal am Tag,
    // ein Versprechen „sofort" wäre keins gewesen.
    expect(RHYTHMEN.map((r) => r.wert)).toEqual(["taeglich", "woechentlich"]);
  });
});

describe("rhythmusLabel", () => {
  it("uebersetzt die beiden vom Dienst akzeptierten Werte", () => {
    expect(rhythmusLabel("taeglich")).toBe("Täglich");
    expect(rhythmusLabel("woechentlich")).toBe("Wöchentlich");
  });
  it("zeigt das abgeschaffte sofort als täglich", () => {
    // Alt-Abos tragen den Wert weiter; der Dienst behandelt sie täglich
    // (abo_zustellung.normiere_rhythmus). Die Liste soll dasselbe sagen.
    expect(rhythmusLabel("sofort")).toBe("Täglich");
  });
  it("gibt unbekannte Werte roh zurueck", () => {
    expect(rhythmusLabel("stuendlich")).toBe("stuendlich");
    expect(rhythmusLabel("")).toBe("unbekannt");
  });
});

describe("slugLabel", () => {
  it("macht aus einem Slug einen lesbaren Namen", () => {
    expect(slugLabel("bad-musterquell")).toBe("Bad Musterquell");
    expect(slugLabel("georgsmarienhuette")).toBe("Georgsmarienhuette");
    expect(slugLabel("sg_lindental")).toBe("Sg Lindental");
  });
  it("kommt mit leerem Slug klar", () => {
    expect(slugLabel("")).toBe("");
  });
});

describe("portalLabel", () => {
  it("nimmt den Klarnamen aus der Tabelle", () => {
    const namen = { badmusterquell: "Bad Musterquell", musterstadt: "Musterstadt" };
    expect(portalLabel("badmusterquell", namen)).toBe("Bad Musterquell");
    expect(portalLabel("musterstadt", namen)).toBe("Musterstadt");
  });
  it("faellt ohne Tabelleneintrag auf den verschoenerten Slug zurueck", () => {
    expect(portalLabel("bad-musterquell", {})).toBe("Bad Musterquell");
    expect(portalLabel("badmusterquell", { badmusterquell: "  " })).toBe("Badmusterquell");
    expect(portalLabel("melle")).toBe("Melle");
  });
});

describe("begriffLabel", () => {
  it("markiert jeden Suchbegriff als Wortstamm", () => {
    // Die Regel sucht mit Wortstaemmen; "modernis" ist kein abgeschnittenes
    // Wort, sondern der Sinn der Sache. Ohne Marke liest es sich als Fehler.
    expect(begriffLabel("modernis")).toBe("modernis…");
    expect(begriffLabel("bürgerinitiativ")).toBe("bürgerinitiativ…");
    expect(begriffLabel(" bremer brück ")).toBe("bremer brück…");
  });
  it("haengt die Marke nicht doppelt an und vertraegt Leeres", () => {
    expect(begriffLabel("sanier…")).toBe("sanier…");
    expect(begriffLabel("")).toBe("");
  });
});

describe("chipGruppen", () => {
  it("erhaelt die Gruppierung (UND zwischen Gruppen, ODER innerhalb)", () => {
    const g = chipGruppen(regel({ any_of: [["Windpark", "Windenergie"], ["Glane"]] }));
    expect(g).toEqual([
      { schluessel: "g0", begriffe: ["Windpark", "Windenergie"] },
      { schluessel: "g1", begriffe: ["Glane"] },
    ]);
  });
  it("entfernt Dubletten unabhaengig von Gross-/Kleinschreibung und trimmt", () => {
    const g = chipGruppen(regel({ any_of: [[" Windpark ", "windpark", "Windrad"]] }));
    expect(g[0].begriffe).toEqual(["Windpark", "Windrad"]);
  });
  it("wirft leere Gruppen weg und vertraegt null", () => {
    expect(chipGruppen(regel({ any_of: [["  "], ["A"]] }))).toEqual([
      { schluessel: "g1", begriffe: ["A"] },
    ]);
    expect(chipGruppen(null)).toEqual([]);
  });
});

describe("regelKurzfassung", () => {
  it("meldet eine Regel ohne Begriffe", () => {
    expect(regelKurzfassung(regel())).toBe("Diese Regel hat noch keine Suchbegriffe.");
  });
  it("zaehlt Gruppen, Orte und Ausschluesse im Dativ", () => {
    const text = regelKurzfassung(
      regel({ any_of: [["A"], ["B"]], orte: ["Glane"], not: ["Solar", "Biogas"] })
    );
    expect(text).toBe(
      "Gesucht wird mit 2 Begriffsgruppen, die alle zutreffen müssen, einem Ortsbezug und 2 Ausschlüssen."
    );
  });
  it("formuliert den einfachsten Fall sauber", () => {
    expect(regelKurzfassung(regel({ any_of: [["A"]] }))).toBe(
      "Gesucht wird mit einer Begriffsgruppe."
    );
  });
  it("enthaelt keinen Em-Dash", () => {
    expect(regelKurzfassung(regel({ any_of: [["A"]] }))).not.toContain("—");
  });
});

describe("aufzaehlung", () => {
  it("verbindet das letzte Glied mit und", () => {
    expect(aufzaehlung([])).toBe("");
    expect(aufzaehlung(["a"])).toBe("a");
    expect(aufzaehlung(["a", "b"])).toBe("a und b");
    expect(aufzaehlung(["a", "b", "c"])).toBe("a, b und c");
  });
});


describe("abosPfad", () => {
  it("haengt die Adresse als email-Parameter an", () => {
    expect(abosPfad("a.muster@redaktion.example")).toBe("/abos?email=a.muster%40redaktion.example");
  });
  it("trimmt und kodiert Sonderzeichen", () => {
    expect(abosPfad("  a+b@redaktion.example ")).toBe("/abos?email=a%2Bb%40redaktion.example");
  });
  it("fragt auch ohne Adresse, dann kommen die Beispiel-Abos", () => {
    // Ohne Adresse liefert der Dienst die Beispiel-Abos, an denen ein neuer
    // Besucher sieht, was das Werkzeug kann. Fremde Abos gibt er nicht heraus.
    expect(abosPfad("")).toBe("/abos");
    expect(abosPfad("   ")).toBe("/abos");
    expect(abosPfad("redaktion.example")).toBe("/abos");
  });
});

describe("leereListeText", () => {
  it("bleibt ruhig, solange keine Adresse bekannt ist", () => {
    expect(leereListeText("")).toBe("Sobald du ein Thema abonniert hast, erscheint es hier.");
    expect(leereListeText("kaputt")).toContain("Sobald du ein Thema abonniert hast");
  });
  it("nennt die Adresse, wenn sie bekannt ist", () => {
    expect(leereListeText(" a.muster@redaktion.example ")).toBe(
      "Für a.muster@redaktion.example ist derzeit kein Thema abonniert."
    );
  });
  it("verwendet keinen Em-Dash", () => {
    expect(leereListeText("")).not.toContain("—");
    expect(leereListeText("a@b.de")).not.toContain("—");
  });
});

describe("konfidenzLabel", () => {
  it("rechnet 0..1 in Prozent um", () => {
    expect(konfidenzLabel(0.82)).toBe("82 % Konfidenz");
    expect(konfidenzLabel(1)).toBe("100 % Konfidenz");
  });
  it("nimmt Werte ueber 1 als Prozent", () => {
    expect(konfidenzLabel(73)).toBe("73 % Konfidenz");
  });
  it("deckelt Ausreisser und liefert bei null nichts", () => {
    expect(konfidenzLabel(140)).toBe("100 % Konfidenz");
    expect(konfidenzLabel(-3)).toBe("0 % Konfidenz");
    expect(konfidenzLabel(null)).toBe("");
  });
});

describe("sekundenText", () => {
  it("zeigt Sekunden unter einer Minute", () => {
    expect(sekundenText(0)).toBe("0 s");
    expect(sekundenText(42)).toBe("42 s");
    expect(sekundenText(59)).toBe("59 s");
  });
  it("wechselt ab einer Minute auf mm:ss", () => {
    expect(sekundenText(60)).toBe("1:00 min");
    expect(sekundenText(67)).toBe("1:07 min");
    expect(sekundenText(125)).toBe("2:05 min");
  });
  it("faengt negative Werte ab", () => {
    expect(sekundenText(-5)).toBe("0 s");
  });
});

describe("laufHinweis", () => {
  it("beschreibt den Entwurf abhaengig von der Wartezeit", () => {
    const a = laufHinweis("entwurf", 2);
    const b = laufHinweis("entwurf", 15);
    const c = laufHinweis("entwurf", 40);
    const d = laufHinweis("entwurf", 80);
    expect(new Set([a, b, c, d]).size).toBe(4);
    expect(a).toContain("Suchregel");
  });
  it("hat eigene Texte fuer Abo, Rueckblick und Testmail", () => {
    expect(laufHinweis("abo", 1)).toContain("Abo");
    expect(laufHinweis("testmail", 1)).toContain("Beispielmail");
    expect(laufHinweis("rueckblick", 1)).toContain("90 Tage");
    expect(laufHinweis("rueckblick", 50)).toContain("geprüft");
  });
  it("verwendet keinen Em-Dash", () => {
    for (const s of [0, 10, 30, 70]) {
      expect(laufHinweis("entwurf", s)).not.toContain("—");
      expect(laufHinweis("rueckblick", s)).not.toContain("—");
    }
  });
});

describe("istGesperrt / emailPlausibel / abonnierenMoeglich", () => {
  it("sperrt, sobald irgendetwas laeuft", () => {
    expect(istGesperrt(null)).toBe(false);
    expect(istGesperrt({ aktion: "entwurf" })).toBe(true);
    expect(istGesperrt({ aktion: "testmail", id: "x" })).toBe(true);
  });
  it("prueft E-Mails grob", () => {
    expect(emailPlausibel("a.muster@redaktion.example")).toBe(true);
    expect(emailPlausibel("  a.muster@redaktion.example  ")).toBe(true);
    expect(emailPlausibel("redaktion.example")).toBe(false);
    expect(emailPlausibel("a@b")).toBe(false);
    expect(emailPlausibel("")).toBe(false);
  });
  it("erlaubt Abonnieren nur mit Regel, gueltiger Mail und ohne laufenden Aufruf", () => {
    const r = regel({ any_of: [["Windpark"]] });
    expect(abonnierenMoeglich({ regel: r, email: "a@b.de", laufend: null })).toBe(true);
    expect(abonnierenMoeglich({ regel: null, email: "a@b.de", laufend: null })).toBe(false);
    expect(abonnierenMoeglich({ regel: r, email: "kaputt", laufend: null })).toBe(false);
    expect(abonnierenMoeglich({ regel: r, email: "a@b.de", laufend: { aktion: "abo" } })).toBe(false);
  });
});

describe("fehlerText", () => {
  it("erklaert das Tageskontingent bei 429", () => {
    const t = fehlerText(429, {}, "Vorschau fehlgeschlagen.");
    expect(t).toContain("Tageskontingent");
    expect(t).not.toContain("429");
  });
  it("bevorzugt bei 429 trotzdem die Nachricht des Dienstes", () => {
    expect(fehlerText(429, { fehler: "Nur 20 Läufe pro Tag." }, "x")).toBe("Nur 20 Läufe pro Tag.");
  });
  it("nimmt sonst das fehler-Feld des Dienstes", () => {
    expect(fehlerText(400, { fehler: "Satz zu kurz." }, "Fallback")).toBe("Satz zu kurz.");
  });
  it("faellt auf den Fallback samt Status zurueck", () => {
    expect(fehlerText(500, {}, "Vorschau fehlgeschlagen.")).toBe(
      "Vorschau fehlgeschlagen. (HTTP 500)"
    );
    expect(fehlerText(502, null, "Kaputt.")).toBe("Kaputt. (HTTP 502)");
    expect(fehlerText(500, { fehler: "   " }, "Kaputt.")).toBe("Kaputt. (HTTP 500)");
  });
});

describe("netzFehlerText", () => {
  it("haengt den Erreichbarkeits-Hinweis an", () => {
    const t = netzFehlerText("Vorschau fehlgeschlagen.");
    expect(t.startsWith("Vorschau fehlgeschlagen.")).toBe(true);
    expect(t).toContain("nicht erreichbar");
    expect(t).not.toContain("—");
  });
});

describe("parseJsonSicher", () => {
  it("liefert das geparste Objekt", () => {
    expect(parseJsonSicher('{"fehler":"x"}')).toEqual({ fehler: "x" });
  });
  it("liefert null bei leerem oder kaputtem Body", () => {
    expect(parseJsonSicher("")).toBeNull();
    expect(parseJsonSicher("   ")).toBeNull();
    expect(parseJsonSicher("<html>502</html>")).toBeNull();
  });
});

describe("AboFehler", () => {
  it("traegt Meldung, Status und Body", () => {
    const e = new AboFehler("Satz zu kurz.", 400, { fehler: "Satz zu kurz." });
    expect(e).toBeInstanceOf(Error);
    expect(e.name).toBe("AboFehler");
    expect(e.message).toBe("Satz zu kurz.");
    expect(e.status).toBe(400);
    expect(e.body).toEqual({ fehler: "Satz zu kurz." });
  });
});

// --- Zuordnung eines Abo-Treffers zu einem Dokument ------------------------
//
// Die Heute-Ansicht markiert Einträge, die zu einem abonnierten Thema gehören.
// Bis hierher lief das über einen Titel-Abgleich — unscharf, weil zwei
// Kommunen denselben Betreff führen können („Bebauungsplan Nr. 12"). Der Dienst
// liefert die Dokument-Id längst mit; sie ist für Vorlagen exakt die Id aus
// explorer.json.
describe("trefferDokumentId", () => {
  it("gibt bei einer Vorlage die Explorer-Id zurück", () => {
    expect(trefferDokumentId({ id: "fuerstenau:1" })).toBe("fuerstenau:1");
  });

  it("schneidet bei Sitzungsdokumenten den Doktyp-Zusatz ab", () => {
    // Der Dienst kennzeichnet WELCHES Dokument einer Sitzung getroffen hat
    // (`<sitzungs-id>#<doktyp>`); für die Zuordnung zählt die Sitzung.
    expect(trefferDokumentId({ id: "melle:4711#protokoll" })).toBe("melle:4711");
  });

  it("liefert bei fehlender Id nichts — statt eines Leerstring-Treffers", () => {
    // normalisiereTreffer macht aus einem fehlenden Feld "". Würde das als Id
    // durchgehen, markierte jeder Eintrag ohne Id sich gegenseitig.
    expect(trefferDokumentId({ id: "" })).toBeNull();
  });
});

describe("normalisiereAbo: teilen und Gebiet (Paket C4)", () => {
  it("hält ein Abo ohne die Felder für privat und ungefiltert", () => {
    // Alt-Abos wurden ohne Sichtbarkeitsfrage angelegt. Sie nachträglich für
    // die ganze Redaktion zu öffnen wäre ein Vertrauensbruch.
    const a = normalisiereAbo({ id: "a1", titel: "Alt" });
    expect(a.geteilt).toBe(false);
    expect(a.gebiet).toBeNull();
  });

  it("liest beide Felder", () => {
    const a = normalisiereAbo({
      id: "a1", titel: "Neu", geteilt: true, gebiet: ["Melle", "gemeinde:Probehain"],
    });
    expect(a.geteilt).toBe(true);
    expect(a.gebiet).toEqual(["Melle", "gemeinde:Probehain"]);
  });

  it("unterscheidet 'alles abgewählt' von 'nie gewählt'", () => {
    expect(normalisiereAbo({ id: "a1", gebiet: [] }).gebiet).toEqual([]);
    expect(normalisiereAbo({ id: "a1", gebiet: null }).gebiet).toBeNull();
  });

  it("wirft Müll im Gebiet weg", () => {
    expect(normalisiereAbo({ id: "a1", gebiet: [1, "", "Melle"] }).gebiet).toEqual(["Melle"]);
  });
});
