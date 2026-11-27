import { describe, expect, it } from "vitest";
import type { EinfacherSpeicher } from "./besuch";
import {
  besuchSatzTeile,
  neuInLetztenTagen,
  feedAuswahl,
  auswahlWirkt,
  istUngelesen,
  neuSeitBesuch,
  gesehenNachBesuch,
  nochUngelesen,
  leseGelesen,
  leseLetztenBesuch,
  merkeBesuch,
  merkeGelesen,
  leseGesehen,
  merkeGesehen,
  standFuerAufruf,
  gebietsHinweisWeg,
  merkeGebietsHinweisWeg,
  GEBIET_HINWEIS_KEY,
  gebietsFrageWeg,
  merkeGebietsFrageWeg,
  GEBIET_FRAGE_KEY,
  leseUngelesen,
  merkeUngelesen,
  UNGELESEN_KEY,
  leseRuhigOffen,
  merkeRuhigOffen,
  ruhigStandardOffen,
  leseMeldungenGelesen,
  merkeMeldungenGelesen,
  MELDUNGEN_GELESEN_KEY,
  leseGesehenenStand,
  merkeGesehenenStand,
} from "./besuch";

function speicher(inhalt: Record<string, string> = {}): EinfacherSpeicher {
  const daten = { ...inhalt };
  return {
    getItem: (k) => daten[k] ?? null,
    setItem: (k, v) => {
      daten[k] = v;
    },
    removeItem: (k) => {
      delete daten[k];
    },
  };
}

describe("letzter Besuch", () => {
  it("gibt beim allerersten Besuch nichts zurück", () => {
    expect(leseLetztenBesuch(speicher())).toBeNull();
  });

  it("merkt sich einen Besuch und liest ihn wieder", () => {
    const s = speicher();
    merkeBesuch(s, "2026-08-06T17:42:00.000Z");
    expect(leseLetztenBesuch(s)).toBe("2026-08-06T17:42:00.000Z");
  });
});

// „Heute" ist ISR: der gezeigte Stand kann älter sein als der Besuch. Der Satz
// „Dein letzter Besuch war …" nennt die echte Uhrzeit, die Ungelesen-Regel
// rechnet ab dem Stand, den der Besuch tatsächlich gesehen hat.
describe("gesehener Stand", () => {
  it("fällt auf den letzten Besuch zurück, solange noch kein Stand gemerkt ist", () => {
    const s = speicher();
    merkeBesuch(s, "2026-09-23T07:00:00.000Z");
    expect(leseGesehenenStand(s)).toBe("2026-09-23T07:00:00.000Z");
  });

  it("führt den Stand getrennt vom Besuch", () => {
    const s = speicher();
    merkeBesuch(s, "2026-09-24T06:00:00.000Z");
    merkeGesehenenStand(s, "2026-09-23T17:00:00.000Z");
    expect(leseLetztenBesuch(s)).toBe("2026-09-24T06:00:00.000Z");
    expect(leseGesehenenStand(s)).toBe("2026-09-23T17:00:00.000Z");
  });

  it("gibt beim allerersten Besuch nichts zurück", () => {
    expect(leseGesehenenStand(speicher())).toBeNull();
  });
});

// --- Ungelesen-Zustand -----------------------------------------------------

