import { describe, it, expect } from "vitest";
import {
  newFeedbackId,
  isValidFeedbackId,
  feedbackJsonKey,
  screenshotObjectKey,
  screenshotContentType,
  buildStoredFeedback,
  buildSummaryRegenerationMessage,
  sortByReceivedAtDesc,
  sortOpenFirst,
  summaryAnlass,
  summaryProtokoll,
} from "./feedback-record";
import type { StoredFeedback } from "./feedback-record";
import type { FeedbackPayload } from "./feedback-email";

describe("newFeedbackId", () => {
  it("baut die ID aus now(base36)-rand", () => {
    // now = 1_000_000 → (1000000).toString(36) === "lfls"
    expect(newFeedbackId(1_000_000, "abc123")).toBe("lfls-abc123");
  });

  it("übernimmt den rand-Teil unverändert", () => {
    expect(newFeedbackId(0, "XY_-Z")).toBe("0-XY_-Z");
  });
});

describe("isValidFeedbackId", () => {
  it("akzeptiert eine generierte ID und eine rohe UUID", () => {
    expect(isValidFeedbackId(newFeedbackId(1_000_000, "abc123"))).toBe(true);
    expect(isValidFeedbackId("550e8400-e29b-41d4-a716-446655440000")).toBe(true);
  });

  it("weist Path-Traversal, Separatoren und Sonderzeichen ab", () => {
    expect(isValidFeedbackId("")).toBe(false);
    expect(isValidFeedbackId("../secret")).toBe(false);
    expect(isValidFeedbackId("a/b")).toBe(false);
    expect(isValidFeedbackId("a.json")).toBe(false);
    expect(isValidFeedbackId("a b")).toBe(false);
    expect(isValidFeedbackId("a".repeat(129))).toBe(false);
  });

  it("weist Nicht-Strings ab", () => {
    expect(isValidFeedbackId(123)).toBe(false);
    expect(isValidFeedbackId(null)).toBe(false);
    expect(isValidFeedbackId(undefined)).toBe(false);
    expect(isValidFeedbackId({})).toBe(false);
  });
});

describe("feedbackJsonKey", () => {
  it("baut den JSON-Object-Key unter dem feedback/-Prefix", () => {
    expect(feedbackJsonKey("lfls-abc123")).toBe("feedback/lfls-abc123.json");
  });
});

describe("screenshotObjectKey", () => {
  it("hängt die Endung an den feedback/-Object-Key", () => {
    expect(screenshotObjectKey("lfls-abc123", "png")).toBe("feedback/lfls-abc123.png");
    expect(screenshotObjectKey("lfls-abc123", "jpeg")).toBe("feedback/lfls-abc123.jpeg");
    expect(screenshotObjectKey("lfls-abc123", "webp")).toBe("feedback/lfls-abc123.webp");
  });
});

describe("screenshotContentType", () => {
  it("mappt die Endung auf den passenden MIME-Type", () => {
    expect(screenshotContentType("png")).toBe("image/png");
    expect(screenshotContentType("jpeg")).toBe("image/jpeg");
    expect(screenshotContentType("webp")).toBe("image/webp");
  });
});

describe("buildStoredFeedback", () => {
  const payload: FeedbackPayload = {
    message: "Der Filter ist kaputt",
    name: "Redakteurin",
    email: "r@example.org",
    hasScreenshot: true,
    url: "https://example.org/x",
    filters: ["Stadt: Melle"],
    counts: { shown: 3, total: 42 },
  };

  it("kopiert die Payload-Felder durch und setzt id/receivedAt/screenshotExt", () => {
    const stored = buildStoredFeedback(payload, {
      id: "lfls-abc123",
      receivedAt: "2026-07-03T18:00:00.000Z",
      screenshotExt: "webp",
    });
    expect(stored.message).toBe("Der Filter ist kaputt");
    expect(stored.name).toBe("Redakteurin");
    expect(stored.counts).toEqual({ shown: 3, total: 42 });
    expect(stored.id).toBe("lfls-abc123");
    expect(stored.receivedAt).toBe("2026-07-03T18:00:00.000Z");
    expect(stored.screenshotExt).toBe("webp");
  });

  it("mutiert die Eingabe nicht", () => {
    const clone = structuredClone(payload);
    buildStoredFeedback(payload, { id: "x", receivedAt: "2026-01-01T00:00:00.000Z" });
    expect(payload).toEqual(clone);
  });

  it("lässt screenshotExt weg, wenn keine Endung übergeben wurde", () => {
    const stored = buildStoredFeedback(payload, {
      id: "x",
      receivedAt: "2026-01-01T00:00:00.000Z",
    });
    expect(stored).not.toHaveProperty("screenshotExt");
  });
});

describe("sortByReceivedAtDesc", () => {
  const rec = (id: string, receivedAt: string): StoredFeedback => ({
    message: id,
    id,
    receivedAt,
  });

  it("sortiert neueste zuerst", () => {
    const list = [
      rec("a", "2026-01-01T00:00:00.000Z"),
      rec("b", "2026-03-01T00:00:00.000Z"),
      rec("c", "2026-02-01T00:00:00.000Z"),
    ];
    expect(sortByReceivedAtDesc(list).map((r) => r.id)).toEqual(["b", "c", "a"]);
  });

  it("ist bei gleichem Timestamp stabil (Eingabereihenfolge erhalten)", () => {
    const list = [
      rec("x", "2026-01-01T00:00:00.000Z"),
      rec("y", "2026-01-01T00:00:00.000Z"),
      rec("z", "2026-01-01T00:00:00.000Z"),
    ];
    expect(sortByReceivedAtDesc(list).map((r) => r.id)).toEqual(["x", "y", "z"]);
  });

  it("mutiert die Eingabe nicht", () => {
    const list = [
      rec("a", "2026-01-01T00:00:00.000Z"),
      rec("b", "2026-03-01T00:00:00.000Z"),
    ];
    const before = list.map((r) => r.id);
    sortByReceivedAtDesc(list);
    expect(list.map((r) => r.id)).toEqual(before);
  });
});

