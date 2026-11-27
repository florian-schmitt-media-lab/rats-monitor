import { describe, it, expect } from "vitest";
import { parseWireBatch } from "./validate";
import { MAX_EVENTS_PER_BATCH, MAX_STRING, MAX_DAUER_MS } from "./types";

const BATCH = "8f41a2c3-1111-4222-8333-444455556666";

function batch(events: unknown[], rest: Record<string, unknown> = {}) {
  return { batch: BATCH, erstellt: "2026-08-24T09:15:30.000Z", events, ...rest };
}

describe("parseWireBatch", () => {
  it("nimmt einen gewöhnlichen Batch an", () => {
    const r = parseWireBatch(batch([{ art: "seite", zeit: "x", pfad: "/explorer" }]));
    expect(r?.batch).toBe(BATCH);
    expect(r?.events).toEqual([{ art: "seite", zeit: "x", pfad: "/explorer" }]);
  });

  it("lässt unbekannte Arten und Namen durch — die Welt ist offen", () => {
    // Das ist der Kern von v2: ein neues Feature zählt ab dem ersten Deploy,
    // ohne dass irgendwo ein Enum nachgezogen werden muss.
    const r = parseWireBatch(
      batch([{ art: "voellig_neu", zeit: "x", name: "export_erstellt" }]),
    );
    expect(r?.events[0]).toMatchObject({ art: "voellig_neu", name: "export_erstellt" });
  });

  it("verwirft einen Batch ohne UUID-förmige Id", () => {
    expect(parseWireBatch(batch([{ art: "seite", zeit: "x" }], { batch: "nope" }))).toBeNull();
    expect(parseWireBatch({ events: [] })).toBeNull();
    expect(parseWireBatch(null)).toBeNull();
    expect(parseWireBatch("string")).toBeNull();
  });

  it("wirft nur das kaputte Event weg, nie den ganzen Batch", () => {
    const r = parseWireBatch(
      batch([{ art: "seite", zeit: "x" }, null, { kein: "art" }, { art: "", zeit: "x" },
             { art: "dauer", zeit: "x", dauerMs: 5 }]),
    );
    expect(r?.events.map((e) => e.art)).toEqual(["seite", "dauer"]);
  });

  it("deckelt die Zahl der Events", () => {
    const viele = Array.from({ length: MAX_EVENTS_PER_BATCH + 40 }, () => ({
      art: "seite", zeit: "x",
    }));
    expect(parseWireBatch(batch(viele))?.events).toHaveLength(MAX_EVENTS_PER_BATCH);
  });

  it("kürzt lange Strings, statt sie zu verwerfen", () => {
    const r = parseWireBatch(batch([{ art: "seite", zeit: "x", pfad: "/" + "a".repeat(900) }]));
    expect(r?.events[0].pfad).toHaveLength(MAX_STRING);
  });

  it("hält detail flach, klein und skalar", () => {
    const gross: Record<string, unknown> = { tief: { a: 1 }, liste: [1, 2] };
    for (let i = 0; i < 20; i++) gross[`k${i}`] = `v${i}`;
    const r = parseWireBatch(batch([{ art: "feature", zeit: "x", name: "x", detail: gross }]));
    const d = r!.events[0].detail!;
    expect(Object.keys(d).length).toBeLessThanOrEqual(12);
    expect(Object.values(d).every((v) => ["string", "number", "boolean"].includes(typeof v)))
      .toBe(true);
  });

  it("deckelt dauerMs und wirft negative oder unendliche Werte weg", () => {
    const r = parseWireBatch(batch([
      { art: "dauer", zeit: "x", dauerMs: MAX_DAUER_MS * 3 },
      { art: "dauer", zeit: "x", dauerMs: -5 },
      { art: "dauer", zeit: "x", dauerMs: Number.POSITIVE_INFINITY },
    ]));
    expect(r?.events.map((e) => e.dauerMs)).toEqual([MAX_DAUER_MS, undefined, undefined]);
  });

  it("schneidet die Query ab, falls doch einmal ein Pfad mit ? ankommt", () => {
    // Doppelter Boden zum Client-Guard: ein Suchbegriff darf über die URL nie
    // ins nutzerbezogene Journal geraten (Recherchegeheimnis).
    const r = parseWireBatch(batch([{ art: "seite", zeit: "x", pfad: "/pdf?q=Windpark" }]));
    expect(r?.events[0].pfad).toBe("/pdf");
  });
});


describe("sitzung", () => {
  it("übernimmt eine UUID-förmige PostHog-Sitzung und verwirft alles andere", () => {
    const sid = "0192a4b5-6c7d-7e8f-9a0b-1c2d3e4f5a6b";
    const b = parseWireBatch({ batch: "0192a4b5-6c7d-7e8f-9a0b-1c2d3e4f5a6c", erstellt: "", events: [
      { art: "seite", zeit: "", pfad: "/", sitzung: sid },
      { art: "seite", zeit: "", pfad: "/", sitzung: "<script>" },
    ] });
    expect(b?.events[0].sitzung).toBe(sid);
    expect(b?.events[1].sitzung).toBeUndefined();
  });
});