describe("istUngelesen", () => {
  it("hält beim allerersten Besuch nichts für ungelesen", () => {
    // Sonst leuchtete beim ersten Aufruf das gesamte 12-Monats-Archiv rot.
    expect(istUngelesen({ id: "a", datum: "2026-08-06" }, null, new Set())).toBe(false);
  });

  it("markiert, was seit dem letzten Besuch dazugekommen ist", () => {
    const seit = "2026-08-05T17:42:00.000Z";
    expect(istUngelesen({ id: "a", datum: "2026-08-06" }, seit, new Set())).toBe(true);
    expect(istUngelesen({ id: "b", datum: "2026-08-04" }, seit, new Set())).toBe(false);
  });

  it("zählt den Besuchstag selbst noch mit", () => {
    // Die Pipeline liefert nur ein Freigabe-DATUM, keine Uhrzeit. Wer morgens
    // um 9 nachsieht und mittags wiederkommt, hat sonst NIE etwas Neues: die
    // Dokumente von heute wären weder „nach" dem Besuch noch abgehakt. Der
    // Besuchstag zählt deshalb mit; wegklicken kann man sie trotzdem.
    const seit = "2026-08-06T09:00:00.000Z";
    expect(istUngelesen({ id: "a", datum: "2026-08-06" }, seit, new Set())).toBe(true);
    expect(istUngelesen({ id: "a", datum: "2026-08-06" }, seit, new Set(["a"]))).toBe(false);
  });

  it("respektiert ein von Hand gesetztes Gelesen-Häkchen", () => {
    const seit = "2026-08-05T17:42:00.000Z";
    expect(istUngelesen({ id: "a", datum: "2026-08-06" }, seit, new Set(["a"]))).toBe(false);
  });
});

describe("neuSeitBesuch", () => {
  const feed = [
    { id: "neu", datum: "2026-08-06" },
    { id: "abgehakt", datum: "2026-08-06" },
    { id: "alt", datum: "2026-08-04" },
  ];
  const leer = new Set<string>();

  it("zeigt, was noch nie angezeigt wurde, egal welches Datum daran steht", () => {
    // Seit 2026-09-29 heißt neu „noch nicht gesehen", nicht „auf den Besuchstag
    // oder später datiert". Ein heute eingetroffenes Protokoll, das auf eine
    // Sitzung vor drei Wochen datiert ist, fiel sonst durch; eines mit
    // Zukunftsdatum blieb für immer stehen.
    const neu = neuSeitBesuch(feed, {
      gesehen: new Set(["neu", "abgehakt"]),
      gesehenBis: "2026-08-05T17:42:00.000Z",
      gelesen: leer,
      ungelesen: leer,
    });
    expect(neu.map((e) => e.id)).toEqual(["alt"]);
  });

  it("behält ein ausdrücklich zurückgeholtes, schon gesehenes Dokument", () => {
    const neu = neuSeitBesuch(feed, {
      gesehen: new Set(["neu", "abgehakt", "alt"]),
      gesehenBis: null,
      gelesen: leer,
      ungelesen: new Set(["alt"]),
    });
    expect(neu.map((e) => e.id)).toEqual(["alt"]);
  });

  describe("ohne gemerkten Gesehen-Stand (Übergang)", () => {
    it("fällt auf die Datumsregel zurück", () => {
      const neu = neuSeitBesuch(feed, {
        gesehen: null,
        gesehenBis: "2026-08-05T17:42:00.000Z",
        gelesen: new Set(["abgehakt"]),
        ungelesen: leer,
      });
      expect(neu.map((e) => e.id)).toEqual(["neu"]);
    });

    it("zeigt beim allerersten Besuch alles statt einer leeren Seite", () => {
      // Ohne Bezugspunkt ist nichts „neu" (istUngelesen). Eine leere Startseite
      // sähe aber aus wie ein kaputter Ratsmonitor; dann stehen die neuesten
      // Dokumente da, ohne Ungelesen-Punkt.
      const neu = neuSeitBesuch(feed, {
        gesehen: null,
        gesehenBis: null,
        gelesen: leer,
        ungelesen: leer,
      });
      expect(neu.map((e) => e.id)).toEqual(["neu", "abgehakt", "alt"]);
    });
  });
});

describe("nochUngelesen", () => {
  it("wertet eine angezeigte Karte nur nach Häkchen, nicht nach ihrem Datum", () => {
    // Auf Heute steht nur Ungesehenes; ein altes Datum heißt dort nicht
    // „schon gelesen" (ein spät eingetroffenes Protokoll wäre sonst grau).
    const leer = new Set<string>();
    expect(nochUngelesen("a", leer, leer)).toBe(true);
    expect(nochUngelesen("a", new Set(["a"]), leer)).toBe(false);
    expect(nochUngelesen("a", new Set(["a"]), new Set(["a"]))).toBe(true);
  });
});

