import { describe, expect, it } from "vitest";
import {
  type HeuteSpalte,
  SPALTE_STANDARD,
  blendeAus,
  blendeEin,
  brueckenStil,
  entferneBruecke,
  gleicheSpalteAb,
  geraeteSpeicher,
  HEUTE_SPALTE_KEY,
  heuteSpalteScript,
  istStandard,
  kurzzeile,
  kurzzeileTeile,
  kurzDatum,
  naechsterKopf,
  oeffne,
  speichernVorKonto,
  offenerKasten,
  liesLokaleSpalte,
  ansageNachSchritt,
  spiegleSpalte,
  normalisiereSpalte,
  stelle,
  verschiebe,
} from "./heute-spalte";

const spalte = (reihenfolge: string, ausgeblendet = ""): HeuteSpalte =>
  normalisiereSpalte({ reihenfolge: reihenfolge.split(" "), ausgeblendet: ausgeblendet.split(" ") });

describe("normalisiereSpalte: im Zweifel zeigen", () => {
  it("macht aus Fehlendem und Müll den Standard", () => {
    expect(normalisiereSpalte(null)).toEqual(SPALTE_STANDARD);
    expect(normalisiereSpalte(undefined)).toEqual(SPALTE_STANDARD);
    expect(normalisiereSpalte("themen")).toEqual(SPALTE_STANDARD);
    expect(SPALTE_STANDARD).toEqual({
      reihenfolge: ["themen", "personen", "sitzungen"],
      ausgeblendet: [],
    });
  });

  it("übernimmt eine gültige Wahl", () => {
    expect(
      normalisiereSpalte({ reihenfolge: ["sitzungen", "themen", "personen"], ausgeblendet: ["personen"] })
    ).toEqual({ reihenfolge: ["sitzungen", "themen", "personen"], ausgeblendet: ["personen"] });
  });

  it("lässt unbekannte und doppelte Kästen fallen", () => {
    expect(
      normalisiereSpalte({
        reihenfolge: ["sitzungen", "wetter", "sitzungen", "themen", "personen"],
        ausgeblendet: ["wetter", "personen", "personen"],
      })
    ).toEqual({ reihenfolge: ["sitzungen", "themen", "personen"], ausgeblendet: ["personen"] });
  });

  it("setzt einen fehlenden Kasten sichtbar an seinen Standardplatz", () => {
    // Ein Profil von vor einem neuen Kasten: der neue erscheint, nie versteckt.
    expect(normalisiereSpalte({ reihenfolge: ["sitzungen", "themen"], ausgeblendet: [] })).toEqual({
      reihenfolge: ["sitzungen", "personen", "themen"],
      ausgeblendet: [],
    });
    expect(normalisiereSpalte({ reihenfolge: [], ausgeblendet: [] })).toEqual(SPALTE_STANDARD);
  });

  it("ein nur als ausgeblendet geführter Kasten bekommt trotzdem seinen Platz", () => {
    expect(normalisiereSpalte({ reihenfolge: ["themen", "sitzungen"], ausgeblendet: ["personen"] })).toEqual({
      reihenfolge: ["themen", "personen", "sitzungen"],
      ausgeblendet: ["personen"],
    });
  });

  it("erlaubt, alle Kästen auszublenden", () => {
    const alle = { reihenfolge: ["themen", "personen", "sitzungen"], ausgeblendet: ["themen", "personen", "sitzungen"] };
    expect(normalisiereSpalte(alle)).toEqual(alle);
  });
});

