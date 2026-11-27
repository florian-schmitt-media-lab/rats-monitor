import { expect, test } from "vitest";
import { halbrund, mehrheitsSatz } from "./rat-ansicht";

test("halbrund: ein Punkt je Sitz, von links nach rechts, alle in der oberen Hälfte", () => {
  for (const n of [1, 7, 50, 72]) {
    const p = halbrund(n);
    expect(p).toHaveLength(n);
    expect(p.every((q) => q.y <= 0.0001 && Math.abs(q.x) <= 1.0001)).toBe(true);
    const winkel = p.map((q) => Math.atan2(-q.y, q.x));
    expect([...winkel].sort((a, b) => b - a)).toEqual(winkel);
  }
  expect(halbrund(0)).toEqual([]);
});

test("Mehrheitssatz: größte Fraktion und absolute Mehrheit", () => {
  expect(
    mehrheitsSatz([{ key: "CDU", label: "CDU", sitze: 15 }, { key: "SPD", label: "SPD", sitze: 11 }], 50),
  ).toEqual({ fett: "Größte Fraktion ist CDU mit 15 von 50 Sitzen.", rest: "Für eine absolute Mehrheit braucht es 26 Stimmen, keine Fraktion hat sie allein." });
  expect(mehrheitsSatz([{ key: "CDU", label: "CDU", sitze: 14 }], 26)?.rest).toBe(
    "Für eine absolute Mehrheit braucht es 14 Stimmen, CDU hat sie allein.",
  );
  expect(mehrheitsSatz([], 0)).toBeNull();
});
