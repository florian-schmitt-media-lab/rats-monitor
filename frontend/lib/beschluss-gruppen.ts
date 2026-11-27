// Der Beschluss-Status-Filter im Explorer ist zweistufig: zuerst nur „offen“
// oder „entschieden“, erst nach der Wahl einer Gruppe deren einzelne Stände.
//
// Die Gruppenwahl hat bewusst KEINEN eigenen URL-Parameter. Sie steckt im
// bestehenden `status`-Parameter (Menge der Ergebnis-Facetten): „offen“ ohne
// Feinwahl heißt „alle offenen Stände sind gewählt“. Das ist dieselbe Treffer-
// menge, die Prädikate in explorer-client bleiben unverändert, und Alt-Links
// wie `?status=abgelehnt` öffnen einfach „entschieden“ mit dem Feinwert.

import { ERGEBNIS_LABEL, type ErgebnisFacette } from "./beschluss-status";

export type BeschlussGruppe = "offen" | "entschieden";

export const GRUPPEN_WERTE: Record<BeschlussGruppe, readonly ErgebnisFacette[]> = {
  offen: ["geplant", "beraten", "vertagt", "verwiesen"],
  entschieden: ["angenommen", "empfohlen", "abgelehnt", "kenntnisnahme", "zurueckgezogen"],
};

/** Gruppe an- bzw. abwählen. Abwählen nimmt alle ihre Stände heraus. */
export function toggleGruppe(sel: ReadonlySet<string>, gruppe: BeschlussGruppe): Set<string> {
  const next = new Set(sel);
  const werte = GRUPPEN_WERTE[gruppe];
  const aktiv = werte.some((w) => sel.has(w));
  for (const w of werte) {
    if (aktiv) next.delete(w);
    else next.add(w);
  }
  return next;
}

function gruppeVon(wert: string): BeschlussGruppe | null {
  if ((GRUPPEN_WERTE.offen as readonly string[]).includes(wert)) return "offen";
  if ((GRUPPEN_WERTE.entschieden as readonly string[]).includes(wert)) return "entschieden";
  return null;
}

/**
 * Einen einzelnen Stand an- bzw. abwählen. Ist die Gruppe gerade ganz gewählt
 * („alle offenen“), grenzt der erste Klick auf genau diesen Stand ein.
 */
export function toggleFein(sel: ReadonlySet<string>, wert: string): Set<string> {
  const next = new Set(sel);
  const gruppe = gruppeVon(wert);
  const werte = gruppe ? GRUPPEN_WERTE[gruppe] : [];
  if (werte.length && werte.every((w) => sel.has(w))) {
    for (const w of werte) if (w !== wert) next.delete(w);
    return next;
  }
  if (next.has(wert)) next.delete(wert);
  else next.add(wert);
  // Der letzte Stand abgewählt: die Gruppe bleibt gewählt, jetzt wieder ganz.
  // Ganz raus nimmt sie nur der Gruppen-Knopf (toggleGruppe).
  if (werte.length && !werte.some((w) => next.has(w))) for (const w of werte) next.add(w);
  return next;
}

export type GruppenStand = Record<BeschlussGruppe, { aktiv: boolean; eingegrenzt: boolean }>;

/** Welche Gruppe ist gewählt, und ist sie auf einzelne Stände eingegrenzt? */
export function gruppenStand(sel: ReadonlySet<string>): GruppenStand {
  const stand = (g: BeschlussGruppe) => {
    const werte = GRUPPEN_WERTE[g];
    const n = werte.filter((w) => sel.has(w)).length;
    return { aktiv: n > 0, eingegrenzt: n > 0 && n < werte.length };
  };
  return { offen: stand("offen"), entschieden: stand("entschieden") };
}

/** Kurzform für den Filterknopf: „offen“, „abgelehnt“, „vertagt +1“, „offen, abgelehnt“. */
export function beschlussKurz(sel: ReadonlySet<string>): string {
  const stand = gruppenStand(sel);
  const teile: string[] = [];
  for (const g of ["offen", "entschieden"] as const) {
    if (!stand[g].aktiv) continue;
    if (!stand[g].eingegrenzt) { teile.push(g); continue; }
    const gewaehlt = GRUPPEN_WERTE[g].filter((w) => sel.has(w));
    teile.push(ERGEBNIS_LABEL[gewaehlt[0]] + (gewaehlt.length > 1 ? ` +${gewaehlt.length - 1}` : ""));
  }
  return teile.join(", ");
}
