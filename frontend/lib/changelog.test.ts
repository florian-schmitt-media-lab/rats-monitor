import { existsSync } from "node:fs";
import { join } from "node:path";
import { describe, it, expect } from "vitest";
import {
  CHANGELOG,
  hasUnread,
  latestChangelogDate,
  parseSeenDate,
  type ChangelogEntry,
} from "./changelog";

const entry = (date: string): ChangelogEntry => ({
  date,
  title: "Titel",
  items: ["Punkt"],
});

describe("latestChangelogDate", () => {
  it("liefert das jüngste Datum, unabhängig von der Array-Reihenfolge", () => {
    expect(
      latestChangelogDate([entry("2026-07-01"), entry("2026-07-09"), entry("2026-06-30")]),
    ).toBe("2026-07-09");
  });

  it("liefert null für ein leeres Changelog", () => {
    expect(latestChangelogDate([])).toBeNull();
  });
});

describe("hasUnread", () => {
  const entries = [entry("2026-07-01"), entry("2026-07-09")];

  it("ist true, wenn noch nie etwas gesehen wurde (Erstbesuch)", () => {
    expect(hasUnread(entries, null)).toBe(true);
  });

  it("ist true, wenn ein Eintrag jünger ist als der zuletzt gesehene Stand", () => {
    expect(hasUnread(entries, "2026-07-01")).toBe(true);
  });

  it("ist false, wenn der jüngste Eintrag bereits gesehen wurde", () => {
    expect(hasUnread(entries, "2026-07-09")).toBe(false);
    expect(hasUnread(entries, "2026-07-10")).toBe(false);
  });

  it("ist false bei leerem Changelog, auch beim Erstbesuch", () => {
    expect(hasUnread([], null)).toBe(false);
  });
});

describe("CHANGELOG-Screenshots", () => {
  // Kaputte Bildpfade fallen sonst erst im deployten Panel auf: jedes im
  // Changelog referenzierte Bild muss als Datei unter public/ liegen und
  // einen Alt-Text tragen.
  const alleBilder = CHANGELOG.flatMap((e) => e.images ?? []);

  it("jedes Bild liegt als Datei unter public/ und hat einen Alt-Text", () => {
    for (const img of alleBilder) {
      expect(img.src.startsWith("/"), `src muss absolut sein: ${img.src}`).toBe(true);
      expect(
        existsSync(join(__dirname, "..", "public", img.src)),
        `fehlende Datei für ${img.src}`,
      ).toBe(true);
      expect(img.alt.trim().length, `leerer Alt-Text bei ${img.src}`).toBeGreaterThan(0);
    }
  });
});

describe("parseSeenDate", () => {
  it("akzeptiert ein ISO-Datum aus dem Storage", () => {
    expect(parseSeenDate("2026-07-09")).toBe("2026-07-09");
  });

  it("verwirft fehlende oder kaputte Werte als null (= nie gesehen)", () => {
    expect(parseSeenDate(null)).toBeNull();
    expect(parseSeenDate(undefined)).toBeNull();
    expect(parseSeenDate("")).toBeNull();
    expect(parseSeenDate("gestern")).toBeNull();
    expect(parseSeenDate("09.07.2026")).toBeNull();
  });
});
