import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { erstelleSuchMelder } from "./such-melder";

// Die Eingabe tippt Zeichen für Zeichen; der Explorer ruft `eingabe` bei jeder
// Änderung und `ergebnis`, sobald der Such-Service für einen Stand antwortet.
function tippe(m: ReturnType<typeof erstelleSuchMelder>, wort: string, abstandMs = 150) {
  for (let i = 1; i <= wort.length; i++) {
    m.eingabe(wort.slice(0, i));
    // Die Antwort für den vollständigen Begriff liefert der Test selbst.
    if (i < wort.length) m.ergebnis(wort.slice(0, i), 50);
    vi.advanceTimersByTime(abstandMs);
  }
}

describe("erstelleSuchMelder", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("meldet nur den zur Ruhe gekommenen Begriff, keine Tipp-Zwischenstände", () => {
    const melde = vi.fn();
    const m = erstelleSuchMelder({ melde, ruheMs: 2000 });

    tippe(m, "kunstrasen");
    m.ergebnis("kunstrasen", 7);
    vi.advanceTimersByTime(2000);

    expect(melde).toHaveBeenCalledTimes(1);
    expect(melde).toHaveBeenCalledWith("kunstrasen", 7);
  });

  it("meldet vor Ablauf der Ruhezeit nichts", () => {
    const melde = vi.fn();
    const m = erstelleSuchMelder({ melde, ruheMs: 2000 });
    m.eingabe("Windpark");
    m.ergebnis("Windpark", 12);
    vi.advanceTimersByTime(1999);
    expect(melde).not.toHaveBeenCalled();
  });

  it("meldet sofort beim Abschließen (Enter, Feld verlassen, Trefferklick)", () => {
    const melde = vi.fn();
    const m = erstelleSuchMelder({ melde, ruheMs: 2000 });
    m.eingabe("Windpark");
    m.ergebnis("Windpark", 12);
    m.abschliessen();
    expect(melde).toHaveBeenCalledWith("Windpark", 12);
  });

  it("meldet denselben Begriff höchstens einmal", () => {
    const melde = vi.fn();
    const m = erstelleSuchMelder({ melde, ruheMs: 2000 });
    m.eingabe("Windpark");
    m.ergebnis("Windpark", 12);
    m.abschliessen();
    vi.advanceTimersByTime(5000);
    m.abschliessen();
    // Wieder hingetippt, andere Schreibweise: derselbe Begriff.
    m.eingabe(" windpark ");
    m.ergebnis(" windpark ", 12);
    vi.advanceTimersByTime(5000);
    expect(melde).toHaveBeenCalledTimes(1);
  });

  it("wartet mit der Meldung auf die Trefferzahl, wenn der Such-Service langsamer ist", () => {
    const melde = vi.fn();
    const m = erstelleSuchMelder({ melde, ruheMs: 2000 });
    m.eingabe("Lindenviertel");
    vi.advanceTimersByTime(2500);
    expect(melde).not.toHaveBeenCalled();
    m.ergebnis("Lindenviertel", 16);
    expect(melde).toHaveBeenCalledWith("Lindenviertel", 16);
  });

  it("nimmt die Trefferzahl des gemeldeten Begriffs, nicht die eines Zwischenstands", () => {
    const melde = vi.fn();
    const m = erstelleSuchMelder({ melde, ruheMs: 2000 });
    m.eingabe("Marien");
    m.ergebnis("Marien", 50);
    m.eingabe("Lindenviertel");
    vi.advanceTimersByTime(2500);
    // Die späte Antwort für den Zwischenstand darf nichts auslösen.
    m.ergebnis("Marien", 50);
    expect(melde).not.toHaveBeenCalled();
    m.ergebnis("Lindenviertel", 16);
    expect(melde).toHaveBeenCalledWith("Lindenviertel", 16);
  });

  it("behält beim Nachladen („Mehr laden“) die erste Trefferzahl", () => {
    const melde = vi.fn();
    const m = erstelleSuchMelder({ melde, ruheMs: 2000 });
    m.eingabe("Windpark");
    m.ergebnis("Windpark", 50);
    m.ergebnis("Windpark", 100);
    vi.advanceTimersByTime(2000);
    expect(melde).toHaveBeenCalledWith("Windpark", 50);
  });

  it("verwirft einen abgebrochenen Begriff, der vor der Ruhezeit gelöscht wird", () => {
    const melde = vi.fn();
    const m = erstelleSuchMelder({ melde, ruheMs: 2000 });
    m.eingabe("Wind");
    m.ergebnis("Wind", 50);
    m.eingabe("");
    vi.advanceTimersByTime(5000);
    m.abschliessen();
    expect(melde).not.toHaveBeenCalled();
  });

  it("meldet nach dem Entsorgen nichts mehr (Seite verlassen läuft über abschliessen)", () => {
    const melde = vi.fn();
    const m = erstelleSuchMelder({ melde, ruheMs: 2000 });
    m.eingabe("Windpark");
    m.ergebnis("Windpark", 12);
    m.entsorgen();
    vi.advanceTimersByTime(5000);
    expect(melde).not.toHaveBeenCalled();
  });

  it("meldet zwei nacheinander abgeschlossene, verschiedene Begriffe je einmal", () => {
    const melde = vi.fn();
    const m = erstelleSuchMelder({ melde, ruheMs: 2000 });
    m.eingabe("Windpark");
    m.ergebnis("Windpark", 12);
    vi.advanceTimersByTime(2000);
    m.eingabe("Windpark Melle");
    m.ergebnis("Windpark Melle", 3);
    vi.advanceTimersByTime(2000);
    expect(melde.mock.calls).toEqual([["Windpark", 12], ["Windpark Melle", 3]]);
  });

  describe("Begriff aus der URL (Zurück, Reload, geteilter ?q=-Link)", () => {
    it("meldet einen beim Mount aus der URL übernommenen Begriff nicht erneut (Zurück-Fall)", () => {
      const melde = vi.fn();
      // Erster Besuch: getippt, Treffer geklickt → Meldung 1.
      const erst = erstelleSuchMelder({ melde, ruheMs: 2000 });
      erst.eingabe("Kunstrasen");
      erst.ergebnis("Kunstrasen", 7);
      erst.abschliessen();
      erst.entsorgen();
      // Browser-Zurück: der Explorer mountet neu und liest q aus der URL.
      const zurueck = erstelleSuchMelder({ melde, ruheMs: 2000 });
      zurueck.vorbelegen("Kunstrasen");
      zurueck.eingabe("Kunstrasen");
      zurueck.ergebnis("Kunstrasen", 7);
      vi.advanceTimersByTime(5000);
      zurueck.abschliessen(); // Feld verlassen, Trefferklick, Seite verlassen
      expect(melde).toHaveBeenCalledTimes(1);
    });

    it("meldet ihn doch, wenn der Nutzer ihn mit Enter bestätigt", () => {
      const melde = vi.fn();
      const m = erstelleSuchMelder({ melde, ruheMs: 2000 });
      m.vorbelegen("Windpark");
      m.eingabe("Windpark");
      m.bestaetigen();
      expect(melde).not.toHaveBeenCalled(); // Trefferzahl fehlt noch
      m.ergebnis("Windpark", 12);
      expect(melde).toHaveBeenCalledWith("Windpark", 12);
    });

    it("meldet, sobald der Nutzer den Begriff im Feld ändert", () => {
      const melde = vi.fn();
      const m = erstelleSuchMelder({ melde, ruheMs: 2000 });
      m.vorbelegen("Windpark");
      m.eingabe("Windpark");
      m.ergebnis("Windpark", 12);
      m.eingabe("Windpark Melle");
      m.ergebnis("Windpark Melle", 3);
      vi.advanceTimersByTime(2000);
      expect(melde.mock.calls).toEqual([["Windpark Melle", 3]]);
    });
  });
});
