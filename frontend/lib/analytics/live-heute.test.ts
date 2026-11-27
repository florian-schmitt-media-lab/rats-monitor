import { describe, it, expect } from "vitest";
import {
  LIVE_DECKEL,
  SEGMENT_DECKEL_MS,
  aggregiereHeute,
  type LiveHeute,
} from "./live-heute";
import type { JournalTag } from "./journal-store";
import type { JournalObjekt, NutzungsEvent } from "./types";

function obj(
  batch: string,
  nutzer: string | null,
  events: NutzungsEvent[],
): JournalObjekt {
  return { v: 1, batch, empfangen: "2026-08-24T09:00:00Z", quelle: "web", nutzer, events };
}

function seite(pfad: string): NutzungsEvent {
  return { art: "seite", zeit: "2026-08-24T09:00:00.000Z", pfad };
}

function dauer(dauerMs: unknown): NutzungsEvent {
  return { art: "dauer", zeit: "2026-08-24T09:00:00.000Z", dauerMs } as NutzungsEvent;
}

function tag(objekte: JournalObjekt[], rest?: Partial<JournalTag>): JournalTag {
  return {
    objekte,
    gefunden: rest?.gefunden ?? objekte.length,
    vollstaendig: rest?.vollstaendig ?? true,
    ...rest,
  } as JournalTag;
}

describe("Konstanten", () => {
  it("deckelt den Live-Nachschlag bei 2.000 Objekten (SPEC §12.2)", () => {
    expect(LIVE_DECKEL).toBe(2000);
  });

  it("deckelt ein Einzelsegment bei 60 Minuten wie der Rollup (SPEC §8.2)", () => {
    expect(SEGMENT_DECKEL_MS).toBe(3_600_000);
  });
});

describe("aggregiereHeute — Grundzählung", () => {
  it("zählt Events und distinct Pseudonyme", () => {
    const ergebnis: LiveHeute = aggregiereHeute(
      tag([
        obj("a", "p1", [seite("/explorer"), seite("/themen")]),
        obj("b", "p2", [seite("/explorer")]),
        obj("c", "p1", [seite("/person/x")]),
      ]),
    );
    expect(ergebnis.events).toBe(4);
    expect(ergebnis.nutzer).toBe(2);
    expect(ergebnis.objekte).toBe(3);
  });

  it("hat auf dem leeren Tag lauter Nullen und keinen Hinweis", () => {
    expect(aggregiereHeute(tag([]))).toEqual({
      nutzer: 0,
      events: 0,
      zeitMs: 0,
      objekte: 0,
      gefunden: 0,
      vollstaendig: true,
      hinweis: null,
      gekappteSegmente: 0,
      ausgeschlossen: 0,
    });
  });

  it("reicht gefunden und vollstaendig unverändert durch", () => {
    const ergebnis = aggregiereHeute(
      tag([obj("a", "p1", [seite("/")])], { gefunden: 17, vollstaendig: true }),
    );
    expect(ergebnis.gefunden).toBe(17);
    expect(ergebnis.vollstaendig).toBe(true);
  });
});

describe("aggregiereHeute — Batch-Dedupe (Regel 1)", () => {
  it("zählt denselben Batch nur einmal", () => {
    // Ein doppelt geliefertes Beacon über die Sekundengrenze erzeugt zwei
    // Objekte mit derselben Batch-Id — sonst zählte jedes Event doppelt.
    const doppelt = obj("gleich", "p1", [seite("/explorer"), dauer(1000)]);
    const ergebnis = aggregiereHeute(tag([doppelt, { ...doppelt }]));
    expect(ergebnis.events).toBe(2);
    expect(ergebnis.zeitMs).toBe(1000);
    expect(ergebnis.objekte).toBe(1);
  });

  it("zählt Objekte ohne Batch-Id einzeln, statt sie wegzuwerfen", () => {
    const ohne = { ...obj("", "p1", [seite("/a")]), batch: undefined } as unknown as JournalObjekt;
    const ergebnis = aggregiereHeute(tag([ohne, { ...ohne }]));
    expect(ergebnis.events).toBe(2);
    expect(ergebnis.objekte).toBe(2);
  });
});

describe("aggregiereHeute — Nutzer (Regel 2)", () => {
  it("zählt null nicht als Nutzer, seine Events aber sehr wohl", () => {
    const ergebnis = aggregiereHeute(
      tag([obj("a", null, [seite("/"), dauer(500)]), obj("b", "p1", [seite("/x")])]),
    );
    expect(ergebnis.nutzer).toBe(1);
    expect(ergebnis.events).toBe(3);
    expect(ergebnis.zeitMs).toBe(500);
  });

  it("zählt ein leeres Pseudonym nicht als Nutzer", () => {
    const ergebnis = aggregiereHeute(tag([obj("a", "", [seite("/")])]));
    expect(ergebnis.nutzer).toBe(0);
    expect(ergebnis.events).toBe(1);
  });
});

