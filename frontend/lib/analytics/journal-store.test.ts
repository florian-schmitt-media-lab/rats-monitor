import { describe, it, expect, vi } from "vitest";
import {
  JOURNAL_PREFIX,
  journalObjekt,
  journalSchluessel,
  schreibeBatchInBucket,
  ladeJournalTagAusBucket,
  LESE_BUDGET,
  type JournalBucketLike,
  type JournalFileLike,
} from "./journal-store";

class FakeFile implements JournalFileLike {
  constructor(
    public name: string,
    private welt: Map<string, string>,
    private fehler?: { code?: number },
  ) {}
  async save(data: string) {
    if (this.fehler) throw this.fehler;
    this.welt.set(this.name, data);
  }
  async download(): Promise<[Buffer]> {
    if (this.fehler) throw this.fehler;
    const roh = this.welt.get(this.name);
    if (roh === undefined) throw { code: 404 };
    return [Buffer.from(roh, "utf8")];
  }
}

class FakeBucket implements JournalBucketLike {
  welt = new Map<string, string>();
  constructor(public fehler?: { code?: number }) {}
  file(key: string) {
    return new FakeFile(key, this.welt, this.fehler);
  }
  async getFiles({ prefix }: { prefix: string }): Promise<[JournalFileLike[]]> {
    return [
      [...this.welt.keys()]
        .filter((k) => k.startsWith(prefix))
        .map((k) => new FakeFile(k, this.welt)),
    ];
  }
}

const EMPFANGEN = new Date("2026-08-24T09:15:30.000Z");

describe("journalSchluessel", () => {
  it("trägt Berliner Tag, Berliner Uhrzeit und die Batch-Id", () => {
    // 09:15:30 UTC = 11:15:30 Berlin. Zeit VOR Id, damit das Prefix-Listing
    // schon chronologisch sortiert.
    expect(journalSchluessel("deadbeef", EMPFANGEN)).toBe(
      `${JOURNAL_PREFIX}2026-08-24/111530-deadbeef.json`,
    );
  });

  it("bildet denselben Schlüssel wie die Python-Seite (analytics_journal)", () => {
    expect(JOURNAL_PREFIX).toBe("analytics/journal/");
  });
});

describe("schreibeBatchInBucket", () => {
  it("legt genau ein Objekt in der Form aus SPEC §4.4 ab", async () => {
    const bucket = new FakeBucket();
    await schreibeBatchInBucket(bucket, journalObjekt({
      quelle: "web",
      nutzer: "0cc7e39bd5398a93",
      batch: "deadbeef",
      empfangen: EMPFANGEN,
      events: [{ art: "seite", zeit: "x", pfad: "/explorer" }],
    }));
    const [key] = [...bucket.welt.keys()];
    expect(key).toBe(`${JOURNAL_PREFIX}2026-08-24/111530-deadbeef.json`);
    expect(JSON.parse(bucket.welt.get(key)!)).toEqual({
      v: 1,
      batch: "deadbeef",
      empfangen: "2026-08-24T09:15:30Z",
      quelle: "web",
      nutzer: "0cc7e39bd5398a93",
      events: [{ art: "seite", zeit: "x", pfad: "/explorer" }],
    });
  });

  it("überschreibt sich bei gleicher Batch-Id selbst", async () => {
    // Idempotenz: sendBeacon plus keepalive-Fallback liefern denselben Batch
    // zweimal. Ohne diese Eigenschaft zählte jede Doppellieferung doppelt.
    const bucket = new FakeBucket();
    for (let i = 0; i < 2; i++) {
      await schreibeBatchInBucket(bucket, journalObjekt({
        quelle: "web", nutzer: null, batch: "deadbeef", empfangen: EMPFANGEN, events: [],
      }));
    }
    expect(bucket.welt.size).toBe(1);
  });

  it("schreibt nutzer: null, wenn kein Pseudonym vorliegt", async () => {
    const o = journalObjekt({ quelle: "search", nutzer: null, batch: "x", empfangen: EMPFANGEN, events: [] });
    expect(o.nutzer).toBeNull();
  });
});

