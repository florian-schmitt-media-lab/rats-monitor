import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

// Produktion nimmt dasselbe Secret wie .env.local: ein Cookie für eine echte
// Adresse wäre dort ein Login als dieser Mensch (docs/zugang-und-login.md).
const SKRIPT = fileURLToPath(new URL("./abnahme-cookie.mjs", import.meta.url));
const lauf = (email: string) =>
  spawnSync(process.execPath, [SKRIPT, email], { encoding: "utf8" });

describe("abnahme-cookie.mjs", () => {
  it("stellt für eine echte Adresse kein Cookie aus", () => {
    const r = lauf("redakteur@redaktion.example");
    expect(r.status).not.toBe(0);
    expect(r.stdout).toBe("");
    expect(r.stderr).toMatch(/abnahme-/);
  });

  it("lässt sich nicht mit einem abnahme-Präfix mitten in der Adresse austricksen", () => {
    expect(lauf("redakteur+abnahme-x@redaktion.example").status).not.toBe(0);
    expect(lauf("x.abnahme-@redaktion.example").status).not.toBe(0);
  });
});
