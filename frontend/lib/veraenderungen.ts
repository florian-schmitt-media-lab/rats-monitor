// Der Feed „Veränderungen in deinem Gebiet": Ereignisse aus dem
// Personen-Journal (Python: person_changes.py) im Fenster der letzten 30 Tage.
// Das Fenster schneidet der Client mit seinem eigenen „heute" (das Teil reicht
// weiter zurück, s. lib/mandatstraeger.VERAENDERUNGEN_VORLAUF_TAGE).

import type { EreignisTyp, Veraenderung } from "./mandatstraeger";

export const FENSTER_TAGE = 30;

export function feed(
  ereignisse: readonly Veraenderung[],
  heute: Date,
  tage: number = FENSTER_TAGE,
): Veraenderung[] {
  const grenze = heute.getTime() - tage * 86400000;
  return ereignisse.filter((e) => Date.parse(e.erkannt) >= grenze);
}

export type Art = "neu" | "ausgeschieden" | "fraktion" | "vorsitz" | "gremium";

const ART_VON: Record<EreignisTyp, Art> = {
  person_neu: "neu",
  ausgeschieden: "ausgeschieden",
  fraktionswechsel: "fraktion",
  vorsitz: "vorsitz",
  gremium_neu: "gremium",
  gremium_beendet: "gremium",
};

export const ART_LABEL: Record<Art, string> = {
  neu: "Neu",
  ausgeschieden: "Ausgeschieden",
  fraktion: "Fraktionswechsel",
  vorsitz: "Vorsitz",
  gremium: "Gremium gewechselt",
};

export const artVon = (e: Veraenderung): Art => ART_VON[e.typ] ?? "gremium";

/** Pillen mit Zählern in fester Reihenfolge; Arten ohne Ereignis fallen weg. */
export function pillen(liste: readonly Veraenderung[]): { art: Art; label: string; anzahl: number }[] {
  const n = new Map<Art, number>();
  for (const e of liste) n.set(artVon(e), (n.get(artVon(e)) ?? 0) + 1);
  return (Object.keys(ART_LABEL) as Art[])
    .filter((a) => n.has(a))
    .map((art) => ({ art, label: ART_LABEL[art], anzahl: n.get(art)! }));
}

/**
 * Wie weit der Feed zurückreicht: „in 30 Tagen", oder „seit 07.10.", solange
 * das Journal jünger ist als das Fenster. Vorher gab es keinen Abgleich, also
 * auch keine 30 Tage ohne Veränderung.
 */
export function fenster(erfasstSeit: string | null | undefined, heute: Date): string {
  const tag = fensterSeit(erfasstSeit, heute);
  return tag ? `seit ${tag}` : `in ${FENSTER_TAGE} Tagen`;
}

/** Der Tag des ersten Laufs, wenn er im Fenster liegt, sonst `null`. */
export function fensterSeit(erfasstSeit: string | null | undefined, heute: Date): string | null {
  const jung = erfasstSeit && Date.parse(erfasstSeit) > heute.getTime() - FENSTER_TAGE * 86400000;
  return jung ? tagKurz(erfasstSeit) : null;
}

/** „06.10." in Berliner Zeit. */
export function tagKurz(iso: string): string {
  return new Date(iso).toLocaleDateString("de-DE", {
    day: "2-digit",
    month: "2-digit",
    timeZone: "Europe/Berlin",
  });
}
