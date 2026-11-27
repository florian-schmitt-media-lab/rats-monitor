import { describe, it, expect, vi } from "vitest";
import {
  ROLLUP_TAGE_PREFIX,
  ROLLUP_BESTAND_PREFIX,
  NUTZER_PREFIX,
  ARCHIV_BUCKETS,
  normalisiereTagesAggregat,
  normalisiereProfil,
  normalisiereBestand,
  ladeTagesAggregateAusBucket,
  ladeBestandsSnapshotsAusBucket,
  ladeNutzerProfileAusBucket,
  type RollupBucketLike,
  type RollupFileLike,
} from "./rollup-lesen";

class FakeFile implements RollupFileLike {
  constructor(
    public name: string,
    private welt: Map<string, string>,
    private fehler?: { code?: number },
  ) {}
  async download(): Promise<[Buffer]> {
    if (this.fehler) throw this.fehler;
    const roh = this.welt.get(this.name);
    if (roh === undefined) throw { code: 404 };
    return [Buffer.from(roh, "utf8")];
  }
}

class FakeBucket implements RollupBucketLike {
  welt = new Map<string, string>();
  constructor(public fehler?: { code?: number }) {}
  lege(key: string, wert: unknown) {
    this.welt.set(key, typeof wert === "string" ? wert : JSON.stringify(wert));
  }
  file(key: string) {
    return new FakeFile(key, this.welt, this.fehler);
  }
  async getFiles({ prefix }: { prefix: string }): Promise<[RollupFileLike[]]> {
    if (this.fehler) throw this.fehler;
    return [
      [...this.welt.keys()]
        .filter((k) => k.startsWith(prefix))
        .map((k) => new FakeFile(k, this.welt)),
    ];
  }
}

describe("Prefixe", () => {
  it("spiegeln das Key-Schema der SPEC (IAM-Kopplung)", () => {
    expect(ROLLUP_TAGE_PREFIX).toBe("analytics/rollup/tage/");
    expect(ROLLUP_BESTAND_PREFIX).toBe("analytics/rollup/bestand/");
    expect(NUTZER_PREFIX).toBe("analytics/nutzer/");
  });
});