describe("verschiebe: ein Schritt unter den sichtbaren Kästen", () => {
  it("tauscht mit dem Nachbarn", () => {
    expect(verschiebe(SPALTE_STANDARD, "sitzungen", "hoch").reihenfolge).toEqual(["themen", "sitzungen", "personen"]);
    expect(verschiebe(SPALTE_STANDARD, "themen", "runter").reihenfolge).toEqual(["personen", "themen", "sitzungen"]);
  });

  it("überspringt einen ausgeblendeten Kasten, der seinen Platz behält", () => {
    // Personen ist ausgeblendet; Sitzungen rückt an Themen vorbei nach oben.
    expect(verschiebe(spalte("themen personen sitzungen", "personen"), "sitzungen", "hoch")).toEqual(
      spalte("sitzungen personen themen", "personen")
    );
  });

  it("am Rand und bei einem ausgeblendeten Kasten passiert nichts", () => {
    expect(verschiebe(SPALTE_STANDARD, "themen", "hoch")).toBe(SPALTE_STANDARD);
    expect(verschiebe(SPALTE_STANDARD, "sitzungen", "runter")).toBe(SPALTE_STANDARD);
    const aus = spalte("themen personen sitzungen", "personen");
    expect(verschiebe(aus, "personen", "hoch")).toBe(aus);
  });
});

describe("Aus- und Einblenden", () => {
  it("Einblenden bringt den Kasten an seinen alten Platz", () => {
    const umsortiert = spalte("sitzungen themen personen");
    const weg = blendeAus(umsortiert, "themen");
    expect(weg).toEqual(spalte("sitzungen themen personen", "themen"));
    expect(blendeEin(weg, "themen")).toEqual(umsortiert);
  });

  it("doppelt ausblenden und sichtbares einblenden ändern nichts", () => {
    const weg = blendeAus(SPALTE_STANDARD, "personen");
    expect(blendeAus(weg, "personen")).toBe(weg);
    expect(blendeEin(SPALTE_STANDARD, "themen")).toBe(SPALTE_STANDARD);
  });
});

describe("istStandard", () => {
  it("nur die Standardreihenfolge ohne Ausgeblendetes", () => {
    expect(istStandard(SPALTE_STANDARD)).toBe(true);
    expect(istStandard(spalte("themen personen sitzungen"))).toBe(true);
    expect(istStandard(spalte("personen themen sitzungen"))).toBe(false);
    expect(istStandard(blendeAus(SPALTE_STANDARD, "sitzungen"))).toBe(false);
    expect(istStandard(blendeEin(blendeAus(SPALTE_STANDARD, "sitzungen"), "sitzungen"))).toBe(true);
  });
});

describe("stelle: „Stelle 1 von 3“ unter den sichtbaren", () => {
  it("zählt nur Sichtbares", () => {
    expect(stelle(SPALTE_STANDARD, "personen")).toEqual({ nr: 2, von: 3 });
    const aus = spalte("themen personen sitzungen", "personen");
    expect(stelle(aus, "sitzungen")).toEqual({ nr: 2, von: 2 });
    expect(stelle(aus, "personen")).toBeNull();
  });
});

describe("gleicheSpalteAb: Konto gegen Gerät (wie die Ansicht)", () => {
  const konto = spalte("sitzungen themen personen");
  const geraet = spalte("personen themen sitzungen", "themen");
  it("in dieser Sitzung schon geändert: die Sitzungswahl bleibt", () => {
    expect(gleicheSpalteAb(konto, geraet, true)).toEqual({ wirksam: geraet, hochladen: false });
  });
  it("das Konto gewinnt gegen den Gerätespiegel", () => {
    expect(gleicheSpalteAb(konto, geraet, false)).toEqual({ wirksam: konto, hochladen: false });
  });
  it("leeres Konto übernimmt die Gerätewahl und lädt sie hoch", () => {
    expect(gleicheSpalteAb(null, geraet, false)).toEqual({ wirksam: geraet, hochladen: true });
  });
  it("beide leer: nichts", () => {
    expect(gleicheSpalteAb(null, null, false)).toEqual({ wirksam: null, hochladen: false });
  });
  it("nur aufgeklappt: das Konto bleibt, nur der offene Kasten kommt vom Gerät", () => {
    // Ein Kopf-Klick vor der Kontoantwort darf eine Umsortierung von einem
    // anderen Gerät nicht mit dem alten Spiegel überschreiben.
    const aufgeklappt = oeffne(geraet, "sitzungen");
    expect(gleicheSpalteAb(konto, aufgeklappt, false, true)).toEqual({
      wirksam: { ...konto, offen: "sitzungen" },
      hochladen: true,
    });
    expect(gleicheSpalteAb(konto, aufgeklappt, true, true).wirksam).toBe(aufgeklappt);
    expect(gleicheSpalteAb(null, aufgeklappt, false, true)).toEqual({ wirksam: aufgeklappt, hochladen: true });
  });
});

