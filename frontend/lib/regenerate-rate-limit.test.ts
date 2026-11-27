// Kostenbremse der Regenerierung: pro eingeloggtem Nutzer (E-Mail) höchstens
// N OpenAI-Aufrufe pro Stunde. Zeit ist injizierbar (deterministische Tests).
import { beforeEach, describe, expect, it } from "vitest";
import {
  MAX_PER_WINDOW,
  consumeRegenerateLimit,
  resetRegenerateLimit,
} from "./regenerate-rate-limit";

const T0 = 1_800_000_000_000;

describe("consumeRegenerateLimit", () => {
  beforeEach(() => resetRegenerateLimit());

  it("erlaubt bis zu MAX_PER_WINDOW Aufrufe, blockt danach mit retryAfterSec", () => {
    for (let i = 0; i < MAX_PER_WINDOW; i++) {
      expect(consumeRegenerateLimit("a@redaktion.example", T0 + i).allowed).toBe(true);
    }
    const blocked = consumeRegenerateLimit("a@redaktion.example", T0 + MAX_PER_WINDOW);
    expect(blocked.allowed).toBe(false);
    if (!blocked.allowed) expect(blocked.retryAfterSec).toBeGreaterThan(0);
  });

  it("zählt pro E-Mail getrennt", () => {
    for (let i = 0; i < MAX_PER_WINDOW; i++) consumeRegenerateLimit("a@redaktion.example", T0);
    expect(consumeRegenerateLimit("b@redaktion.example", T0).allowed).toBe(true);
  });

  it("gibt das Kontingent nach Ablauf des Fensters wieder frei", () => {
    for (let i = 0; i < MAX_PER_WINDOW + 1; i++) consumeRegenerateLimit("a@redaktion.example", T0);
    const later = T0 + 61 * 60 * 1000; // > 1h
    expect(consumeRegenerateLimit("a@redaktion.example", later).allowed).toBe(true);
  });
});
