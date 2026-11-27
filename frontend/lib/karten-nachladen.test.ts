import { describe, it, expect } from "vitest";
import { listenStand, mehrKarten, KARTEN_START, KARTEN_SCHRITT, KARTEN_MAX } from "./karten-nachladen";

describe("listenStand", () => {
  it("rendert am Anfang nur den ersten Schwung, nicht die ganze Trefferliste", () => {
    const stand = listenStand(4065, KARTEN_START);
    expect(stand.karten).toBe(KARTEN_START);
  });
});

describe("listenStand — kurze Trefferliste", () => {
  it("zeigt weniger Treffer als der Schwung komplett und laedt nichts nach", () => {
    const stand = listenStand(12, KARTEN_START);
    expect(stand.karten).toBe(12);
    expect(stand.nachladen).toBe(false);
  });

  it("laedt nach, solange noch Karten fehlen", () => {
    expect(listenStand(4065, KARTEN_START).nachladen).toBe(true);
  });
});

describe("listenStand — harte Obergrenze", () => {
  it("rendert nie mehr als KARTEN_MAX, egal wie weit gescrollt wurde", () => {
    const stand = listenStand(4065, KARTEN_MAX + 300);
    expect(stand.karten).toBe(KARTEN_MAX);
  });

  it("hoert an der Obergrenze auf nachzuladen", () => {
    expect(listenStand(4065, KARTEN_MAX).nachladen).toBe(false);
    expect(listenStand(4065, KARTEN_MAX - 1).nachladen).toBe(true);
  });
});

describe("listenStand — Ueberlauf-Hinweis", () => {
  it("schweigt, solange noch Karten nachkommen", () => {
    expect(listenStand(4065, KARTEN_START).ueberlauf).toBe(0);
  });

  it("nennt den Rest erst, wenn die Obergrenze erreicht ist", () => {
    expect(listenStand(4065, KARTEN_MAX).ueberlauf).toBe(4065 - KARTEN_MAX);
  });

  it("schweigt, wenn alle Treffer gerendert sind", () => {
    expect(listenStand(12, KARTEN_START).ueberlauf).toBe(0);
    expect(listenStand(KARTEN_MAX, KARTEN_MAX).ueberlauf).toBe(0);
  });
});

describe("mehrKarten", () => {
  it("legt einen weiteren Schwung nach", () => {
    expect(mehrKarten(KARTEN_START)).toBe(KARTEN_START + KARTEN_SCHRITT);
  });

  it("waechst nie ueber die Obergrenze hinaus, auch bei wiederholtem Feuern", () => {
    let s = KARTEN_START;
    for (let i = 0; i < 100; i++) s = mehrKarten(s);
    expect(s).toBe(KARTEN_MAX);
  });
});

describe("listenStand — leere Trefferliste", () => {
  it("rendert nichts, laedt nichts nach und meldet keinen Rest", () => {
    expect(listenStand(0, KARTEN_START)).toEqual({
      karten: 0,
      nachladen: false,
      ueberlauf: 0,
    });
  });
});