describe("aggregiereHeute — Zeit (Regel 3)", () => {
  it("summiert nur Segmente der Art dauer", () => {
    const ergebnis = aggregiereHeute(
      tag([
        obj("a", "p1", [dauer(1000), dauer(2500)]),
        obj("b", "p1", [{ art: "feature", zeit: "z", name: "pdf_opened", dauerMs: 9999 }]),
      ]),
    );
    expect(ergebnis.zeitMs).toBe(3500);
    expect(ergebnis.gekappteSegmente).toBe(0);
  });

  it("kappt ein Einzelsegment auf 60 Minuten und zählt die Kappung", () => {
    const ergebnis = aggregiereHeute(
      tag([obj("a", "p1", [dauer(SEGMENT_DECKEL_MS + 1), dauer(SEGMENT_DECKEL_MS)])]),
    );
    // Nur das ÜBER dem Deckel liegende Segment gilt als gekappt; genau am
    // Deckel ist nichts passiert.
    expect(ergebnis.zeitMs).toBe(2 * SEGMENT_DECKEL_MS);
    expect(ergebnis.gekappteSegmente).toBe(1);
  });

  it("überspringt kaputte Dauern, statt sie auf 0 zu kappen", () => {
    const ergebnis = aggregiereHeute(
      tag([
        obj("a", "p1", [
          dauer(-500),
          dauer(Number.NaN),
          dauer("1000"),
          dauer(undefined),
          dauer(Number.POSITIVE_INFINITY),
          dauer(700),
        ]),
      ]),
    );
    expect(ergebnis.zeitMs).toBe(700);
    expect(ergebnis.gekappteSegmente).toBe(0);
  });
});

describe("aggregiereHeute — Hinweis (Regel 4)", () => {
  it("sagt bei unvollständigem Tag, wie viel eingerechnet wurde", () => {
    const objekte = Array.from({ length: 3 }, (_, i) => obj(`b${i}`, "p1", [seite("/")]));
    const ergebnis = aggregiereHeute(tag(objekte, { gefunden: 3412, vollstaendig: false }));
    expect(ergebnis.hinweis).toBe("heute unvollständig, 3 von 3.412 Objekten");
  });

  it("formatiert die Zahlen deutsch und benutzt keinen Gedankenstrich", () => {
    const objekte = Array.from({ length: 2000 }, (_, i) => obj(`b${i}`, "p1", []));
    const ergebnis = aggregiereHeute(tag(objekte, { gefunden: 3412, vollstaendig: false }));
    expect(ergebnis.hinweis).toBe("heute unvollständig, 2.000 von 3.412 Objekten");
    expect(ergebnis.hinweis).not.toMatch(/[—–]/);
  });

  it("schweigt, wenn der Tag vollständig ist", () => {
    expect(aggregiereHeute(tag([obj("a", "p1", [seite("/")])])).hinweis).toBeNull();
  });
});

describe("aggregiereHeute — kaputte Objekte (Regel 5)", () => {
  it("überspringt null, undefined und Objekte ohne events-Array, ohne zu werfen", () => {
    const kaputt = [
      null,
      undefined,
      { v: 1, batch: "x", empfangen: "", quelle: "web", nutzer: "p9" },
      { v: 1, batch: "y", empfangen: "", quelle: "web", nutzer: "p9", events: "nope" },
      obj("gut", "p1", [seite("/"), dauer(300)]),
    ] as unknown as JournalObjekt[];
    const ergebnis = aggregiereHeute(tag(kaputt, { gefunden: 5 }));
    expect(ergebnis.events).toBe(2);
    expect(ergebnis.zeitMs).toBe(300);
    expect(ergebnis.nutzer).toBe(1);
    expect(ergebnis.objekte).toBe(1);
  });

  it("überspringt einzelne kaputte Events innerhalb eines guten Objekts", () => {
    const objekt = obj("a", "p1", [null as unknown as NutzungsEvent, seite("/")]);
    const ergebnis = aggregiereHeute(tag([objekt]));
    expect(ergebnis.events).toBe(1);
  });

  it("wirft auch bei einem komplett kaputten Tag nicht", () => {
    expect(() => aggregiereHeute(null as unknown as JournalTag)).not.toThrow();
    expect(aggregiereHeute(null as unknown as JournalTag).events).toBe(0);
  });
});

describe("aggregiereHeute — Eigen-Traffic", () => {
  it("rechnet ausgeschlossene Pseudonyme nirgends ein und zählt sie separat", () => {
    const ergebnis = aggregiereHeute(
      tag([
        obj("a", "p1", [seite("/explorer"), dauer(1_000)]),
        obj("b", "flo", [seite("/explorer"), dauer(60_000)]),
      ]),
      new Set(["flo"]),
    );
    expect(ergebnis.nutzer).toBe(1);
    expect(ergebnis.events).toBe(2);
    expect(ergebnis.zeitMs).toBe(1_000);
    expect(ergebnis.objekte).toBe(1);
    expect(ergebnis.ausgeschlossen).toBe(1);
  });

  it("übernimmt, was der Ladeweg schon aussortiert hat", () => {
    // Seit der Deckel den Eigen-Traffic nicht mehr mitzählt, fällt ein Teil
    // bereits beim Lesen weg. Die Karte soll EINE Zahl nennen, nicht zwei.
    const ergebnis = aggregiereHeute(
      tag([obj("a", "p1", [seite("/explorer")]), obj("b", "flo", [seite("/")])], {
        ausgeschlossen: 4,
      }),
      new Set(["flo"]),
    );
    expect(ergebnis.ausgeschlossen).toBe(5);
    expect(ergebnis.nutzer).toBe(1);
  });

  it("zählt ohne Menge alles — die Regel greift nur, wo sie gesetzt ist", () => {
    const ergebnis = aggregiereHeute(tag([obj("b", "flo", [seite("/explorer")])]));
    expect(ergebnis.nutzer).toBe(1);
    expect(ergebnis.ausgeschlossen).toBe(0);
  });
});