describe("gesehenNachBesuch", () => {
  const leer = new Set<string>();
  const feed = [
    { id: "gezeigt", datum: "2026-08-06" },
    { id: "ueberlauf", datum: "2026-08-06" },
    { id: "ausserhalb", datum: "2026-08-06" },
    { id: "alt", datum: "2026-08-01" },
  ];
  const gezeigt = [{ id: "gezeigt" }];

  it("merkt nur, was angezeigt wurde", () => {
    // Angezeigt heißt gesehen, und nur das. Der Überlauf über die 40er-Grenze
    // und Neues außerhalb des eigenen Gebiets stand nie auf dem Bildschirm;
    // es erscheint, sobald es an die Reihe kommt bzw. das Gebiet es einschließt.
    const danach = gesehenNachBesuch({
      vorher: new Set(["frueher"]),
      stand: { gesehenBis: "2026-08-05T17:42:00.000Z", gelesen: leer, ungelesen: leer },
      alle: feed,
      gezeigt,
    });
    expect([...danach].sort()).toEqual(["frueher", "gezeigt"]);
  });

  it("nimmt beim allerersten Besuch den ganzen Feed als Ausgangsstand", () => {
    // Beim ersten Besuch stehen nur die neuesten 40 da, der Rest ist nicht
    // neu, sondern Bestand. Blieb er „ungesehen", käme er in den folgenden
    // Besuchen als Flut von Altbestand.
    const danach = gesehenNachBesuch({
      vorher: null,
      stand: { gesehenBis: null, gelesen: leer, ungelesen: leer },
      alle: feed,
      gezeigt,
    });
    expect([...danach].sort()).toEqual(["alt", "ausserhalb", "gezeigt", "ueberlauf"]);
  });

  it("nimmt beim Übergang von der Datumsregel nur den Altbestand dazu", () => {
    // Browser von vor der Umstellung: was nach der alten Regel schon gelesen
    // war, ist Bestand; was nach ihr neu war, bleibt ungesehen, bis es
    // angezeigt wird.
    const danach = gesehenNachBesuch({
      vorher: null,
      stand: { gesehenBis: "2026-08-05T17:42:00.000Z", gelesen: leer, ungelesen: leer },
      alle: feed,
      gezeigt,
    });
    expect([...danach].sort()).toEqual(["alt", "gezeigt"]);
  });
});

describe("besuchSatz", () => {
  // Der Satz als Fließtext: dieselben Teile, nur ohne Klickziele.
  const besuchSatz = (e: Omit<Parameters<typeof besuchSatzTeile>[0], "wocheNeu">) =>
    besuchSatzTeile({ ...e, wocheNeu: null }).map((t) => t.text).join("");
  const jetzt = new Date("2026-08-07T10:04:00+02:00");

  it("nennt den Vortag als „gestern“ mit Uhrzeit", () => {
    expect(
      besuchSatz({
        letzterBesuchIso: "2026-08-06T17:42:00+02:00",
        jetzt,
        neu: 14,
        zuThemen: 3,
      })
    ).toBe(
      "Dein letzter Besuch war gestern um 17:42 Uhr. Seitdem sind 14 Dokumente eingegangen, 3 davon zu deinen Themen."
    );
  });

  it("lässt den Themen-Zusatz weg, wenn nichts zu den Themen dabei ist", () => {
    expect(
      besuchSatz({
        letzterBesuchIso: "2026-08-06T17:42:00+02:00",
        jetzt,
        neu: 2,
        zuThemen: 0,
      })
    ).toBe("Dein letzter Besuch war gestern um 17:42 Uhr. Seitdem sind 2 Dokumente eingegangen.");
  });

  it("bleibt im Singular bei genau einem Dokument", () => {
    expect(
      besuchSatz({
        letzterBesuchIso: "2026-08-07T08:00:00+02:00",
        jetzt,
        neu: 1,
        zuThemen: 0,
      })
    ).toBe("Dein letzter Besuch war heute um 08:00 Uhr. Seitdem ist 1 Dokument eingegangen.");
  });

  it("begrüßt beim ersten Besuch, statt eine leere Zeitangabe zu zeigen", () => {
    expect(besuchSatz({ letzterBesuchIso: null, jetzt, neu: 0, zuThemen: 0 })).toBe(
      "Willkommen beim Ratsmonitor."
    );
  });

  it("nennt weiter zurückliegende Besuche mit Datum", () => {
    expect(
      besuchSatz({
        letzterBesuchIso: "2026-07-30T09:15:00+02:00",
        jetzt,
        neu: 61,
        zuThemen: 4,
      })
    ).toBe(
      "Dein letzter Besuch war am 30.07.2026 um 09:15 Uhr. Seitdem sind 61 Dokumente eingegangen, 4 davon zu deinen Themen."
    );
  });
});

