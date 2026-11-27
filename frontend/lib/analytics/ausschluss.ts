// Eigen-Traffic aus der Statistik heraushalten (SPEC §5.5).
//
// **Warum es das braucht.** Der Betreiber arbeitet täglich in der App, er baut sie.
// Ohne Ausschluss wäre er der mit Abstand aktivste „Redakteur", und genau die
// Zahl, die vor der Chefredaktion trägt („so stark nutzt die Lokalredaktion
// das"), wäre zur Hälfte seine eigene Entwicklungsarbeit.
//
// **Zwei Schichten, mit Absicht.** Der Client sendet ausserhalb der Produktion
// gar nicht erst (`tracker.ts`), und der Server verwirft zusätzlich die
// Adressen aus dieser Liste. Der Rollup rechnet die Liste ein drittes Mal in
// Pseudonyme um: Such-Service- und Mail-Events entstehen ohne Vercel-Session,
// nur der Rollup sieht sie alle.
//
// Verworfene Events werden im Tages-Aggregat unter `verworfen.ausgeschlossen`
// gezählt — Sichtbarkeit statt stiller Löschung.

import { normiere, pseudonym } from "./kennung";

/** Die Test-Konten der Browser-Abnahme (`scripts/abnahme-cookie.mjs`,
 *  Default-Adresse; `kalttest.py`). Das ist Claude beim Prüfen, keine Redakteurin: am
 *  2026-09-23 stand das Konto als aktive Nutzerin in der Statistik. Sie
 *  gehören fest zur Liste, unabhängig von der Env, damit auch die Wege über
 *  das Pseudonym (Suchdienst, Rollup) sie aussortieren. Zwilling:
 *  `analytics_pseudonym.TESTKONTEN`. */
export const TESTKONTEN = ["abnahme-claude@redaktion.example", "abnahme-kalttest@redaktion.example"] as const;

/** Das Muster, das das Abnahme-Skript als einziges ausstellt. */
export function istTestkonto(email: string | null | undefined): boolean {
  return /^abnahme-[^@]*@/.test(normiere(email));
}

/** Die Adressen aus `ANALYTICS_AUSSCHLUSS_EMAILS` (Komma-Liste), normiert,
 *  plus die Test-Konten. */
export function ausschlussListe(roh?: string | null): Set<string> {
  const quelle = roh ?? process.env.ANALYTICS_AUSSCHLUSS_EMAILS ?? "";
  return new Set([
    ...TESTKONTEN,
    ...quelle
      .split(",")
      .map((s) => normiere(s))
      .filter(Boolean),
  ]);
}

/** Soll diese Adresse gezählt werden? */
export function istAusgeschlossen(
  email: string | null | undefined,
  roh?: string | null,
): boolean {
  const adr = normiere(email);
  if (!adr) return false;
  return istTestkonto(adr) || ausschlussListe(roh).has(adr);
}

/** Dieselbe Liste, aber als Pseudonyme.
 *
 *  **Wofür das nötig ist.** Nicht jeder Schreiber ins Journal kennt eine
 *  Adresse: der Suchdienst zählt eine Suche über die signierte Such-Kennung,
 *  der Mail-Klick über sein Token, und der Abo-Dienst schreibt sein Protokoll
 *  aus Python heraus. Alle drei tragen ein PSEUDONYM, nie eine Adresse. Die
 *  Adress-Liste greift dort also nicht — die Regel muss in dieselbe Währung
 *  umgerechnet werden, bevor ein Ausgabeweg sie anwenden kann.
 *
 *  Ohne Secret ist die Menge leer: dann gibt es auch auf der Gegenseite kein
 *  Pseudonym, gegen das sich vergleichen liesse. */
export function ausgeschlossenePseudonyme(
  roh?: string | null,
  secret?: string,
): Set<string> {
  const s = (secret ?? process.env.ANALYTICS_PSEUDONYM_SECRET ?? "").trim();
  const menge = new Set<string>();
  if (!s) return menge;
  for (const adr of ausschlussListe(roh)) {
    const p = pseudonym(adr, s);
    if (p) menge.add(p);
  }
  return menge;
}