/** Ein Speicher wie localStorage, optional gesperrt. */
function speicher(start: Record<string, string> = {}, gesperrt = false) {
  const daten = { ...start };
  return {
    daten,
    getItem(k: string) {
      if (gesperrt) throw new Error("SecurityError");
      return daten[k] ?? null;
    },
    setItem(k: string, v: string) {
      if (gesperrt) throw new Error("SecurityError");
      daten[k] = v;
    },
    removeItem(k: string) {
      delete daten[k];
    },
  };
}

describe("Gerätespiegel", () => {
  it("liest zurück, was er geschrieben hat", () => {
    const sp = speicher();
    const s = spalte("sitzungen themen personen", "personen");
    spiegleSpalte(sp, s);
    expect(liesLokaleSpalte(sp)).toEqual(s);
  });
  it("fehlend, kaputt oder gesperrt heißt „nie gewählt“", () => {
    expect(liesLokaleSpalte(speicher())).toBeNull();
    expect(liesLokaleSpalte(speicher({ [HEUTE_SPALTE_KEY]: "{kaputt" }))).toBeNull();
    expect(liesLokaleSpalte(speicher({}, true))).toBeNull();
    expect(() => spiegleSpalte(speicher({}, true), SPALTE_STANDARD)).not.toThrow();
  });
});

/** Führt das Head-Script aus wie der Browser beim Parsen (s. heute-kopf.test). */
function fuehreAus(gespeichert: Record<string, string>, gesperrt = false) {
  const props: Record<string, string> = {};
  const document = {
    documentElement: {
      style: { setProperty: (n: string, v: string) => void (props[n] = v) },
      setAttribute: () => undefined,
    },
  };
  new Function("localStorage", "document", heuteSpalteScript())(speicher(gespeichert, gesperrt), document);
  return props;
}

function fuehreAusMitAttribut(gespeichert: Record<string, string>) {
  const props: Record<string, string> = {};
  let offen: string | null = null;
  const document = {
    documentElement: {
      style: { setProperty: (n: string, v: string) => void (props[n] = v) },
      setAttribute: (n: string, v: string) => void (n === "data-hs-offen" && (offen = v)),
    },
  };
  new Function("localStorage", "document", heuteSpalteScript())(speicher(gespeichert), document);
  return { props, offen };
}

