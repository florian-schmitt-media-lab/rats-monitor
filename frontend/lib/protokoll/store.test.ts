// Das Nutzungs-Protokoll aus Frontend-Sicht: Suchbegriffe hineinschreiben,
// alles (auch die vom Python-Dienst geschriebenen Abo-Ereignisse) zum Anzeigen
// wieder herauslesen. Gegen einen Bucket-Doppelgänger, kein Netz.

import { describe, it, expect } from "vitest";
import {
  protokollEintrag,
  protokollSchluessel,
  schreibeEintragInBucket,
  ladeAusDateien,
  ladeProtokollAusBucket,
  type ProtokollBucketLike,
  type ProtokollFileLike,
} from "./store";

const JETZT = new Date("2026-08-07T09:15:30Z");

function bucketDoppel(start: Record<string, unknown> = {}) {
  const objekte = new Map<string, string>(
    Object.entries(start).map(([k, v]) => [k, JSON.stringify(v)])
  );
  let schreibfehler: Error | null = null;
  // Zaehlt die tatsaechlichen Downloads: nur daran laesst sich pruefen, dass
  // das Lesebudget haelt (die Rueckgabe ist bei lauter Eigen-Traffic leer,
  // egal ob 4 oder 20 Objekte gelesen wurden).
  let gelesen = 0;
  const datei = (name: string): ProtokollFileLike => ({
    name,
    async download() {
      gelesen += 1;
      const inhalt = objekte.get(name);
      if (inhalt === undefined) {
        const err = new Error("not found") as Error & { code?: number };
        err.code = 404;
        throw err;
      }
      return [Buffer.from(inhalt, "utf8")];
    },
    async save(data: string) {
      if (schreibfehler) throw schreibfehler;
      objekte.set(name, data);
    },
  });
  const bucket: ProtokollBucketLike & {
    objekte: Map<string, string>;
    readonly gelesen: number;
    kaputt(err: Error): void;
  } = {
    objekte,
    get gelesen() {
      return gelesen;
    },
    kaputt(err) {
      schreibfehler = err;
    },
    file: datei,
    async getFiles({ prefix }) {
      return [
        [...objekte.keys()]
          .filter((k) => k.startsWith(prefix))
          .sort()
          .map(datei),
      ];
    },
  };
  return bucket;
}

describe("Protokoll schreiben", () => {
  it("legt je Ereignis ein eigenes Objekt unter abos/protokoll/<tag>/ an", async () => {
    // Der Prefix ist nicht Geschmack: der Abo-Dienst (anderer Service-Account)
    // darf im privaten Bucket NUR unterhalb von abos/ schreiben, und beide
    // Schreiber müssen im selben Ordner landen, damit die Statistik-Seite mit
    // EINEM Prefix-Listing auskommt.
    const bucket = bucketDoppel();
    const e = protokollEintrag("suche", { begriff: "Windpark", treffer: 12 }, JETZT);

    await schreibeEintragInBucket(bucket, e);

    const [key] = [...bucket.objekte.keys()];
    expect(key.startsWith("abos/protokoll/2026-08-07/")).toBe(true);
    const daten = JSON.parse(bucket.objekte.get(key)!);
    expect(daten.art).toBe("suche");
    expect(daten.begriff).toBe("Windpark");
    expect(daten.treffer).toBe(12);
    expect(daten.zeit).toBe("2026-08-07T09:15:30Z");
  });

  it("sortiert Ereignisse eines Tages ueber den Schluessel chronologisch", () => {
    const frueh = protokollEintrag("suche", { begriff: "a" }, JETZT);
    const spaet = protokollEintrag(
      "suche",
      { begriff: "b" },
      new Date("2026-08-07T11:00:00Z")
    );
    expect(protokollSchluessel(frueh) < protokollSchluessel(spaet)).toBe(true);
  });
});

