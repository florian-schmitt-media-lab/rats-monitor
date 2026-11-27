import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/error-reporting/server-reporter", () => ({ reportServerError: vi.fn() }));

import { getPerson } from "./personen-data";
import { getEntity } from "./entities-data";

/**
 * Seit die Detailseiten ISR sind (lib/detailseiten-isr.test.ts), wird ein
 * `notFound()` 300 s lang für alle ausgeliefert. „Konnte nicht laden" darf
 * deshalb auf der Seite nicht wie „gibt es nicht" aussehen: im strikten Modus
 * wirft der Loader, ein geworfener Render wird nicht gecacht.
 */
function antworte(status: number, body: unknown = {}) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));
}

afterEach(() => vi.unstubAllGlobals());

describe.each([
  ["getPerson", getPerson, "p-abcdef12"],
  ["getEntity", getEntity, "e-0123456789ab"],
] as const)("%s", (_name, laden, id) => {
  it("404 heißt auch strikt: gibt es nicht", async () => {
    antworte(404);
    await expect(laden(id, { strikt: true })).resolves.toBeNull();
  });

  it("ein Ladefehler wirft im strikten Modus", async () => {
    antworte(503);
    await expect(laden(id, { strikt: true })).rejects.toThrow(/503/);
  });

  it("ohne strikt bleibt der stille Rückfall auf null", async () => {
    antworte(503);
    await expect(laden(id)).resolves.toBeNull();
  });
});