describe("heuteSpalteScript: die Spalte steht vor dem ersten Paint richtig", () => {
  it("setzt Platz und Ausblendung für eine angepasste Spalte", () => {
    const s = spalte("sitzungen personen themen", "personen");
    const props = fuehreAus({ [HEUTE_SPALTE_KEY]: JSON.stringify(s) });
    expect(props).toEqual({
      "--hs-sitzungen-platz": "1",
      "--hs-themen-platz": "2",
      "--hs-personen-anzeige": "none",
    });
  });

  it("die Brücke am Kasten liest genau diese Variablen", () => {
    expect(brueckenStil("themen").order).toBe("var(--hs-themen-platz, 0)");
    expect(brueckenStil("personen").display).toBe("var(--hs-personen-anzeige, flex)");
  });

  it("setzt den offenen Kasten als Attribut, auch bei Standardreihenfolge", () => {
    expect(fuehreAusMitAttribut({ [HEUTE_SPALTE_KEY]: JSON.stringify(SPALTE_STANDARD) })).toEqual({
      props: {},
      offen: "themen",
    });
    const s = { ...spalte("sitzungen personen themen", "personen"), offen: "personen" };
    expect(fuehreAusMitAttribut({ [HEUTE_SPALTE_KEY]: JSON.stringify(s) }).offen).toBe("sitzungen");
    const o = { ...SPALTE_STANDARD, offen: "sitzungen" };
    expect(fuehreAusMitAttribut({ [HEUTE_SPALTE_KEY]: JSON.stringify(o) }).offen).toBe("sitzungen");
    const alleWeg = spalte("themen personen sitzungen", "themen personen sitzungen");
    expect(fuehreAusMitAttribut({ [HEUTE_SPALTE_KEY]: JSON.stringify(alleWeg) }).offen).toBeNull();
    expect(fuehreAusMitAttribut({}).offen).toBeNull();
  });

  it("Standard, Müll, Unbekanntes und gesperrter Speicher setzen keine Variable", () => {
    expect(fuehreAus({ [HEUTE_SPALTE_KEY]: JSON.stringify(SPALTE_STANDARD) })).toEqual({});
    expect(fuehreAus({ [HEUTE_SPALTE_KEY]: "{kaputt" })).toEqual({});
    expect(
      fuehreAus({ [HEUTE_SPALTE_KEY]: JSON.stringify({ reihenfolge: ["wetter", "themen"], ausgeblendet: [] }) })
    ).toEqual({});
    expect(fuehreAus({})).toEqual({});
    expect(fuehreAus({ [HEUTE_SPALTE_KEY]: JSON.stringify(blendeAus(SPALTE_STANDARD, "themen")) }, true)).toEqual({});
  });

  it("entferneBruecke räumt jede Variable wieder ab", () => {
    const s = spalte("sitzungen personen themen", "personen");
    const props = fuehreAus({ [HEUTE_SPALTE_KEY]: JSON.stringify(s) });
    let attribut: string | null = "sitzungen";
    entferneBruecke({
      style: { removeProperty: (n: string) => void delete props[n] },
      removeAttribute: (n: string) => void (n === "data-hs-offen" && (attribut = null)),
    });
    expect(props).toEqual({});
    expect(attribut).toBeNull();
  });
});

describe("kurzzeile: was im zusammengeklappten Kasten steckt", () => {
  it("Themen zählen Themen und Treffer", () => {
    expect(kurzzeile({ id: "themen", zustand: "gefuellt", anzahl: 3, zahl: 6 })).toBe("3 Themen · 6 Treffer");
    expect(kurzzeile({ id: "themen", zustand: "gefuellt", anzahl: 1, zahl: 1 })).toBe("1 Thema · 1 Treffer");
    expect(kurzzeile({ id: "themen", zustand: "gefuellt", anzahl: 2, zahl: 0 })).toBe("2 Themen");
    expect(kurzzeile({ id: "themen", zustand: "leer", anzahl: 0, zahl: 0 })).toBe("Noch kein Thema");
  });
  it("Personen zählen Personen und neue Meldungen", () => {
    expect(kurzzeile({ id: "personen", zustand: "gefuellt", anzahl: 4, zahl: 2 })).toBe("4 Personen · 2 neue Meldungen");
    expect(kurzzeile({ id: "personen", zustand: "gefuellt", anzahl: 1, zahl: 1 })).toBe("1 Person · 1 neue Meldung");
    expect(kurzzeile({ id: "personen", zustand: "leer", anzahl: 0, zahl: 0 })).toBe("Noch niemand beobachtet");
  });
  it("Sitzungen zählen Termine und die mit Unterlagen", () => {
    expect(kurzzeile({ id: "sitzungen", zustand: "gefuellt", anzahl: 12, zahl: 3 })).toBe("12 Sitzungen · 3 mit Unterlagen");
    expect(kurzzeile({ id: "sitzungen", zustand: "gefuellt", anzahl: 1, zahl: 0 })).toBe("1 Sitzung");
    expect(kurzzeile({ id: "sitzungen", zustand: "leer", anzahl: 0, zahl: 0 })).toBe("Kein Termin angekündigt");
  });
  it("beim Laden keine Zahl, die noch nicht feststeht", () => {
    expect(kurzzeile({ id: "personen", zustand: "laedt", anzahl: 0, zahl: 0 })).toBe("Wird geladen …");
  });
});

