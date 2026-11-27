// Was die Mandatsträger-Seite im Konto ablegt (lib/preferences: mandZuletzt,
// mandAnsichten): „Zuletzt angesehen" und die eigenen Ansichten. Im Konto statt
// im Browser, damit beides auf allen Geräten gilt.

import type { FilterZustand } from "./mandatstraeger-filter";
import {
  MAX_ANSICHTEN,
  MAX_ZULETZT,
  type EigeneAnsicht,
  type ZuletztEintrag,
} from "./preferences";

export function merkeAngesehen(liste: readonly ZuletztEintrag[], id: string, am: string): ZuletztEintrag[] {
  return [{ id, am }, ...liste.filter((e) => e.id !== id)].slice(0, MAX_ZULETZT);
}

export function speichereAnsicht(
  liste: readonly EigeneAnsicht[],
  neu: { name: string; query: string },
  erstellt: string,
  id: string,
): EigeneAnsicht[] {
  return [{ id, name: neu.name.trim(), query: neu.query, erstellt }, ...liste].slice(0, MAX_ANSICHTEN);
}

export function entferneAnsicht(liste: readonly EigeneAnsicht[], id: string): EigeneAnsicht[] {
  return liste.filter((a) => a.id !== id);
}

export const AMT_LABEL: Record<number, string> = {
  1: "Bürgermeister, Landrat",
  2: "Stellvertretung",
  3: "Ratsvorsitz",
  4: "Fraktionsvorsitz",
  5: "Ausschussvorsitz",
};

export const STATUS_LABEL = { amtierend: "amtierend", gewaehlt: "gewählt, noch nicht im Amt", ehemalig: "ehemalig" };

export const MERKMAL_LABEL = { foto: "mit Foto", kontakt: "mit Kontakt", beobachtet: "beobachtet" };

/** Ein Vorschlag für den Namen einer neuen Ansicht, aus dem gesetzten Filter. */
export function ansichtsName(f: FilterZustand, namen: { gremien: Record<string, string> }): string {
  const teile = [
    ...f.fraktionen,
    ...f.raenge.map((r) => AMT_LABEL[r]).filter(Boolean),
    ...(f.gremium ? [namen.gremien[f.gremium] ?? "Gremium"] : []),
    ...f.kommunen,
    ...(f.ganzesGebiet ? ["ganzes Gebiet"] : []),
    ...f.status.map((s) => STATUS_LABEL[s]),
    ...f.merkmale.map((m) => MERKMAL_LABEL[m]),
    ...(f.q.trim() ? [`„${f.q.trim()}“`] : []),
  ];
  return teile.join(", ") || "Alle Mandatsträger";
}

/** Vorschläge für den Leerzustand der Kachel „Eigene Ansichten". */
export const ANSICHT_VORSCHLAEGE: { name: string; query: string }[] = [
  { name: "Alle Bürgermeister im Gebiet", query: "amt=1" },
  { name: "Fraktionsvorsitzende im Gebiet", query: "amt=4" },
  { name: "Neu gewählt, Mandat beginnt später", query: "status=gewaehlt" },
];