describe("normalisiereTagesAggregat", () => {
  it("liest das volle Schema aus SPEC §4.5", () => {
    const agg = normalisiereTagesAggregat(
      {
        v: 1,
        tag: "2026-08-24",
        erzeugt: "2026-08-25T02:45:12Z",
        nutzer: ["3f9ab2c1d4e5f607", "aabbccddeeff0011"],
        zeitMsJeNutzer: { "3f9ab2c1d4e5f607": 5423000 },
        seiten: { explorer: 41, vorlage: 17 },
        features: { pdf_opened: 12, search_performed: 9 },
        suchen: 9,
        klicksMail: { gesamt: 4, jeMail: { "20260824-a1b2": 3 } },
        topDokumente: [{ id: "melle/vorlagen/x", n: 5 }],
        topKommunen: [{ slug: "melle", n: 22 }],
        archivTiefe: { u7t: 9, u30t: 4, u90t: 2, u365t: 1, mehr_als_1j: 0, unbekannt: 3 },
        logins: 6,
        versand: { mails: 12, empfaenger: 5, dokumente: 19 },
        verworfen: { duplikate: 1, ausgeschlossen: 2, kaputt: 0, gekappteSegmente: 7 },
      },
      "2026-08-24",
    );

    expect(agg.tag).toBe("2026-08-24");
    expect(agg.nutzer).toEqual(["3f9ab2c1d4e5f607", "aabbccddeeff0011"]);
    expect(agg.zeitMsJeNutzer["3f9ab2c1d4e5f607"]).toBe(5423000);
    expect(agg.seiten.explorer).toBe(41);
    expect(agg.features.pdf_opened).toBe(12);
    expect(agg.suchen).toBe(9);
    expect(agg.klicksMail).toEqual({
      gesamt: 4,
      jeMail: { "20260824-a1b2": 3 },
      jeArt: { thema: 0, person: 0, unbekannt: 0 },
    });
    expect(agg.topDokumente).toEqual([{ id: "melle/vorlagen/x", n: 5 }]);
    expect(agg.topKommunen).toEqual([{ slug: "melle", n: 22 }]);
    expect(agg.archivTiefe.u7t).toBe(9);
    expect(agg.logins).toBe(6);
    expect(agg.versand).toEqual({
      mails: 12, empfaenger: 5, dokumente: 19,
      mails_thema: 0, mails_person: 0,
      empfaenger_thema: 0, empfaenger_person: 0,
      dokumente_thema: 0, dokumente_person: 0,
    });
    expect(agg.verworfen.gekappteSegmente).toBe(7);
  });

  it("liest die Aufteilung nach Abo-Art (thema/person)", () => {
    const agg = normalisiereTagesAggregat(
      {
        klicksMail: {
          gesamt: 6,
          jeMail: {},
          jeArt: { thema: 3, person: 2, unbekannt: 1 },
        },
        versand: {
          mails: 12, empfaenger: 5, dokumente: 19,
          mails_thema: 8, mails_person: 4,
          // Eine Person mit beiden Arten zählt gesamt nur einmal: 4 + 2 > 5.
          empfaenger_thema: 4, empfaenger_person: 2,
          dokumente_thema: 15, dokumente_person: 6,
        },
      },
      "2026-08-24",
    );
    expect(agg.klicksMail.jeArt).toEqual({ thema: 3, person: 2, unbekannt: 1 });
    expect(agg.versand).toEqual({
      mails: 12, empfaenger: 5, dokumente: 19,
      mails_thema: 8, mails_person: 4,
      empfaenger_thema: 4, empfaenger_person: 2,
      dokumente_thema: 15, dokumente_person: 6,
    });
  });

  it("toleriert unbekannte Schlüssel und fehlende Felder (offene Welt)", () => {
    const agg = normalisiereTagesAggregat(
      { tag: "2026-08-24", seiten: { explorer: 3 }, kuenftigesFeld: { irgendwas: true } },
      "2026-08-24",
    );
    expect(agg.seiten.explorer).toBe(3);
    expect(agg.nutzer).toEqual([]);
    expect(agg.features).toEqual({});
    expect(agg.suchen).toBe(0);
    expect(agg.logins).toBe(0);
    expect(agg.klicksMail).toEqual({
      gesamt: 0, jeMail: {}, jeArt: { thema: 0, person: 0, unbekannt: 0 },
    });
    expect(agg.versand).toEqual({
      mails: 0, empfaenger: 0, dokumente: 0,
      mails_thema: 0, mails_person: 0,
      empfaenger_thema: 0, empfaenger_person: 0,
      dokumente_thema: 0, dokumente_person: 0,
    });
    for (const b of ARCHIV_BUCKETS) expect(agg.archivTiefe[b]).toBe(0);
  });

  it("wirft Unfug weg statt daran zu scheitern", () => {
    const agg = normalisiereTagesAggregat(
      {
        nutzer: ["gut", "", null, 7, "gut"],
        zeitMsJeNutzer: { a: "viel", b: -5, c: 12 },
        seiten: { explorer: "41" },
        topDokumente: [{ id: "x", n: 5 }, { n: 3 }, "kaputt"],
        topKommunen: [{ slug: "melle", n: "viel" }],
      },
      "2026-08-24",
    );
    expect(agg.nutzer).toEqual(["gut"]);
    expect(agg.zeitMsJeNutzer).toEqual({ c: 12 });
    expect(agg.seiten).toEqual({});
    expect(agg.topDokumente).toEqual([{ id: "x", n: 5 }]);
    expect(agg.topKommunen).toEqual([{ slug: "melle", n: 0 }]);
  });

  it("nimmt den Tag aus dem Schlüssel, wenn er im Inhalt fehlt", () => {
    expect(normalisiereTagesAggregat({}, "2026-08-24").tag).toBe("2026-08-24");
  });
});

