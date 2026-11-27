// Tests für den In-Memory-Login-Rate-Limiter. Deterministisch über fake timers,
// je Test eine eigene IP (der Modul-State ist ein Modul-lokales Map).

import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { checkRateLimit, recordFailedAttempt, clearAttempts } from "./rate-limit";

const WINDOW_MS = 15 * 60 * 1000;
const MAX_ATTEMPTS = 10;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(0);
});
afterEach(() => {
  vi.useRealTimers();
});

describe("rate-limit", () => {
  it("erlaubt unterhalb des Limits", () => {
    const ip = "ip-under";
    for (let i = 0; i < MAX_ATTEMPTS - 1; i++) recordFailedAttempt(ip);
    expect(checkRateLimit(ip).allowed).toBe(true);
  });

  it("blockt genau am Limit mit korrektem retryAfterSec", () => {
    const ip = "ip-at-limit";
    for (let i = 0; i < MAX_ATTEMPTS; i++) recordFailedAttempt(ip);
    const res = checkRateLimit(ip);
    expect(res.allowed).toBe(false);
    // Fenster gerade eröffnet (t=0) → volle 15 Min = 900 s.
    expect(res.retryAfterSec).toBe(WINDOW_MS / 1000);
  });

  it("setzt nach Ablauf des Fensters zurück", () => {
    const ip = "ip-expiry";
    for (let i = 0; i < MAX_ATTEMPTS; i++) recordFailedAttempt(ip);
    expect(checkRateLimit(ip).allowed).toBe(false);

    vi.setSystemTime(WINDOW_MS + 1); // Fenster abgelaufen
    expect(checkRateLimit(ip).allowed).toBe(true);
  });

  it("startet nach Ablauf einen frischen Zähler (recordFailedAttempt resettet)", () => {
    const ip = "ip-refresh";
    for (let i = 0; i < MAX_ATTEMPTS; i++) recordFailedAttempt(ip);
    vi.setSystemTime(WINDOW_MS + 1);
    recordFailedAttempt(ip); // erster Versuch im neuen Fenster
    const res = checkRateLimit(ip);
    expect(res.allowed).toBe(true);
  });

  it("clearAttempts hebt die Sperre sofort auf", () => {
    const ip = "ip-clear";
    for (let i = 0; i < MAX_ATTEMPTS; i++) recordFailedAttempt(ip);
    expect(checkRateLimit(ip).allowed).toBe(false);
    clearAttempts(ip);
    expect(checkRateLimit(ip).allowed).toBe(true);
  });
});
