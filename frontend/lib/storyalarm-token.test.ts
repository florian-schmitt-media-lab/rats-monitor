// Golden-Vektor: das Token stammt Zeichen für Zeichen aus
// `test_analytics_pseudonym.py` (dort erzeugt `analytics_pseudonym.storyalarm_token`
// es). Python signiert in der Storyalarm-Mail, TypeScript prüft in
// `/api/storyalarm/rueckmeldung`; dieser Vektor ist die Naht zwischen beiden.
import { createHmac } from "crypto";
import { describe, expect, it } from "vitest";
import { pruefeStoryalarmToken, rueckmeldungEntscheiden } from "./storyalarm-token";

const SECRET = "testgeheimnis-0123456789abcdef";
const GOLDEN =
  "eyJmIjoiZi0zYTljMWUwYjdkNDIiLCJ1Ijoia2Vpbl9mdW5kIiwiaCI6Ijk0M2E0YWNmODYyMzdmYjQ2OWYyOWJiM2FkNTFlMGE4ZmVlNjg5NmE3NmFiOWFlYmExYWVjNDEzODYxMTYxZDQiLCJuIjoiMGNjN2UzOWJkNTM5OGE5MyJ9.d78XKM4rD3thTq1SmgDfuHhWidGn_QXnuTldMkAeIvA";

function signiere(daten: unknown): string {
  const nutzlast = Buffer.from(JSON.stringify(daten)).toString("base64url");
  return `${nutzlast}.${createHmac("sha256", SECRET).update(`storyalarm:${nutzlast}`).digest("base64url")}`;
}

describe("pruefeStoryalarmToken", () => {
  it("liest das von Python signierte Golden-Token", () => {
    expect(pruefeStoryalarmToken(GOLDEN, SECRET)).toEqual({
      fund: "f-3a9c1e0b7d42",
      urteil: "kein_fund",
      schluessel: "943a4acf86237fb469f29bb3ad51e0a8fee6896a76ab9aeba1aec413861161d4",
      nutzer: "0cc7e39bd5398a93",
    });
  });

  it("verwirft Fälschung, fremdes Präfix, fehlendes Secret und kaputte Felder", () => {
    const [n, sig] = GOLDEN.split(".");
    // Letztes Zeichen gegen eines tauschen, das andere Datenbits trägt (A und B
    // unterscheiden sich im letzten Zeichen nur in Füllbits).
    const falsch = sig.at(-1) === "Q" ? "g" : "Q";
    expect(pruefeStoryalarmToken(`${n}.${sig.slice(0, -1)}${falsch}`, SECRET)).toBeNull();
    expect(pruefeStoryalarmToken(GOLDEN, "")).toBeNull();
    const klick = Buffer.from(JSON.stringify({ z: "/x" })).toString("base64url");
    const klickSig = createHmac("sha256", SECRET).update(`klick:${klick}`).digest("base64url");
    expect(pruefeStoryalarmToken(`${klick}.${klickSig}`, SECRET)).toBeNull();
    const h = "a".repeat(64);
    expect(pruefeStoryalarmToken(signiere({ f: "../x", u: "kein_fund", h, n: "p" }), SECRET)).toBeNull();
    expect(pruefeStoryalarmToken(signiere({ f: "f-3a9c1e0b7d42", u: "super", h, n: "p" }), SECRET)).toBeNull();
    expect(pruefeStoryalarmToken(signiere({ f: "f-3a9c1e0b7d42", u: "bekannt", h: "x/../y", n: "p" }), SECRET)).toBeNull();
  });
});

describe("rueckmeldungEntscheiden", () => {
  const echt = { secFetchUser: "?1", secFetchDest: "document" };

  it("schreibt bei echter Navigation und meldet das auf der Fundseite", () => {
    const e = rueckmeldungEntscheiden(GOLDEN, SECRET, echt);
    expect(e.schreiben).toBe(true);
    expect(e.ziel).toBe("/storyalarm/f-3a9c1e0b7d42?rm=kein_fund&rm_status=gespeichert");
  });

  it("schreibt bei Link-Scannern nicht, sondern fragt auf der Fundseite nach", () => {
    for (const k of [{}, { secFetchUser: null, secFetchDest: "document" }, { secFetchUser: "?1", secFetchDest: "iframe" }]) {
      const e = rueckmeldungEntscheiden(GOLDEN, SECRET, k);
      expect(e.schreiben).toBe(false);
      expect(e.ziel).toBe("/storyalarm/f-3a9c1e0b7d42?rm=kein_fund&rm_status=bestaetigen");
    }
  });

  it("leitet ein ungültiges Token nur auf die Liste, nie auf ein fremdes Ziel", () => {
    const e = rueckmeldungEntscheiden("https://boese.example", SECRET, echt);
    expect(e).toEqual({ schreiben: false, ziel: "/storyalarm", daten: null });
  });
});