describe("normalisiereProfil", () => {
  it("liest das Schema aus SPEC §4.6", () => {
    const p = normalisiereProfil(
      {
        v: 1,
        pseudonym: "3f9ab2c1d4e5f607",
        ersterTag: "2026-08-24",
        letzterTag: "2026-09-12",
        tage: {
          "2026-08-24": {
            zeitMs: 5423000, events: 74, suchen: 3, pdf: 5, arbeit: true,
            features: { pdf_opened: 5, login: 1 },
          },
        },
      },
      "aus-dem-schluessel",
    );
    expect(p?.pseudonym).toBe("3f9ab2c1d4e5f607");
    expect(p?.ersterTag).toBe("2026-08-24");
    expect(p?.tage["2026-08-24"]).toEqual({
      zeitMs: 5423000,
      events: 74,
      suchen: 3,
      pdf: 5,
      arbeit: true,
      features: { pdf_opened: 5, login: 1 },
    });
  });

  it("faellt beim Pseudonym auf den Dateinamen zurück", () => {
    const p = normalisiereProfil({ tage: {} }, "aabbccddeeff0011");
    expect(p?.pseudonym).toBe("aabbccddeeff0011");
    // Ohne Tage kein erster/letzter Tag erfunden.
    expect(p?.ersterTag).toBe("");
  });

  it("leitet erster/letzter Tag aus den Tagen ab, wenn sie fehlen", () => {
    const p = normalisiereProfil(
      { tage: { "2026-08-24": { events: 1 }, "2026-08-20": { events: 2 } } },
      "x",
    );
    expect(p?.ersterTag).toBe("2026-08-20");
    expect(p?.letzterTag).toBe("2026-08-24");
  });

  it("gibt null zurück, wenn gar kein Objekt kommt", () => {
    expect(normalisiereProfil(null, "x")).toBeNull();
    expect(normalisiereProfil("kaputt", "x")).toBeNull();
  });
});

describe("normalisiereBestand", () => {
  it("liest den Snapshot aus SPEC §8.4", () => {
    const b = normalisiereBestand(
      { tag: "2026-08-24", themenAbos: 14, personenAbos: 9, aktiveAbos: 21, nutzerMitAbo: ["a", "b"] },
      "2026-08-24",
    );
    expect(b).toEqual({
      tag: "2026-08-24",
      themenAbos: 14,
      personenAbos: 9,
      aktiveAbos: 21,
      nutzerMitAbo: ["a", "b"],
      nutzerMitThemenAbo: [],
      nutzerMitPersonenAbo: [],
    });
  });

  it("liest die Abonnenten je Abo-Art", () => {
    const b = normalisiereBestand(
      {
        nutzerMitAbo: ["a", "b", "c"],
        nutzerMitThemenAbo: ["a", "b"],
        nutzerMitPersonenAbo: ["b", "c", "", 7],
      },
      "2026-08-24",
    );
    expect(b.nutzerMitThemenAbo).toEqual(["a", "b"]);
    expect(b.nutzerMitPersonenAbo).toEqual(["b", "c"]);
  });

  it("setzt Fehlendes auf null-Werte", () => {
    expect(normalisiereBestand({}, "2026-08-24")).toEqual({
      tag: "2026-08-24",
      themenAbos: 0,
      personenAbos: 0,
      aktiveAbos: 0,
      nutzerMitAbo: [],
      nutzerMitThemenAbo: [],
      nutzerMitPersonenAbo: [],
    });
  });
});