describe("besuchSatzTeile", () => {
  const jetzt = new Date("2026-08-07T10:04:00+02:00");

  it("macht die Menge und den Themen-Zusatz zu klickbaren Teilen", () => {
    expect(
      besuchSatzTeile({
        letzterBesuchIso: "2026-08-06T17:42:00+02:00",
        jetzt,
        neu: 14,
        zuThemen: 3,
        wocheNeu: null,
      })
    ).toEqual([
      { text: "Dein letzter Besuch war gestern um 17:42 Uhr. Seitdem " },
      { text: "sind 14 Dokumente eingegangen", ziel: "neu" },
      { text: ", " },
      { text: "3 davon zu deinen Themen", ziel: "themen" },
      { text: "." },
    ]);
  });

  it("lässt ein Nichts nicht anklicken", () => {
    const teile = besuchSatzTeile({
      letzterBesuchIso: "2026-08-07T08:00:00+02:00",
      jetzt,
      neu: 0,
      zuThemen: 0,
      wocheNeu: null,
    });
    expect(teile.some((t) => t.ziel)).toBe(false);
    expect(teile.map((t) => t.text).join("")).toBe(
      "Dein letzter Besuch war heute um 08:00 Uhr. Seitdem sind 0 Dokumente eingegangen."
    );
  });
  it("nennt bei leerem Gebiet keine Zahl: dort ist nichts zu zählen, nicht nichts eingegangen", () => {
    expect(
      besuchSatzTeile({
        letzterBesuchIso: "2026-08-06T17:42:00+02:00",
        jetzt,
        neu: 0,
        zuThemen: 0,
        wocheNeu: null,
        gebietLeer: true,
      })
    ).toEqual([{ text: "Dein letzter Besuch war gestern um 17:42 Uhr." }]);
  });

  describe("beim ersten Besuch", () => {
    const erst = (wocheNeu: number | null) =>
      besuchSatzTeile({ letzterBesuchIso: null, jetzt, neu: 0, zuThemen: 0, wocheNeu });

    it("nennt statt eines Versprechens, was die letzten 7 Tage gebracht haben, klickbar", () => {
      expect(erst(23)).toEqual([
        { text: "Willkommen beim Ratsmonitor. Neu in den letzten 7 Tagen in deinem Gebiet: " },
        { text: "23 Dokumente", ziel: "woche" },
        { text: "." },
      ]);
    });

    it("bleibt im Singular bei genau einem Dokument", () => {
      expect(erst(1)[1]).toEqual({ text: "1 Dokument", ziel: "woche" });
    });

    it("sagt ehrlich, wenn die Woche leer war, ohne Knopf", () => {
      expect(erst(0)).toEqual([
        {
          text: "Willkommen beim Ratsmonitor. In den letzten 7 Tagen ist in deinem Gebiet kein Dokument eingegangen.",
        },
      ]);
    });

    it("schweigt über die Zahl, wenn sie sich nicht sicher sagen lässt", () => {
      expect(erst(null)).toEqual([{ text: "Willkommen beim Ratsmonitor." }]);
    });
  });
});

// --- Abgehakte Einträge ----------------------------------------------------