describe("ansageNachSchritt", () => {
  it("nennt den neuen Platz", () => {
    expect(ansageNachSchritt("Deine Themen", { nr: 1, von: 3 })).toBe("Deine Themen steht jetzt ganz oben.");
    expect(ansageNachSchritt("Deine Themen", { nr: 3, von: 3 })).toBe("Deine Themen steht jetzt ganz unten.");
    expect(ansageNachSchritt("Deine Themen", { nr: 2, von: 3 })).toBe("Deine Themen steht jetzt an Stelle 2 von 3.");
  });
});

describe("geraeteSpeicher", () => {
  it("ein gesperrter Speicher, dessen Zugriff schon wirft, heißt null statt Absturz", () => {
    // Safari mit gesperrten Website-Daten wirft bereits beim Lesen von
    // `window.localStorage`, nicht erst bei getItem.
    const gesperrt = {
      get localStorage(): Storage {
        throw new Error("SecurityError");
      },
    };
    expect(geraeteSpeicher(gesperrt)).toBeNull();
    expect(liesLokaleSpalte(geraeteSpeicher(gesperrt))).toBeNull();
  });
  it("sonst der Speicher selbst", () => {
    const sp = speicher();
    expect(geraeteSpeicher({ localStorage: sp as unknown as Storage })).toBe(sp);
    expect(geraeteSpeicher(undefined)).toBeNull();
  });
});

describe("offen: welcher Kasten im Akkordeon aufgeklappt ist", () => {
  it("normalisiereSpalte übernimmt einen bekannten Kasten, auch einen ausgeblendeten", () => {
    expect(normalisiereSpalte({ reihenfolge: ["themen"], ausgeblendet: [], offen: "sitzungen" }).offen).toBe("sitzungen");
    expect(normalisiereSpalte({ reihenfolge: [], ausgeblendet: ["personen"], offen: "personen" }).offen).toBe("personen");
    expect(normalisiereSpalte({ reihenfolge: [], ausgeblendet: [], offen: "wetter" }).offen).toBeUndefined();
    expect(normalisiereSpalte({ reihenfolge: [], ausgeblendet: [] })).not.toHaveProperty("offen");
  });

  it("offenerKasten: der gemerkte, sonst der erste sichtbare, sonst keiner", () => {
    expect(offenerKasten(SPALTE_STANDARD)).toBe("themen");
    expect(offenerKasten(spalte("sitzungen themen personen"))).toBe("sitzungen");
    expect(offenerKasten({ ...spalte("themen personen sitzungen"), offen: "personen" })).toBe("personen");
    expect(offenerKasten({ ...spalte("themen personen sitzungen", "personen"), offen: "personen" })).toBe("themen");
    expect(offenerKasten(spalte("themen personen sitzungen", "themen personen sitzungen"))).toBeNull();
  });

  it("oeffne merkt den Kasten; schon offen oder ausgeblendet ändert nichts", () => {
    expect(oeffne(SPALTE_STANDARD, "sitzungen").offen).toBe("sitzungen");
    expect(oeffne(SPALTE_STANDARD, "themen")).toBe(SPALTE_STANDARD);
    const aus = blendeAus(SPALTE_STANDARD, "personen");
    expect(oeffne(aus, "personen")).toBe(aus);
  });

  it("Verschieben, Aus- und Einblenden behalten den offenen Kasten", () => {
    const s = oeffne(SPALTE_STANDARD, "sitzungen");
    expect(verschiebe(s, "themen", "runter").offen).toBe("sitzungen");
    expect(blendeAus(s, "themen").offen).toBe("sitzungen");
    expect(blendeEin(blendeAus(s, "themen"), "themen").offen).toBe("sitzungen");
  });

  it("istStandard fragt nur nach Reihenfolge und Ausblendung", () => {
    expect(istStandard(oeffne(SPALTE_STANDARD, "personen"))).toBe(true);
  });
});