describe("ladeJournalTagAusBucket", () => {
  it("liest die Objekte eines Tages und meldet, wenn gedeckelt wurde", async () => {
    const bucket = new FakeBucket();
    for (let i = 0; i < 5; i++) {
      await schreibeBatchInBucket(bucket, journalObjekt({
        quelle: "web", nutzer: `n${i}`, batch: `id${i}`,
        empfangen: new Date(EMPFANGEN.getTime() + i * 1000), events: [],
      }));
    }
    const alle = await ladeJournalTagAusBucket(bucket, "2026-08-24", () => {}, 99);
    expect(alle.objekte).toHaveLength(5);
    expect(alle.gefunden).toBe(5);
    expect(alle.vollstaendig).toBe(true);

    const knapp = await ladeJournalTagAusBucket(bucket, "2026-08-24", () => {}, 2);
    expect(knapp.objekte).toHaveLength(2);
    expect(knapp.gefunden).toBe(5);
    expect(knapp.vollstaendig).toBe(false);
  });

  it("verbraucht kein Deckel-Kontingent für Eigen-Traffic", async () => {
    // Der Deckel schützt vor zu vielen Downloads, er soll aber nicht dafür
    // sorgen, dass die eigene Entwicklungsarbeit echte Objekte aus der
    // Vorschau verdrängt. Die zwei jüngsten Objekte sind hier Eigen-Traffic;
    // bei Deckel 2 müssen trotzdem zwei ECHTE Objekte herauskommen und nicht
    // null. Ohne Nachladen stünde die Vorschau leer da.
    const bucket = new FakeBucket();
    for (let i = 0; i < 5; i++) {
      await schreibeBatchInBucket(bucket, journalObjekt({
        quelle: "web", nutzer: i >= 3 ? "flo" : `n${i}`, batch: `id${i}`,
        empfangen: new Date(EMPFANGEN.getTime() + i * 1000), events: [],
      }));
    }
    const r = await ladeJournalTagAusBucket(
      bucket, "2026-08-24", () => {}, 2, new Set(["flo"]));
    expect(r.objekte.map((o) => o.nutzer)).toEqual(["n2", "n1"]);
    expect(r.ausgeschlossen).toBe(2);
    expect(r.gefunden).toBe(5);
  });

  it("gibt den Deckel nicht auf: der Lesebudget-Riegel hält", async () => {
    // Ein Tag, an dem ALLES Eigen-Traffic ist, darf nicht dazu führen, dass die
    // Seite den ganzen Tag herunterlädt. Nach `deckel * LESE_BUDGET` ist Schluss,
    // und die Seite sagt, dass sie nicht alles gesehen hat.
    const bucket = new FakeBucket();
    for (let i = 0; i < 20; i++) {
      await schreibeBatchInBucket(bucket, journalObjekt({
        quelle: "web", nutzer: "flo", batch: `id${i}`,
        empfangen: new Date(EMPFANGEN.getTime() + i * 1000), events: [],
      }));
    }
    const r = await ladeJournalTagAusBucket(
      bucket, "2026-08-24", () => {}, 2, new Set(["flo"]));
    expect(r.objekte).toHaveLength(0);
    expect(r.ausgeschlossen).toBe(2 * LESE_BUDGET);
    expect(r.vollstaendig).toBe(false);
  });

  it("übergeht ein einzelnes kaputtes Objekt, statt den Tag zu verlieren", async () => {
    const bucket = new FakeBucket();
    await schreibeBatchInBucket(bucket, journalObjekt({
      quelle: "web", nutzer: "a", batch: "gut", empfangen: EMPFANGEN, events: [],
    }));
    bucket.welt.set(`${JOURNAL_PREFIX}2026-08-24/111531-kaputt.json`, "{nicht json");
    const gemeldet = vi.fn();
    const r = await ladeJournalTagAusBucket(bucket, "2026-08-24", gemeldet, 99);
    expect(r.objekte).toHaveLength(1);
    expect(gemeldet).toHaveBeenCalledOnce();
  });
});
