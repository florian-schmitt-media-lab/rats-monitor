import { describe, expect, it, vi } from "vitest";
import { erzeugeAktuellLader } from "./explorer-aktuell-laden";
import type { AktuellTeil } from "./explorer-teile";

/**
 * Der Browser-Lader fuer `/api/explorer-aktuell/[gebiet]/[teil]`. Alle oder keiner:
 * ein fehlender Teil liesse einen Teil des Bestands still fehlen, und eine
 * Trefferzahl darueber laese sich wie ein endgueltiges Ergebnis.
 */

const TEILE = 3;

// "/api/explorer-aktuell/<gebiet>/<teil>" -> Antwort genau dieses Teils.
function antwortFuer(url: string) {
  const [gebiet, teil] = url.split("/").slice(-2);
  return antwort(Number(teil), { gebiet: gebiet as AktuellTeil["gebiet"] });
}

function antwort(teil: number, extra: Partial<AktuellTeil> = {}) {
  const body: AktuellTeil = {
    v: 1, gebiet: "osnabrueck", teil, teile: TEILE,
    meta: { schnitt: "2026-03-01", archiv: [], beschlussArten: [] },
    vorlagen: [{ id: `v${teil}`, freigabedatum: `2026-0${teil + 1}-01` } as never],
    sitzungen: [], summarySegments: {}, entityChips: {}, beschlussStatus: {},
    gremien: {}, ocrUrls: [], ...extra,
  };
  return new Response(JSON.stringify(body), { status: 200 });
}

function aufbau(
  fetchImpl?: (url: string) => Promise<Response>,
  vorgeladen?: (url: string, ttlMs: number) => Promise<unknown> | null,
  verwirfVorgeladen: () => void = () => {},
) {
  let jetzt = 1_000_000;
  const fetchFn = vi.fn(fetchImpl ?? (async (url: string) => antwortFuer(url)));
  const melde = vi.fn();
  const lader = erzeugeAktuellLader({
    fetchFn: fetchFn as unknown as typeof fetch,
    jetzt: () => jetzt,
    teile: TEILE,
    melde,
    vorgeladen: vorgeladen ?? (() => null),
    verwirfVorgeladen,
  });
  return { lader, fetchFn, melde, vorspulen: (ms: number) => { jetzt += ms; } };
}

