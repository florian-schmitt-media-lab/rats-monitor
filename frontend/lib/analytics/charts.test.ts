import { describe, expect, it } from "vitest";
import { computeBars, barFraction, type VBarDims } from "./charts";

const DIMS: VBarDims = { height: 40, barWidth: 30, gap: 10 };

describe("computeBars", () => {
  it("gibt für leere Daten keine Balken und Inhaltsbreite 0", () => {
    expect(computeBars([], DIMS)).toEqual({ bars: [], maxValue: 0, contentWidth: 0 });
  });

  it("verwendet eine FESTE Balkenbreite (keine Streckung) und berechnet die Inhaltsbreite", () => {
    const { bars, contentWidth } = computeBars([1, 1], DIMS);
    expect(bars[0].width).toBe(30);
    expect(bars[1].width).toBe(30);
    // x = i * (barWidth + gap) = i * 40
    expect(bars[0].x).toBe(0);
    expect(bars[1].x).toBe(40);
    // Inhaltsbreite = 2*30 + 1*10 = 70
    expect(contentWidth).toBe(70);
  });

  it("ein einzelner Balken bleibt schmal (kein Füllen der Fläche)", () => {
    const { bars, contentWidth } = computeBars([8], DIMS);
    expect(bars[0].width).toBe(30);
    expect(contentWidth).toBe(30);
  });

  it("skaliert die Höhe auf den größten Wert und setzt die Balken auf die Grundlinie", () => {
    const { bars, maxValue } = computeBars([2, 4], DIMS);
    expect(maxValue).toBe(4);
    expect(bars[1].height).toBe(40);
    expect(bars[1].y).toBe(0);
    expect(bars[0].height).toBe(20);
    expect(bars[0].y).toBe(20);
  });

  it("verträgt eine reine Null-Serie (Höhe 0, unten sitzend)", () => {
    const { bars, maxValue } = computeBars([0], DIMS);
    expect(maxValue).toBe(0);
    expect(bars[0].height).toBe(0);
    expect(bars[0].y).toBe(40);
  });
});

describe("barFraction", () => {
  it("gibt value/max zurück", () => {
    expect(barFraction(5, 10)).toBe(0.5);
    expect(barFraction(10, 10)).toBe(1);
  });

  it("gibt 0 bei Maximum 0 (keine Division)", () => {
    expect(barFraction(0, 0)).toBe(0);
    expect(barFraction(3, 0)).toBe(0);
  });

  it("klemmt auf [0,1]", () => {
    expect(barFraction(-2, 10)).toBe(0);
    expect(barFraction(20, 10)).toBe(1);
  });
});
