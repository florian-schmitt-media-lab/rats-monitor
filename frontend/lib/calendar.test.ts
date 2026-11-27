import { describe, it, expect } from "vitest";
import {
  shiftMonth,
  monthMatrix,
  applyRangeClick,
  rangeMark,
  formatBoundary,
  formatRangeLabel,
  monthTitle,
  initialView,
} from "./calendar";

// month ist 0-basiert (0 = Januar), wie JS Date und date-presets.ts.

describe("shiftMonth", () => {
  it("springt einen Monat vor und zurueck (‹ ›)", () => {
    expect(shiftMonth({ year: 2021, month: 5 }, 1)).toEqual({ year: 2021, month: 6 });
    expect(shiftMonth({ year: 2021, month: 5 }, -1)).toEqual({ year: 2021, month: 4 });
  });

  it("ueberschreitet die Jahresgrenze beim Monatsschritt", () => {
    expect(shiftMonth({ year: 2021, month: 11 }, 1)).toEqual({ year: 2022, month: 0 });
    expect(shiftMonth({ year: 2021, month: 0 }, -1)).toEqual({ year: 2020, month: 11 });
  });

  it("springt ein ganzes Jahr vor und zurueck (« »), Monat bleibt gleich", () => {
    expect(shiftMonth({ year: 2021, month: 5 }, 12)).toEqual({ year: 2022, month: 5 });
    expect(shiftMonth({ year: 2021, month: 5 }, -12)).toEqual({ year: 2020, month: 5 });
    // 12 Jahre zurueck (Archiv-Tiefe) in einem Rutsch
    expect(shiftMonth({ year: 2026, month: 2 }, -12 * 12)).toEqual({ year: 2014, month: 2 });
  });
});

describe("monthMatrix", () => {
  it("baut Juni 2021 Montag-erst mit fuehrenden/nachlaufenden Tagen", () => {
    // 1.6.2021 war ein Dienstag -> erste Zeile beginnt Mo 31.5.
    const weeks = monthMatrix(2021, 5);
    expect(weeks.every((w) => w.length === 7)).toBe(true);
    expect(weeks[0][0]).toEqual({ iso: "2021-05-31", day: 31, inMonth: false });
    expect(weeks[0][1]).toEqual({ iso: "2021-06-01", day: 1, inMonth: true });
    // letzter Tag 30.6. (Mi) -> Zeile laeuft bis So 4.7.
    const last = weeks[weeks.length - 1][6];
    expect(last).toEqual({ iso: "2021-07-04", day: 4, inMonth: false });
    // genau 30 Tage im Monat
    expect(weeks.flat().filter((c) => c.inMonth).length).toBe(30);
  });

  it("hat keine fuehrenden Fremdtage, wenn der Monat auf Montag beginnt", () => {
    // 1.11.2021 war ein Montag.
    const weeks = monthMatrix(2021, 10);
    expect(weeks[0][0]).toEqual({ iso: "2021-11-01", day: 1, inMonth: true });
  });

  it("kennt den Schalttag (Februar 2020 hat 29 Tage)", () => {
    expect(monthMatrix(2020, 1).flat().filter((c) => c.inMonth).length).toBe(29);
    expect(monthMatrix(2021, 1).flat().filter((c) => c.inMonth).length).toBe(28);
  });
});

describe("applyRangeClick", () => {
  it("erster Klick setzt Von, Bis bleibt offen", () => {
    expect(applyRangeClick("2021-06-10", "", "")).toEqual({ mfrom: "2021-06-10", mto: "" });
  });

  it("zweiter Klick nach Von schliesst den Bereich (Bis)", () => {
    expect(applyRangeClick("2021-06-20", "2021-06-10", "")).toEqual({
      mfrom: "2021-06-10",
      mto: "2021-06-20",
    });
  });

  it("Klick auf denselben Tag ergibt einen Ein-Tages-Bereich", () => {
    expect(applyRangeClick("2021-06-10", "2021-06-10", "")).toEqual({
      mfrom: "2021-06-10",
      mto: "2021-06-10",
    });
  });

  it("zweiter Klick vor Von zieht den Start nach vorn (Bis bleibt offen)", () => {
    expect(applyRangeClick("2021-06-05", "2021-06-10", "")).toEqual({
      mfrom: "2021-06-05",
      mto: "",
    });
  });

  it("Klick bei vollstaendigem Bereich beginnt einen neuen Bereich", () => {
    expect(applyRangeClick("2021-08-01", "2021-06-10", "2021-06-20")).toEqual({
      mfrom: "2021-08-01",
      mto: "",
    });
    // auch ein monatsgenauer Bereich aus den Dropdowns gilt als vollstaendig
    expect(applyRangeClick("2021-08-15", "2021-06", "2021-09")).toEqual({
      mfrom: "2021-08-15",
      mto: "",
    });
  });
});