describe("erzeugeAktuellLader", () => {
  it("holt alle Teile und fuegt sie zusammen", async () => {
    const { lader, fetchFn } = aufbau();
    const daten = await lader.hole("osnabrueck", 300_000);
    expect(fetchFn.mock.calls.map((c) => c[0])).toEqual([
      "/api/explorer-aktuell/osnabrueck/0",
      "/api/explorer-aktuell/osnabrueck/1",
      "/api/explorer-aktuell/osnabrueck/2",
    ]);
    expect(daten.data.map((v) => v.id)).toEqual(["v2", "v1", "v0"]);
  });

  it("scheitert ganz, wenn ein Teil scheitert, und merkt sich nichts", async () => {
    const { lader } = aufbau(async (url) =>
      url.endsWith("/1") ? new Response("x", { status: 500 }) : antwortFuer(url));
    await expect(lader.hole("osnabrueck", 300_000)).rejects.toThrow("explorer-aktuell/osnabrueck/1 HTTP 500");
    expect(lader.sofort("osnabrueck")).toBeNull();
  });

  it("scheitert bei einer unbrauchbaren Antwort", async () => {
    const { lader } = aufbau(async (url) =>
      url.endsWith("/2") ? new Response(JSON.stringify({ teile: 99 }), { status: 200 })
        : antwortFuer(url));
    await expect(lader.hole("osnabrueck", 300_000)).rejects.toThrow("explorer-aktuell/osnabrueck/2");
  });

  it("teilt einen laufenden Abruf", async () => {
    const { lader, fetchFn } = aufbau();
    await Promise.all([lader.hole("osnabrueck", 300_000), lader.hole("osnabrueck", 300_000)]);
    expect(fetchFn).toHaveBeenCalledTimes(TEILE);
  });

  it("liefert einen frischen Stand ohne neuen Abruf", async () => {
    const { lader, fetchFn } = aufbau();
    await lader.hole("osnabrueck", 300_000);
    expect(lader.sofort("osnabrueck")).not.toBeNull();
    await lader.hole("osnabrueck", 300_000);
    expect(fetchFn).toHaveBeenCalledTimes(TEILE);
  });

  it("liefert einen alten Stand sofort und laedt im Hintergrund nach", async () => {
    const { lader, fetchFn, vorspulen } = aufbau();
    const erst = await lader.hole("osnabrueck", 300_000);
    vorspulen(300_001);
    const zweit = await lader.hole("osnabrueck", 300_000);
    expect(zweit).toBe(erst);
    await vi.waitFor(() => expect(fetchFn).toHaveBeenCalledTimes(2 * TEILE));
    await vi.waitFor(() => expect(lader.sofort("osnabrueck")).not.toBe(erst));
  });

  it("meldet ein gescheitertes Nachladen im Hintergrund", async () => {
    let kaputt = false;
    const { lader, melde, vorspulen } = aufbau(async (url) =>
      kaputt ? new Response("x", { status: 503 }) : antwortFuer(url));
    const erst = await lader.hole("osnabrueck", 300_000);
    kaputt = true;
    vorspulen(300_001);
    expect(await lader.hole("osnabrueck", 300_000)).toBe(erst);
    await vi.waitFor(() => expect(melde).toHaveBeenCalledTimes(1));
    expect(lader.sofort("osnabrueck")).toBe(erst);
  });

  it("verwerfen erzwingt einen neuen Abruf", async () => {
    const { lader, fetchFn } = aufbau();
    await lader.hole("osnabrueck", 300_000);
    lader.verwerfen();
    expect(lader.sofort("osnabrueck")).toBeNull();
    await lader.hole("osnabrueck", 300_000);
    expect(fetchFn).toHaveBeenCalledTimes(2 * TEILE);
  });

  // Der Warmlauf (lib/vorladen.ts) hat die Teile womoeglich schon beim
  // HTML-Parsen geholt; dann laedt der Lader nichts zweites Mal.
  it("uebernimmt vorgeladene Teile statt sie erneut zu holen", async () => {
    const vor = (url: string) =>
      antwortFuer(url).json() as Promise<unknown>;
    const { lader, fetchFn } = aufbau(undefined, vor);
    const daten = await lader.hole("osnabrueck", 300_000);
    expect(fetchFn).not.toHaveBeenCalled();
    expect(daten.data).toHaveLength(TEILE);
  });

  it("holt einen Teil selbst, wenn sein Vorladen gescheitert ist", async () => {
    const vor = (url: string) =>
      url.endsWith("/1") ? Promise.reject(new Error("weg"))
        : (antwortFuer(url).json() as Promise<unknown>);
    const { lader, fetchFn } = aufbau(undefined, vor);
    await lader.hole("osnabrueck", 300_000);
    expect(fetchFn.mock.calls.map((c) => c[0])).toEqual(["/api/explorer-aktuell/osnabrueck/1"]);
  });

  // Jeder Besucher laedt nur sein Gebiet. Wechselt es (Profil geladen, oder
  // im Modal umgestellt), kommt das neue Gebiet frisch, und das alte bleibt
  // fuer ein Zurueckwechseln im Cache.
  it("haelt je Gebiet einen eigenen Stand", async () => {
    const { lader, fetchFn } = aufbau();
    await lader.hole("osnabrueck", 300_000);
    expect(lader.sofort("sh")).toBeNull();
    const sh = await lader.hole("sh", 300_000);
    expect(fetchFn.mock.calls.slice(TEILE).map((c) => c[0])).toEqual([
      "/api/explorer-aktuell/sh/0",
      "/api/explorer-aktuell/sh/1",
      "/api/explorer-aktuell/sh/2",
    ]);
    expect(sh.data).toHaveLength(TEILE);
    expect(lader.sofort("osnabrueck")).not.toBeNull();
  });

  it("verwendet keinen Teil eines anderen Gebiets", async () => {
    const { lader } = aufbau(async (url) => antwort(Number(url.split("/").pop())));
    await expect(lader.hole("sh", 300_000)).rejects.toThrow("explorer-aktuell/sh/0");
  });

  // Eine auf „Heute" neu erzeugte Zusammenfassung: der Warmlauf hat die Teile
  // davor geholt. Ohne Verwerfen uebernaehme der Explorer diesen alten Stand.
  it("verwerfen wirft auch vorgeladene Teile weg", async () => {
    const verwirf = vi.fn();
    const { lader } = aufbau(undefined, undefined, verwirf);
    lader.verwerfen();
    expect(verwirf).toHaveBeenCalledTimes(1);
  });
});
