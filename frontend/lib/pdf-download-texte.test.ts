import { describe, it, expect } from "vitest";
import { downloadLabel, downloadStatus } from "./pdf-download-texte";

describe("downloadLabel", () => {
  it("benennt die beiden Knöpfe unterscheidbar", () => {
    expect(downloadLabel("original", "idle", false)).toBe("PDF speichern");
    expect(downloadLabel("markiert", "idle", false)).toBe("Mit Markierungen speichern");
  });

  it("sagt beim Warten, woran gerade gearbeitet wird", () => {
    expect(downloadLabel("original", "loading", true)).toBe("PDF wird vorbereitet …");
    expect(downloadLabel("markiert", "loading", true)).toBe(
      "Markierungen werden eingezeichnet …"
    );
  });

  it("wechselt die Beschriftung erst, wenn es wirklich dauert", () => {
    // Sonst flackert der Knopf bei jedem der 99 % schnellen Downloads.
    expect(downloadLabel("markiert", "loading", false)).toBe("Mit Markierungen speichern");
  });
});

describe("downloadStatus", () => {
  it("schweigt im Normalfall", () => {
    expect(downloadStatus("idle", false, "text", "markiert")).toBe("");
    expect(downloadStatus("idle", false, "icon", "original")).toBe("");
  });

  it("meldet den Fehlschlag", () => {
    expect(downloadStatus("error", false, "text", "original")).toBe(
      "Download fehlgeschlagen"
    );
  });

  it("sagt beim Ersatz-Download ehrlich, was fehlt", () => {
    expect(downloadStatus("ersatz", false, "text", "markiert")).toBe(
      "Markierungen nicht möglich – Original gespeichert"
    );
  });

  it("trägt den Ladehinweis nur in der Icon-Variante", () => {
    // In der Text-Variante steht er schon auf dem Knopf; doppelt wäre er Lärm.
    expect(downloadStatus("loading", true, "icon", "markiert")).toBe(
      "Markierungen werden eingezeichnet …"
    );
    expect(downloadStatus("loading", true, "text", "markiert")).toBe("");
  });
});