describe("Protokoll lesen", () => {
  it("liefert die Eintraege neueste zuerst", async () => {
    const bucket = bucketDoppel({
      "abos/protokoll/2026-08-06/20260806T100000-a.json": {
        id: "a",
        zeit: "2026-08-06T10:00:00Z",
        art: "suche",
        begriff: "alt",
      },
      "abos/protokoll/2026-08-07/20260807T091530-b.json": {
        id: "b",
        zeit: "2026-08-07T09:15:30Z",
        art: "vorschau",
        satz: "neu",
      },
    });

    const [{ files }] = [{ files: (await bucket.getFiles({ prefix: "abos/protokoll/" }))[0] }];
    const eintraege = await ladeAusDateien(files, () => {});

    expect(eintraege.map((e) => e.id)).toEqual(["b", "a"]);
  });

  it("liest nur die Tage des gewaehlten Zeitraums", async () => {
    const bucket = bucketDoppel({
      "abos/protokoll/2026-08-05/20260805T100000-alt.json": {
        id: "alt",
        zeit: "2026-08-05T10:00:00Z",
        art: "suche",
      },
      "abos/protokoll/2026-08-07/20260807T091530-neu.json": {
        id: "neu",
        zeit: "2026-08-07T09:15:30Z",
        art: "suche",
      },
    });

    const eintraege = await ladeProtokollAusBucket(
      bucket,
      ["2026-08-06", "2026-08-07"],
      () => {}
    );

    expect(eintraege.map((e) => e.id)).toEqual(["neu"]);
  });

  it("deckelt die Menge, damit ein voller Tag die Seite nicht sprengt", async () => {
    const viele: Record<string, unknown> = {};
    for (let i = 0; i < 40; i++) {
      const nr = String(i).padStart(4, "0");
      viele[`abos/protokoll/2026-08-07/20260807T09${nr}-e${nr}.json`] = {
        id: `e${nr}`,
        zeit: `2026-08-07T09:00:00Z`,
        art: "suche",
      };
    }
    const bucket = bucketDoppel(viele);

    const eintraege = await ladeProtokollAusBucket(
      bucket,
      ["2026-08-07"],
      () => {},
      10
    );

    expect(eintraege).toHaveLength(10);
    // Gedeckelt wird am NEUEN Ende: die jüngsten Ereignisse sind die, die man
    // sehen will (sonst zeigte ein voller Tag ewig seinen Vormittag).
    expect(eintraege[0].id).toBe("e0039");
  });

  it("laesst Eigen-Traffic kein Deckel-Kontingent verbrauchen", async () => {
    // Die juengsten zwei Eintraege sind Eigen-Traffic. Bei Deckel 2 soll die
    // Seite trotzdem zwei ECHTE Eintraege zeigen und nicht null — sonst
    // verdraengt ein Tag eigener Testerei die Redaktion aus ihrem Protokoll.
    const viele: Record<string, unknown> = {};
    for (let i = 0; i < 8; i++) {
      const nr = String(i).padStart(4, "0");
      viele[`abos/protokoll/2026-08-07/20260807T09${nr}-e${nr}.json`] = {
        id: `e${nr}`,
        zeit: `2026-08-07T09:00:${nr.slice(2)}Z`,
        art: "suche",
        pseudonym: i >= 6 ? "flo00000flo00000" : "aaaaaaaa11111111",
      };
    }
    const bucket = bucketDoppel(viele);

    const eintraege = await ladeProtokollAusBucket(
      bucket,
      ["2026-08-07"],
      () => {},
      2,
      new Set(["flo00000flo00000"])
    );

    expect(eintraege.map((e) => e.id)).toEqual(["e0005", "e0004"]);
  });

  it("gibt den Deckel nicht auf: der Lesebudget-Riegel haelt auch hier", async () => {
    // Die Schleife ist die Zwillingsschwester der in `journal-store`, aber
    // dupliziert und nicht geteilt — sie kann also unabhaengig regressieren.
    const viele: Record<string, unknown> = {};
    for (let i = 0; i < 20; i++) {
      const nr = String(i).padStart(4, "0");
      viele[`abos/protokoll/2026-08-07/20260807T09${nr}-e${nr}.json`] = {
        id: `e${nr}`,
        zeit: `2026-08-07T09:00:00Z`,
        art: "suche",
        pseudonym: "flo00000flo00000",
      };
    }
    const bucket = bucketDoppel(viele);

    const eintraege = await ladeProtokollAusBucket(
      bucket,
      ["2026-08-07"],
      () => {},
      2,
      new Set(["flo00000flo00000"])
    );

    expect(eintraege).toHaveLength(0);
    // Gelesen wurden hoechstens deckel * LESE_BUDGET = 4 Objekte, nicht alle 20.
    expect(bucket.gelesen).toBeLessThanOrEqual(4);
  });

  it("ueberspringt ein kaputtes Objekt, statt den ganzen Zeitraum zu verlieren", async () => {
    const bucket = bucketDoppel({
      "abos/protokoll/2026-08-07/20260807T091530-b.json": {
        id: "b",
        zeit: "2026-08-07T09:15:30Z",
        art: "suche",
      },
    });
    bucket.objekte.set("abos/protokoll/2026-08-07/20260807T091531-c.json", "{kaputt");
    const gemeldet: unknown[] = [];

    const [files] = await bucket.getFiles({ prefix: "abos/protokoll/" });
    const eintraege = await ladeAusDateien(files, (err) => gemeldet.push(err));

    expect(eintraege.map((e) => e.id)).toEqual(["b"]);
    expect(gemeldet).toHaveLength(1);
  });
});