describe("Gelesen-Häkchen", () => {
  it("überlebt einen Neuladen", () => {
    const s = speicher();
    merkeGelesen(s, new Set(["a", "b"]));
    expect([...leseGelesen(s)].sort()).toEqual(["a", "b"]);
  });

  it("liefert bei kaputtem Speicherinhalt eine leere Menge statt zu werfen", () => {
    expect(leseGelesen(speicher({ "ratsmonitor-gelesen": "{kein json" })).size).toBe(0);
  });

  it("lässt die Liste nicht unbegrenzt wachsen", () => {
    // Sonst sammelt der Browser über Jahre jede je angesehene Dokument-Id an.
    const s = speicher();
    merkeGelesen(s, new Set(Array.from({ length: 3000 }, (_, i) => `id-${i}`)));
    expect(leseGelesen(s).size).toBeLessThanOrEqual(2000);
  });
});

describe("Gesehen-Stand", () => {
  it("überlebt einen Neuladen und hält die Gebiete auseinander", () => {
    // Je Gebiet ein eigener Stand: wer zum ersten Mal nach Schleswig-Holstein
    // wechselt, hat dort noch nichts gesehen (Ausgangsstand statt Flut).
    const s = speicher();
    merkeGesehen(s, "osnabrueck", new Set(["a", "b"]));
    expect([...(leseGesehen(s, "osnabrueck") ?? [])].sort()).toEqual(["a", "b"]);
    expect(leseGesehen(s, "sh")).toBeNull();
  });

  it("gilt bei kaputtem Speicherinhalt als nie gemerkt", () => {
    expect(leseGesehen(speicher({ "ratsmonitor-gesehen": "{kein json" }), "osnabrueck")).toBeNull();
  });

  it("behält je Gebiet nur die jüngsten Einträge", () => {
    const s = speicher();
    merkeGesehen(s, "osnabrueck", new Set(Array.from({ length: 3000 }, (_, i) => `id-${i}`)));
    const gemerkt = leseGesehen(s, "osnabrueck") ?? new Set();
    expect(gemerkt.size).toBeLessThanOrEqual(2000);
    expect(gemerkt.has("id-2999")).toBe(true);
  });
});

describe("standFuerAufruf", () => {
  it("friert den Stand für den ganzen Besuch ein, auch über „Zurück\" hinweg", () => {
    // Titel anklicken, lesen, mit „Zurück" auf Heute: das ist derselbe Besuch.
    // Hätte der Rückweg den frisch geschriebenen Gesehen-Stand gelesen, wäre
    // alles eben Angezeigte „gesehen" und der Feed leer.
    const s = speicher({ "ratsmonitor-letzter-besuch": "2026-09-27T08:00:00.000Z" });
    const erster = standFuerAufruf(s, new Date("2026-09-29T09:00:00Z"), ["osnabrueck"]);
    merkeGesehen(s, "osnabrueck", new Set(["a", "b"]));
    merkeBesuch(s, "2026-09-29T09:00:00.000Z");

    const zurueck = standFuerAufruf(s, new Date("2026-09-29T09:20:00Z"), ["osnabrueck"]);
    expect(zurueck.gesehen.osnabrueck).toBeNull();
    expect(zurueck.letzterBesuch).toBe("2026-09-27T08:00:00.000Z");
    expect(zurueck.letzterBesuch).toBe(erster.letzterBesuch);
  });

  it("beginnt nach zwei Stunden einen neuen Besuch", () => {
    const s = speicher();
    standFuerAufruf(s, new Date("2026-09-29T09:00:00Z"), ["osnabrueck"]);
    merkeGesehen(s, "osnabrueck", new Set(["a"]));
    const spaeter = standFuerAufruf(s, new Date("2026-09-29T11:01:00Z"), ["osnabrueck"]);
    expect([...(spaeter.gesehen.osnabrueck ?? [])]).toEqual(["a"]);
  });
});