describe("naechsterKopf: Pfeiltasten im Akkordeon (APG Accordion)", () => {
  const ids = ["themen", "personen", "sitzungen"] as const;
  it("hoch und runter laufen im Kreis, Pos1 und Ende springen an den Rand", () => {
    expect(naechsterKopf([...ids], "themen", "ArrowDown")).toBe("personen");
    expect(naechsterKopf([...ids], "sitzungen", "ArrowDown")).toBe("themen");
    expect(naechsterKopf([...ids], "themen", "ArrowUp")).toBe("sitzungen");
    expect(naechsterKopf([...ids], "personen", "Home")).toBe("themen");
    expect(naechsterKopf([...ids], "personen", "End")).toBe("sitzungen");
  });
  it("andere Tasten und unbekannte Kästen: nichts", () => {
    expect(naechsterKopf([...ids], "themen", "Enter")).toBeNull();
    expect(naechsterKopf(["themen"], "sitzungen", "ArrowDown")).toBeNull();
  });
});

describe("kurzzeileTeile: die Kopfzeile mit der Zahl des Neuen als Pille", () => {
  it("Themen und Personen tragen ihre Zahl einzeln", () => {
    expect(kurzzeileTeile({ id: "themen", zustand: "gefuellt", anzahl: 3, zahl: 6 })).toEqual({
      vor: "3 Themen · ",
      neu: 6,
      nach: " Treffer",
    });
    expect(kurzzeileTeile({ id: "personen", zustand: "gefuellt", anzahl: 6, zahl: 1 })).toEqual({
      vor: "6 Personen · ",
      neu: 1,
      nach: " neue Meldung",
    });
  });
  it("ohne Neues bleibt der Satz ohne Pille", () => {
    expect(kurzzeileTeile({ id: "themen", zustand: "gefuellt", anzahl: 2, zahl: 0 })).toEqual({
      vor: "2 Themen",
      neu: null,
      nach: "",
    });
    expect(kurzzeileTeile({ id: "personen", zustand: "laedt", anzahl: 0, zahl: 0 }).vor).toBe("Wird geladen …");
  });
  it("Sitzungen nennen den nächsten Termin, wenn er feststeht", () => {
    expect(
      kurzzeileTeile({ id: "sitzungen", zustand: "gefuellt", anzahl: 51, zahl: 25, naechste: "Di 14. Okt" })
    ).toEqual({ vor: "51 Sitzungen · nächste Di 14. Okt", neu: null, nach: "" });
    expect(kurzzeileTeile({ id: "sitzungen", zustand: "gefuellt", anzahl: 12, zahl: 3 }).vor).toBe(
      "12 Sitzungen · 3 mit Unterlagen"
    );
  });
});

describe("kurzDatum: der nächste Termin in der Kopfzeile", () => {
  it("Wochentag, Tag und Monat, unabhängig von der Zeitzone", () => {
    expect(kurzDatum("2026-10-14")).toBe("Mi 14. Okt");
    expect(kurzDatum("2026-03-01")).toBe("So 1. Mär");
  });
  it("Unlesbares ergibt nichts statt eines falschen Tags", () => {
    expect(kurzDatum("")).toBeUndefined();
    expect(kurzDatum("bald")).toBeUndefined();
  });
});

describe("speichernVorKonto: was vor der Kontoantwort schon hochgeht", () => {
  it("bloßes Aufklappen wartet auf das Konto, eine Umstellung nicht", () => {
    // Sonst schickte der Sammel-PUT den alten Gerätespiegel samt Reihenfolge
    // und überschriebe eine Umsortierung von einem anderen Gerät.
    expect(speichernVorKonto("offen")).toBe(false);
    expect(speichernVorKonto("hoch")).toBe(true);
    expect(speichernVorKonto("aus")).toBe(true);
  });
});