describe("rangeMark", () => {
  it("markiert Start, Ende und Innentage eines Bereichs", () => {
    expect(rangeMark("2021-06-10", "2021-06-10", "2021-06-20")).toBe("start");
    expect(rangeMark("2021-06-20", "2021-06-10", "2021-06-20")).toBe("end");
    expect(rangeMark("2021-06-15", "2021-06-10", "2021-06-20")).toBe("mid");
    expect(rangeMark("2021-06-05", "2021-06-10", "2021-06-20")).toBe("");
    expect(rangeMark("2021-06-25", "2021-06-10", "2021-06-20")).toBe("");
  });

  it("markiert nur den Start, solange das Ende offen ist", () => {
    expect(rangeMark("2021-06-10", "2021-06-10", "")).toBe("start");
    expect(rangeMark("2021-06-11", "2021-06-10", "")).toBe("");
  });

  it("markiert einen Ein-Tages-Bereich als Start", () => {
    expect(rangeMark("2021-06-10", "2021-06-10", "2021-06-10")).toBe("start");
  });
});

describe("formatBoundary", () => {
  it("formatiert ein tagesgenaues Datum als TT.MM.JJJJ", () => {
    expect(formatBoundary("2021-06-20")).toBe("20.06.2021");
    expect(formatBoundary("2021-03-05")).toBe("05.03.2021");
  });
  it("formatiert eine monatsgenaue Grenze mit Monatsnamen", () => {
    expect(formatBoundary("2014-03")).toBe("März 2014");
  });
  it("gibt fuer eine leere Grenze einen leeren String zurueck", () => {
    expect(formatBoundary("")).toBe("");
  });
});

describe("formatRangeLabel", () => {
  it("beschreibt offen, halboffen und geschlossen", () => {
    expect(formatRangeLabel("", "")).toBe("Zeitraum wählen");
    expect(formatRangeLabel("2021-06-10", "")).toBe("ab 10.06.2021");
    expect(formatRangeLabel("", "2021-06")).toBe("bis Juni 2021");
    expect(formatRangeLabel("2021-06-10", "2021-06-20")).toBe("10.06.2021 – 20.06.2021");
  });
  it("verwendet keinen Gedankenstrich (em-dash) im Label", () => {
    expect(formatRangeLabel("2021-06-10", "2021-06-20")).not.toContain("—");
  });
});

describe("monthTitle", () => {
  it("nennt Monat und Jahr ausgeschrieben", () => {
    expect(monthTitle({ year: 2014, month: 2 })).toBe("März 2014");
    expect(monthTitle({ year: 2026, month: 0 })).toBe("Januar 2026");
  });
});

describe("initialView", () => {
  const heute = new Date(2026, 6, 3); // 2026-07
  it("oeffnet auf dem Von-Monat, wenn gesetzt (Tag oder Monat)", () => {
    expect(initialView("2021-06-10", "", heute)).toEqual({ year: 2021, month: 5 });
    expect(initialView("2014-03", "", heute)).toEqual({ year: 2014, month: 2 });
  });
  it("faellt auf den Bis-Monat zurueck, wenn nur Bis gesetzt ist", () => {
    expect(initialView("", "2019-11-02", heute)).toEqual({ year: 2019, month: 10 });
  });
  it("oeffnet ohne Grenzen auf dem heutigen Monat", () => {
    expect(initialView("", "", heute)).toEqual({ year: 2026, month: 6 });
  });
});