describe("Gebiets-Hinweis", () => {
  it("meldet ohne Speicher, dass der Hinweis noch steht", () => {
    expect(gebietsHinweisWeg(null)).toBe(false);
  });

  it("merkt sich das Wegklicken", () => {
    const s = speicher();
    expect(gebietsHinweisWeg(s)).toBe(false);
    merkeGebietsHinweisWeg(s);
    expect(gebietsHinweisWeg(s)).toBe(true);
  });

  it("wertet einen fremden Wert als noch stehend", () => {
    const s = speicher();
    s.setItem(GEBIET_HINWEIS_KEY, "vielleicht");
    expect(gebietsHinweisWeg(s)).toBe(false);
  });

  it("verträgt einen werfenden Speicher", () => {
    const kaputt: EinfacherSpeicher = {
      getItem() {
        throw new Error("nope");
      },
      setItem() {
        throw new Error("nope");
      },
      removeItem() {
        throw new Error("nope");
      },
    };
    expect(gebietsHinweisWeg(kaputt)).toBe(false);
    expect(() => merkeGebietsHinweisWeg(kaputt)).not.toThrow();
  });
});

describe("ausdrücklich ungelesen", () => {
  const e = { id: "a", datum: "2026-08-01" };

  it("gewinnt über den Gelesen-Zustand", () => {
    expect(istUngelesen(e, "2026-08-05", new Set(["a"]), new Set(["a"]))).toBe(true);
  });

  it("gewinnt über ein altes Datum", () => {
    // Der Eintrag liegt vor dem letzten Besuch, gilt also von sich aus als
    // gelesen. Wer ihn ausdrücklich zurückholt, will ihn wiedersehen.
    expect(istUngelesen(e, "2026-08-10", new Set(), new Set(["a"]))).toBe(true);
  });

  it("gewinnt auch beim allerersten Besuch", () => {
    expect(istUngelesen(e, null, new Set(), new Set(["a"]))).toBe(true);
  });

  it("ändert ohne Markierung nichts am bisherigen Verhalten", () => {
    expect(istUngelesen(e, "2026-08-10", new Set(), new Set())).toBe(false);
    expect(istUngelesen(e, "2026-07-01", new Set(), new Set())).toBe(true);
  });

  it("merkt sich die Markierung und liest sie wieder", () => {
    const s = speicher();
    expect(leseUngelesen(s).size).toBe(0);
    merkeUngelesen(s, new Set(["a", "b"]));
    expect([...leseUngelesen(s)].sort()).toEqual(["a", "b"]);
  });

  it("verträgt kaputten Speicherinhalt", () => {
    expect(leseUngelesen(speicher({ [UNGELESEN_KEY]: "{kaputt" })).size).toBe(0);
    expect(leseUngelesen(speicher({ [UNGELESEN_KEY]: '"kein array"' })).size).toBe(0);
    expect(leseUngelesen(null).size).toBe(0);
  });
});

describe("Ruhig-Gruppe auf- oder zugeklappt", () => {
  it("hat ohne gespeicherte Wahl keine Meinung", () => {
    expect(leseRuhigOffen(speicher())).toBeNull();
  });

  it("merkt sich beide Richtungen", () => {
    const s = speicher();
    merkeRuhigOffen(s, false);
    expect(leseRuhigOffen(s)).toBe(false);
    merkeRuhigOffen(s, true);
    expect(leseRuhigOffen(s)).toBe(true);
  });

  it("klappt bis fünf ruhige Personen auf, darüber zu", () => {
    // Fünf Zeilen à 54 px füllen die Spalte gerade noch, ohne die Karte
    // „Anstehende Sitzungen" aus dem Bild zu drücken.
    expect(ruhigStandardOffen(5)).toBe(true);
    expect(ruhigStandardOffen(6)).toBe(false);
  });
});

describe("gelesene Personen-Meldungen", () => {
  it("merkt sich Schlüssel und liest sie zurück", () => {
    const s = speicher();
    merkeMeldungenGelesen(s, ["a1|dokument|melle:VO/1", "a1|stammdaten|2026-08-19"]);
    const gelesen = leseMeldungenGelesen(s);
    expect(gelesen.has("a1|dokument|melle:VO/1")).toBe(true);
    expect(gelesen.size).toBe(2);
  });

  it("legt zu einem bestehenden Stand dazu, statt ihn zu ersetzen", () => {
    // Sonst löschte das Ansehen einer Person die Lesemarken aller anderen.
    const s = speicher();
    merkeMeldungenGelesen(s, ["a1|dokument|x"]);
    merkeMeldungenGelesen(s, ["a2|dokument|y"]);
    expect(leseMeldungenGelesen(s).size).toBe(2);
  });

  it("überlebt kaputten Speicherinhalt", () => {
    expect(leseMeldungenGelesen(speicher({ [MELDUNGEN_GELESEN_KEY]: "{kaputt" })).size).toBe(0);
  });
});