describe("sortOpenFirst", () => {
  const rec = (id: string, receivedAt: string, handledAt?: string): StoredFeedback =>
    handledAt ? { message: id, id, receivedAt, handledAt } : { message: id, id, receivedAt };

  it("stellt offene vor behandelte, beide Gruppen neueste zuerst", () => {
    const list = [
      rec("alt-offen", "2026-01-01T00:00:00.000Z"),
      rec("neu-erledigt", "2026-05-01T00:00:00.000Z", "2026-05-02T00:00:00.000Z"),
      rec("neu-offen", "2026-04-01T00:00:00.000Z"),
      rec("alt-erledigt", "2026-02-01T00:00:00.000Z", "2026-06-01T00:00:00.000Z"),
    ];
    expect(sortOpenFirst(list).map((r) => r.id)).toEqual([
      "neu-offen",
      "alt-offen",
      "neu-erledigt",
      "alt-erledigt",
    ]);
  });
});

describe("buildSummaryRegenerationMessage", () => {
  it("baut den Protokoll-Text mit alt/neu/Feedback-Blöcken", () => {
    const msg = buildSummaryRegenerationMessage({
      vorlageId: "lkos:3990",
      betreff: "Managementkonzept Asiatische Hornisse",
      oldSummary: "ALTE FASSUNG",
      newSummary: "NEUE FASSUNG",
      feedback: "Bitte kürzer.",
    });
    expect(msg).toContain("Kurzzusammenfassung neu generiert");
    expect(msg).toContain("lkos:3990");
    expect(msg).toContain("Managementkonzept Asiatische Hornisse");
    expect(msg).toContain("--- Alte Zusammenfassung ---\nALTE FASSUNG");
    expect(msg).toContain("--- Neue Zusammenfassung ---\nNEUE FASSUNG");
    expect(msg).toContain("--- Nutzer-Feedback ---\nBitte kürzer.");
  });

  it("zeigt '(leer)' wenn kein Feedback eingegeben wurde", () => {
    const msg = buildSummaryRegenerationMessage({
      vorlageId: "lkos:1",
      betreff: null,
      oldSummary: "A",
      newSummary: "B",
      feedback: "",
    });
    expect(msg).toContain("--- Nutzer-Feedback ---\n(leer)");
    expect(msg).toContain("lkos:1");
  });
});

describe("summaryAnlass", () => {
  it("wertet eine fehlende Zusammenfassung als Erst-Erstellung", () => {
    expect(summaryAnlass(undefined)).toBe("erstellung");
    expect(summaryAnlass("")).toBe("erstellung");
  });

  // Gleiche Regel wie build_summaries._has_summary: reiner Leerraum zaehlt
  // nicht als vorhandene Zusammenfassung.
  it("wertet reinen Leerraum als Erst-Erstellung", () => {
    expect(summaryAnlass("  \n ")).toBe("erstellung");
  });

  it("wertet vorhandenen Text als Neuerstellung", () => {
    expect(summaryAnlass("ALTE FASSUNG")).toBe("neuerstellung");
  });
});

describe("summaryProtokoll", () => {
  it("protokolliert eine Neuerstellung wie bisher mit alt/neu/Feedback", () => {
    const p = summaryProtokoll({
      vorlageId: "lkos:3990",
      betreff: "Managementkonzept Asiatische Hornisse",
      oldSummary: "ALTE FASSUNG",
      newSummary: "NEUE FASSUNG",
      feedback: "Bitte kürzer.",
    });
    expect(p.type).toBe("summary-regeneration");
    expect(p.message).toContain("Kurzzusammenfassung neu generiert");
    expect(p.message).toContain("--- Alte Zusammenfassung ---\nALTE FASSUNG");
    expect(p.message).toContain("--- Nutzer-Feedback ---\nBitte kürzer.");
  });

  // Beim ersten Mal gibt es keine Vorgaengerfassung und (laut Vorgabe) auch
  // kein Feedback-Feld. Beide Bloecke wegzulassen ist ehrlicher, als sie leer
  // hinzuschreiben — in /feedback stuenden sonst zwei Rubriken ohne Inhalt.
  it("protokolliert eine Erst-Erstellung ohne Alt- und ohne Feedback-Block", () => {
    const p = summaryProtokoll({
      vorlageId: "musterstadt:9100185",
      betreff: "Abschluss öffentlich-rechtliche Vereinbarung",
      oldSummary: undefined,
      newSummary: "NEUE FASSUNG",
      feedback: "",
    });
    expect(p.type).toBe("summary-erstellung");
    expect(p.message).toContain("Kurzzusammenfassung erstmals erstellt");
    expect(p.message).toContain("musterstadt:9100185");
    expect(p.message).toContain("Abschluss öffentlich-rechtliche Vereinbarung");
    expect(p.message).toContain("NEUE FASSUNG");
    expect(p.message).not.toContain("--- Alte Zusammenfassung ---");
    expect(p.message).not.toContain("--- Nutzer-Feedback ---");
  });

  it("kommt bei der Erst-Erstellung auch ohne Betreff aus", () => {
    const p = summaryProtokoll({
      vorlageId: "musterstadt:1",
      betreff: null,
      oldSummary: undefined,
      newSummary: "N",
      feedback: "",
    });
    expect(p.message).toContain("Kurzzusammenfassung erstmals erstellt (musterstadt:1)");
  });
});
