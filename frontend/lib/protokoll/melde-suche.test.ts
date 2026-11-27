import { describe, it, expect, vi } from "vitest";
import { meldeSucheMit } from "./melde-suche";

describe("meldeSucheMit", () => {
  it("meldet Begriff und Trefferzahl", async () => {
    const rufe = vi.fn().mockResolvedValue(undefined);

    await meldeSucheMit(rufe, "  Windpark  ", 12);

    expect(rufe).toHaveBeenCalledWith("/api/suchbegriff", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ begriff: "Windpark", treffer: 12 }),
      keepalive: true,
    });
  });

  it("schweigt bei leerem Begriff, statt eine leere Meldung zu schicken", async () => {
    const rufe = vi.fn();
    await meldeSucheMit(rufe, "   ", 0);
    expect(rufe).not.toHaveBeenCalled();
  });

  it("verschluckt jeden Fehler — Telemetrie darf die Suche nie stoeren", async () => {
    const rufe = vi.fn().mockRejectedValue(new Error("offline"));
    await expect(meldeSucheMit(rufe, "Windpark", 1)).resolves.toBeUndefined();
  });
});