describe("gebietsFrageWeg — die einmalige Frage nach dem Gebiet", () => {
  it("steht, solange niemand sie weggeklickt hat", () => {
    expect(gebietsFrageWeg(speicher())).toBe(false);
    expect(gebietsFrageWeg(null)).toBe(false);
  });

  it("merkt sich das Wegklicken", () => {
    const s = speicher();
    merkeGebietsFrageWeg(s);
    expect(gebietsFrageWeg(s)).toBe(true);
  });

  it("hat einen eigenen Schlüssel neben dem Gebiets-Band", () => {
    // Zwei verschiedene Fragen: „In welchem Gebiet arbeitest du?" und „Du hast
    // noch keine Kommunen gewählt". Auf einem Schlüssel würde das Wegklicken
    // der einen die andere mit verschlucken.
    expect(GEBIET_FRAGE_KEY).not.toBe(GEBIET_HINWEIS_KEY);
    const s = speicher();
    merkeGebietsFrageWeg(s);
    expect(gebietsHinweisWeg(s)).toBe(false);
  });

  it("verträgt einen werfenden Speicher", () => {
    const kaputt: EinfacherSpeicher = {
      getItem: () => {
        throw new Error("nope");
      },
      setItem: () => {
        throw new Error("nope");
      },
    };
    expect(gebietsFrageWeg(kaputt)).toBe(false);
    expect(() => merkeGebietsFrageWeg(kaputt)).not.toThrow();
  });
});

describe("neuInLetztenTagen", () => {
  const e = (id: string, datum: string) => ({ id, datum });
  const feed = [
    e("zukunft", "2026-10-02"),
    e("heute", "2026-09-29"),
    e("rand", "2026-09-23"),
    e("zu-alt", "2026-09-22"),
  ];

  it("behält die letzten 7 Kalendertage einschließlich heute", () => {
    const woche = neuInLetztenTagen(feed, { heuteIso: "2026-09-29", tage: 7, gekappt: false });
    expect(woche?.map((x) => x.id)).toEqual(["heute", "rand"]);
  });

  it("zählt ein Dokument mit Zukunftsdatum nicht als neu eingegangen", () => {
    const woche = neuInLetztenTagen([e("zukunft", "2026-10-02")], {
      heuteIso: "2026-09-29",
      tage: 7,
      gekappt: false,
    });
    expect(woche).toEqual([]);
  });

  it("weiß es nicht, wenn die Kappung mitten in der Woche liegen kann", () => {
    const gekappt = [e("a", "2026-09-29"), e("b", "2026-09-25")];
    expect(neuInLetztenTagen(gekappt, { heuteIso: "2026-09-29", tage: 7, gekappt: true })).toBeNull();
  });

  it("zählt trotz Kappung, wenn der Feed weiter zurückreicht als die Woche", () => {
    const woche = neuInLetztenTagen(feed, { heuteIso: "2026-09-29", tage: 7, gekappt: true });
    expect(woche?.map((x) => x.id)).toEqual(["heute", "rand"]);
  });
});

