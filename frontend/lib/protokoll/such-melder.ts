// Entscheidet, WANN ein Suchbegriff ins Protokoll geht: erst, wenn er fertig ist.
//
// Bis 2026-09-29 meldete der Explorer jeden Stand, für den der Such-Service
// geantwortet hatte, und der fragt schon 200 ms nach jedem Tastendruck. In
// PostHog waren daraufhin 65 von 94 Einträgen Tipp-Zwischenstände („k", „ku",
// „kun", „kunstras" …), und Dashboard wie Morgen-Mail zählten rund dreimal so
// viele Suchen, wie es gab. Die Suche selbst bleibt schnell; nur die MELDUNG
// wartet.
//
// Fertig ist ein Begriff, wenn
// * die Eingabe `ruheMs` lang unverändert steht (Default 2 s), oder
// * der Nutzer ihn abschließt: Enter, Feld verlassen, Klick auf einen Treffer,
//   Seite verlassen (`abschliessen`).
//
// Gemeldet wird er dann mit der Trefferzahl GENAU DIESES Begriffs. Ist die noch
// nicht da (kalter Such-Service), wartet die Meldung auf `ergebnis` für ihn;
// eine späte Antwort für einen Zwischenstand löst nichts aus. Kommt nie eine
// Antwort (Fehler), bleibt die Meldung aus: ohne Trefferzahl fehlte ihr die
// Hälfte, die interessiert (s. melde-suche.ts).
//
// Je Begriff höchstens einmal (Groß/Klein und Leerzeichen egal): wer denselben
// Begriff mit Enter bestätigt, dann das Feld verlässt und ihn später erneut
// eintippt, hat einmal danach gesucht, nicht dreimal.
//
// Ein Begriff aus der URL ist keine Eingabe (`vorbelegen`). Browser-Zurück von
// der Vorlagenseite, Reload und jeder geteilte ?q=-Link mounten den Explorer
// neu, und das „schon gemeldet" lebt nur je Instanz: ohne die Ausnahme käme
// dieselbe Suche bei jedem Zurück ein weiteres Mal ins Protokoll. Gemeldet
// wird er erst, wenn der Nutzer im Feld etwas ändert oder ihn mit Enter
// bestätigt (`bestaetigen`); Verlassen des Feldes, Trefferklick und
// Seitenwechsel allein zählen dann nicht.

export type SuchMelder = {
  /** Jede Änderung des Suchfelds. */
  eingabe(begriff: string): void;
  /** Der Such-Service hat für diesen Begriff geantwortet. */
  ergebnis(begriff: string, treffer: number): void;
  /** Der Nutzer hat den aktuellen Begriff abgeschlossen (Feld verlassen,
   *  Trefferklick, Seite verlassen, Ruhezeit). */
  abschliessen(): void;
  /** Ausdrücklich bestätigt (Enter): zählt auch für einen Begriff aus der URL. */
  bestaetigen(): void;
  /** Begriff beim Mount aus der URL übernommen: keine Eingabe des Nutzers. */
  vorbelegen(begriff: string): void;
  /** Timer weg, keine Meldung mehr (Unmount). */
  entsorgen(): void;
};

type Optionen = {
  melde: (begriff: string, treffer: number) => void;
  ruheMs?: number;
};

export const RUHE_MS = 2000;

function schluessel(begriff: string): string {
  return begriff.trim().replace(/\s+/g, " ").toLowerCase();
}

export function erstelleSuchMelder({ melde, ruheMs = RUHE_MS }: Optionen): SuchMelder {
  let aktuell = "";
  let timer: ReturnType<typeof setTimeout> | null = null;
  // Trefferzahl je Begriff: die ERSTE Antwort zählt, ein „Mehr laden" mit
  // höherem Limit ändert nichts an der Zahl, die der Nutzer zuerst sah.
  const treffer = new Map<string, number>();
  const gemeldet = new Set<string>();
  // Abgeschlossen, aber die Trefferzahl fehlt noch.
  let wartet: string | null = null;
  // Schlüssel des Begriffs aus der URL, solange der Nutzer ihn nicht angefasst hat.
  let vorbelegt: string | null = null;
  let entsorgt = false;

  const stoppeTimer = () => {
    if (timer !== null) clearTimeout(timer);
    timer = null;
  };

  const versuche = (key: string) => {
    if (entsorgt || !key || gemeldet.has(key)) return;
    const n = treffer.get(key);
    if (n === undefined) {
      wartet = key;
      return;
    }
    wartet = null;
    gemeldet.add(key);
    melde(aktuell.trim(), n);
  };

  const abschliessen = () => {
    stoppeTimer();
    const key = schluessel(aktuell);
    if (key && key === vorbelegt) return;
    versuche(key);
  };

  return {
    eingabe(begriff) {
      if (entsorgt) return;
      stoppeTimer();
      aktuell = begriff;
      wartet = null;
      const key = schluessel(begriff);
      // Derselbe Stand wie aus der URL (der Mount setzt q): keine Eingabe.
      if (vorbelegt !== null && key === vorbelegt) return;
      vorbelegt = null;
      if (!key) return;
      timer = setTimeout(abschliessen, ruheMs);
    },
    ergebnis(begriff, n) {
      const key = schluessel(begriff);
      if (!key) return;
      if (!treffer.has(key)) treffer.set(key, n);
      if (wartet === key && schluessel(aktuell) === key) versuche(key);
    },
    abschliessen,
    bestaetigen() {
      vorbelegt = null;
      abschliessen();
    },
    vorbelegen(begriff) {
      if (entsorgt) return;
      stoppeTimer();
      aktuell = begriff;
      wartet = null;
      vorbelegt = schluessel(begriff) || null;
    },
    entsorgen() {
      entsorgt = true;
      stoppeTimer();
    },
  };
}
