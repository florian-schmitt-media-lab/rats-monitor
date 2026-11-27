import { describe, expect, it } from "vitest";
import { aendereInDatei, ladeAusDatei, nutzerSchluessel, type NutzerFileLike } from "./storyalarm-nutzer-store";

const F = "f-3a9c1e0b7d42";
const JETZT = "2026-10-12T09:00:00.000Z";

/** Ein Objekt im Bucket mit Generation; `dazwischen` schreibt einmal vor dem ersten save. */
function fakeDatei(inhalt: unknown | null, dazwischen?: unknown) {
  let gen = inhalt === null ? 0 : 1;
  let text = inhalt === null ? null : JSON.stringify(inhalt);
  let stoerer = dazwischen;
  const file: NutzerFileLike & { text: () => string | null; saves: number } = {
    saves: 0,
    text: () => text,
    async getMetadata() {
      if (text === null) throw Object.assign(new Error("nf"), { code: 404 });
      return [{ generation: gen }];
    },
    async download() {
      if (text === null) throw Object.assign(new Error("nf"), { code: 404 });
      return [Buffer.from(text)];
    },
    async save(data, opts) {
      file.saves++;
      if (stoerer !== undefined) {
        text = JSON.stringify(stoerer);
        gen++;
        stoerer = undefined;
      }
      if (opts.preconditionOpts.ifGenerationMatch !== gen) {
        throw Object.assign(new Error("precondition"), { code: 412 });
      }
      text = data;
      gen++;
      return undefined;
    },
  };
  return file;
}

describe("Nutzerzustand im Bucket", () => {
  it("liest eine fehlende Datei als leeren Zustand", async () => {
    expect(await ladeAusDatei(fakeDatei(null))).toEqual({ v: 1, zuletzt_besucht: null, funde: {} });
  });

  it("legt die Datei beim ersten Merken an", async () => {
    const d = fakeDatei(null);
    const z = await aendereInDatei(d, { art: "merken", fund: F, an: true }, JETZT);
    expect(z.funde[F]).toEqual({ gemerkt: true });
    expect(JSON.parse(d.text() ?? "{}").funde[F]).toEqual({ gemerkt: true });
  });

  it("verliert keine parallele Änderung: bei 412 neu lesen und erneut anwenden", async () => {
    const anderer = { v: 1, zuletzt_besucht: null, funde: { "f-000000000001": { gemerkt: true } } };
    const d = fakeDatei({ v: 1, zuletzt_besucht: null, funde: {} }, anderer);
    await aendereInDatei(d, { art: "urteil", fund: F, wert: "kein_fund", weg: "mail" }, JETZT);
    const gespeichert = JSON.parse(d.text() ?? "{}");
    expect(gespeichert.funde["f-000000000001"]).toEqual({ gemerkt: true });
    expect(gespeichert.funde[F].urteil.wert).toBe("kein_fund");
    expect(d.saves).toBe(2);
  });

  it("überschreibt eine kaputte Datei nie still", async () => {
    const d = fakeDatei(null);
    await d.save("{kaputt", { contentType: "", resumable: false, preconditionOpts: { ifGenerationMatch: 0 } });
    await expect(aendereInDatei(d, { art: "besucht" }, JETZT)).rejects.toThrow();
    expect(d.text()).toBe("{kaputt");
  });

  // Golden-Vektor, steht identisch in `test_analytics_pseudonym.py`
  // (STORYALARM_NUTZER_GOLDEN); unabhängig gerechnet per
  // printf '%s' "storyalarm-nutzer:a.muster@redaktion.example" | openssl dgst -sha256 -hmac "$SECRET"
  const SECRET = "testgeheimnis-0123456789abcdef";
  const GOLDEN = "943a4acf86237fb469f29bb3ad51e0a8fee6896a76ab9aeba1aec413861161d4";

  it("legt die Datei unter dem HMAC-Schlüssel der kleingeschriebenen Adresse ab", () => {
    expect(nutzerSchluessel("a.muster@redaktion.example", SECRET)).toBe(`storyalarm/nutzer/${GOLDEN}.json`);
    expect(nutzerSchluessel(" A.Muster@redaktion.example ", SECRET)).toBe(`storyalarm/nutzer/${GOLDEN}.json`);
  });

  it("hat ohne Secret keinen Schlüssel, nie einen Rückfall auf einen ungesalzenen Hash", () => {
    expect(nutzerSchluessel("a.muster@redaktion.example", "")).toBeNull();
    expect(nutzerSchluessel("", SECRET)).toBeNull();
  });
});
