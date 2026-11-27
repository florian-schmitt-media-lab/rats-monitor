import { describe, it, expect } from "vitest";
import {
  type Annotation,
  distanceToSegment,
  isCommittable,
  moveAnnotation,
  hitTest,
} from "./annotate";

describe("distanceToSegment", () => {
  it("misst den senkrechten Abstand zu einem Segment", () => {
    // Segment auf der x-Achse von (0,0) nach (10,0); Punkt (5,3) → Abstand 3.
    expect(distanceToSegment({ x: 5, y: 3 }, { x: 0, y: 0 }, { x: 10, y: 0 })).toBeCloseTo(3);
  });

  it("misst den Abstand zum nächsten Endpunkt jenseits des Segments", () => {
    // Punkt (13,0) liegt hinter dem Ende (10,0) → Abstand 3.
    expect(distanceToSegment({ x: 13, y: 0 }, { x: 0, y: 0 }, { x: 10, y: 0 })).toBeCloseTo(3);
  });

  it("behandelt ein entartetes Segment (Punkt) als Punktabstand", () => {
    expect(distanceToSegment({ x: 3, y: 4 }, { x: 0, y: 0 }, { x: 0, y: 0 })).toBeCloseTo(5);
  });
});

describe("isCommittable", () => {
  it("verwirft zu kurze Pfeile (versehentliche Klicks)", () => {
    const tiny: Annotation = { type: "arrow", id: "1", start: { x: 0, y: 0 }, end: { x: 3, y: 4 }, color: "#f00" };
    expect(isCommittable(tiny)).toBe(false); // Länge 5 < 10
  });
  it("behält ausreichend lange Pfeile", () => {
    const ok: Annotation = { type: "arrow", id: "1", start: { x: 0, y: 0 }, end: { x: 30, y: 40 }, color: "#f00" };
    expect(isCommittable(ok)).toBe(true);
  });
  it("verwirft winzige Kreise und Rechtecke", () => {
    expect(isCommittable({ type: "circle", id: "1", center: { x: 0, y: 0 }, radius: 3, color: "#f00" })).toBe(false);
    expect(isCommittable({ type: "rect", id: "1", start: { x: 0, y: 0 }, end: { x: 4, y: 4 }, color: "#f00" })).toBe(false);
  });
  it("behält ausreichend große Rechtecke", () => {
    expect(isCommittable({ type: "rect", id: "1", start: { x: 0, y: 0 }, end: { x: 40, y: 20 }, color: "#f00" })).toBe(true);
  });
  it("verwirft Freihand-Kritzel mit zu wenigen Punkten", () => {
    expect(isCommittable({ type: "freehand", id: "1", points: [{ x: 0, y: 0 }, { x: 1, y: 1 }], color: "#f00" })).toBe(false);
  });
  it("behält Text mit Inhalt", () => {
    expect(isCommittable({ type: "text", id: "1", position: { x: 0, y: 0 }, text: "Hi", color: "#f00" })).toBe(true);
    expect(isCommittable({ type: "text", id: "1", position: { x: 0, y: 0 }, text: "  ", color: "#f00" })).toBe(false);
  });
});

describe("moveAnnotation", () => {
  it("verschiebt einen Pfeil um dx/dy (Start und Ende)", () => {
    const a: Annotation = { type: "arrow", id: "1", start: { x: 1, y: 2 }, end: { x: 3, y: 4 }, color: "#f00" };
    expect(moveAnnotation(a, 10, 20)).toEqual({
      type: "arrow", id: "1", start: { x: 11, y: 22 }, end: { x: 13, y: 24 }, color: "#f00",
    });
  });
  it("verschiebt ein Rechteck um dx/dy", () => {
    const a: Annotation = { type: "rect", id: "1", start: { x: 0, y: 0 }, end: { x: 5, y: 5 }, color: "#f00" };
    expect(moveAnnotation(a, -2, 3)).toEqual({
      type: "rect", id: "1", start: { x: -2, y: 3 }, end: { x: 3, y: 8 }, color: "#f00",
    });
  });
  it("verschiebt alle Punkte eines Freihand-Strichs", () => {
    const a: Annotation = { type: "freehand", id: "1", points: [{ x: 0, y: 0 }, { x: 2, y: 2 }], color: "#f00" };
    expect(moveAnnotation(a, 1, 1)).toEqual({
      type: "freehand", id: "1", points: [{ x: 1, y: 1 }, { x: 3, y: 3 }], color: "#f00",
    });
  });
  it("lässt das Original unverändert (rein, kein Mutieren)", () => {
    const a: Annotation = { type: "circle", id: "1", center: { x: 0, y: 0 }, radius: 5, color: "#f00" };
    moveAnnotation(a, 5, 5);
    expect(a.center).toEqual({ x: 0, y: 0 });
  });
});

describe("hitTest", () => {
  const measure = (t: string) => t.length * 10; // deterministische Textbreite für Tests
  it("findet ein Rechteck, dessen Rand nahe am Punkt liegt", () => {
    const rect: Annotation = { type: "rect", id: "r", start: { x: 0, y: 0 }, end: { x: 100, y: 50 }, color: "#f00" };
    // Punkt knapp neben der oberen Kante.
    expect(hitTest([rect], { x: 50, y: 2 }, 5, measure)?.id).toBe("r");
  });
  it("liefert null, wenn nichts in Reichweite ist", () => {
    const circle: Annotation = { type: "circle", id: "c", center: { x: 0, y: 0 }, radius: 5, color: "#f00" };
    expect(hitTest([circle], { x: 100, y: 100 }, 5, measure)).toBeNull();
  });
  it("bevorzugt die zuletzt gezeichnete (oberste) Annotation bei Überlappung", () => {
    const a: Annotation = { type: "circle", id: "unten", center: { x: 0, y: 0 }, radius: 20, color: "#f00" };
    const b: Annotation = { type: "circle", id: "oben", center: { x: 0, y: 0 }, radius: 20, color: "#00f" };
    expect(hitTest([a, b], { x: 0, y: 0 }, 5, measure)?.id).toBe("oben");
  });
});