describe("ladeTagesAggregateAusBucket", () => {
  it("liest die angefragten Tage in der Reihenfolge der Anfrage", async () => {
    const bucket = new FakeBucket();
    bucket.lege(`${ROLLUP_TAGE_PREFIX}2026-08-23.json`, { tag: "2026-08-23", suchen: 2 });
    bucket.lege(`${ROLLUP_TAGE_PREFIX}2026-08-24.json`, { tag: "2026-08-24", suchen: 5 });

    const aggs = await ladeTagesAggregateAusBucket(
      bucket,
      ["2026-08-23", "2026-08-24"],
      () => {
        throw new Error("kein Fehler erwartet");
      },
    );
    expect(aggs.map((a) => a.tag)).toEqual(["2026-08-23", "2026-08-24"]);
    expect(aggs.map((a) => a.suchen)).toEqual([2, 5]);
  });

  it("überspringt fehlende Tage STILL (404 ist der Normalfall)", async () => {
    const bucket = new FakeBucket();
    bucket.lege(`${ROLLUP_TAGE_PREFIX}2026-08-24.json`, { tag: "2026-08-24" });
    const onError = vi.fn();

    const aggs = await ladeTagesAggregateAusBucket(
      bucket,
      ["2026-08-23", "2026-08-24"],
      onError,
    );
    expect(aggs.map((a) => a.tag)).toEqual(["2026-08-24"]);
    expect(onError).not.toHaveBeenCalled();
  });

  it("meldet einen kaputten Tag und überspringt ihn, statt den Zeitraum zu kosten", async () => {
    const bucket = new FakeBucket();
    bucket.lege(`${ROLLUP_TAGE_PREFIX}2026-08-23.json`, "{kein json");
    bucket.lege(`${ROLLUP_TAGE_PREFIX}2026-08-24.json`, { tag: "2026-08-24" });
    const onError = vi.fn();

    const aggs = await ladeTagesAggregateAusBucket(
      bucket,
      ["2026-08-23", "2026-08-24"],
      onError,
    );
    expect(aggs.map((a) => a.tag)).toEqual(["2026-08-24"]);
    expect(onError).toHaveBeenCalledTimes(1);
  });
});

describe("ladeBestandsSnapshotsAusBucket", () => {
  it("liest die Snapshots der Tage, fehlende still übersprungen", async () => {
    const bucket = new FakeBucket();
    bucket.lege(`${ROLLUP_BESTAND_PREFIX}2026-08-24.json`, {
      tag: "2026-08-24",
      themenAbos: 14,
      nutzerMitAbo: ["a"],
    });
    const onError = vi.fn();
    const stand = await ladeBestandsSnapshotsAusBucket(
      bucket,
      ["2026-08-23", "2026-08-24"],
      onError,
    );
    expect(stand.map((s) => s.tag)).toEqual(["2026-08-24"]);
    expect(stand[0].themenAbos).toBe(14);
    expect(onError).not.toHaveBeenCalled();
  });
});

describe("ladeNutzerProfileAusBucket", () => {
  it("listet den Ordner und liest jedes Profil", async () => {
    const bucket = new FakeBucket();
    bucket.lege(`${NUTZER_PREFIX}3f9ab2c1d4e5f607.json`, {
      pseudonym: "3f9ab2c1d4e5f607",
      ersterTag: "2026-08-01",
      tage: { "2026-08-01": { events: 3 } },
    });
    bucket.lege(`${NUTZER_PREFIX}aabbccddeeff0011.json`, {
      tage: { "2026-08-02": { events: 1 } },
    });

    const profile = await ladeNutzerProfileAusBucket(bucket, () => {}, 100);
    expect(profile.map((p) => p.pseudonym).sort()).toEqual([
      "3f9ab2c1d4e5f607",
      "aabbccddeeff0011",
    ]);
  });

  it("deckelt die Zahl der Profile", async () => {
    const bucket = new FakeBucket();
    for (let i = 0; i < 5; i++) {
      bucket.lege(`${NUTZER_PREFIX}p${i}.json`, { tage: {} });
    }
    const profile = await ladeNutzerProfileAusBucket(bucket, () => {}, 2);
    expect(profile).toHaveLength(2);
  });

  it("meldet einen Listing-Fehler und liefert eine leere Liste", async () => {
    const bucket = new FakeBucket({ code: 500 });
    const onError = vi.fn();
    expect(await ladeNutzerProfileAusBucket(bucket, onError, 100)).toEqual([]);
    expect(onError).toHaveBeenCalledTimes(1);
  });
});