describe("feedAuswahl", () => {
  const e = (id: string, quellId = id) => ({ id, quellId });
  const basis = [e("a"), e("b", "vorlage-b"), e("c"), e("d")];
  const ohne = { themenIds: new Set<string>(), woche: null, max: 2 };

  it("kappt ohne Auswahl auf die Obergrenze und nennt die Gesamtzahl", () => {
    const r = feedAuswahl(basis, { ...ohne, fokus: null });
    expect(r.sichtbar.map((x) => x.id)).toEqual(["a", "b"]);
    expect(r.gesamt).toBe(4);
  });

  it("zeigt auf „neu“ alle neuen Einträge, ungekappt", () => {
    const r = feedAuswahl(basis, { ...ohne, fokus: "neu" });
    expect(r.sichtbar.map((x) => x.id)).toEqual(["a", "b", "c", "d"]);
  });

  it("zeigt auf „themen“ genau die Treffer der eigenen Themen, erkannt an der Quell-Id", () => {
    const r = feedAuswahl(basis, {
      ...ohne,
      fokus: "themen",
      themenIds: new Set(["vorlage-b", "d"]),
    });
    expect(r.sichtbar.map((x) => x.id)).toEqual(["b", "d"]);
    expect(r.gesamt).toBe(2);
  });

  it("zeigt auf „woche“ genau die Einträge der letzten Tage", () => {
    const r = feedAuswahl(basis, { ...ohne, fokus: "woche", woche: [e("c"), e("a"), e("x")] });
    expect(r.sichtbar.map((x) => x.id)).toEqual(["a", "c"]);
  });

  it("fällt ohne Wochenzahl auf die gewöhnliche Liste zurück, statt leer zu zeigen", () => {
    const r = feedAuswahl(basis, { ...ohne, fokus: "woche" });
    expect(r.sichtbar.map((x) => x.id)).toEqual(["a", "b"]);
  });
});

describe("auswahlWirkt", () => {
  // Ein Knopf im Besuchssatz, der die Liste nicht ändert, ist ein toter Klick
  // (2026-09-29: „sind 3 Dokumente eingegangen“ anklicken, nichts passiert).
  const e = (id: string, quellId = id) => ({ id, quellId });
  const drei = [e("a"), e("b", "vorlage-b"), e("c")];
  const ohne = { themenIds: new Set<string>(), woche: null, max: 40 };

  it("„neu“ wirkt nicht, solange die Liste ohnehin alle neuen zeigt", () => {
    expect(auswahlWirkt(drei, ohne, "neu")).toBe(false);
  });

  it("„neu“ wirkt, wenn die Liste gekappt ist", () => {
    expect(auswahlWirkt(drei, { ...ohne, max: 2 }, "neu")).toBe(true);
  });

  it("„themen“ wirkt, wenn es nur einen Teil zeigt", () => {
    expect(auswahlWirkt(drei, { ...ohne, themenIds: new Set(["vorlage-b"]) }, "themen")).toBe(true);
  });

  it("„themen“ wirkt nicht, wenn alle neuen zu den Themen gehören und nichts gekappt ist", () => {
    expect(
      auswahlWirkt(drei, { ...ohne, themenIds: new Set(["a", "vorlage-b", "c"]) }, "themen")
    ).toBe(false);
  });

  it("„woche“ wirkt nicht, wenn die Woche genau die sichtbare Liste ist", () => {
    expect(auswahlWirkt(drei, { ...ohne, woche: drei }, "woche")).toBe(false);
    expect(auswahlWirkt(drei, { ...ohne, woche: [e("a")] }, "woche")).toBe(true);
  });
});

describe("besuchSatzTeile mit klickbar", () => {
  const jetzt = new Date("2026-08-07T10:04:00+02:00");
  it("lässt eine Menge ohne Wirkung als Text stehen", () => {
    const teile = besuchSatzTeile({
      letzterBesuchIso: "2026-08-07T09:41:00+02:00",
      jetzt,
      neu: 3,
      zuThemen: 1,
      wocheNeu: null,
      klickbar: (ziel) => ziel === "themen",
    });
    expect(teile).toEqual([
      { text: "Dein letzter Besuch war heute um 09:41 Uhr. Seitdem " },
      { text: "sind 3 Dokumente eingegangen" },
      { text: ", " },
      { text: "1 davon zu deinen Themen", ziel: "themen" },
      { text: "." },
    ]);
  });

  it("gilt auch für die Wochenzahl beim ersten Besuch", () => {
    const teile = besuchSatzTeile({
      letzterBesuchIso: null,
      jetzt,
      neu: 0,
      zuThemen: 0,
      wocheNeu: 5,
      klickbar: () => false,
    });
    expect(teile.some((t) => t.ziel)).toBe(false);
  });
});
