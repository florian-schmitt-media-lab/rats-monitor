// Themen teilen, übernehmen, Gebiet je Abo (Paket C4) — die reine Hälfte.
//
// **Zwillings-Implementierung von `abo_teilen.py`.** Die Fachlogik liegt im
// Dienst; hier steht nur, was die Oberfläche selbst entscheiden muss:
// normalisieren, was der Dienst liefert, und den Abweichungs-Hinweis rechnen.
// Wer die Regeln ändert, zieht die Python-Seite nach.
//
// Das Gebiet eines Abos hat dieselben drei Zustände wie das persönliche Gebiet
// im Profil (`lib/gebiet.ts`): `null` = nie gewählt = alle, `[]` = bewusst
// alles abgewählt, sonst die Auswahl. Und dieselben zwei Sorten Einträge:
// blanke Top-Facetten meinen die ganze Kommune, `gemeinde:`-präfixierte nur
// eine Mitgliedsgemeinde.

import type { Gebiet } from "./gebiet";
import {
  GEBIET_FACETTEN,
  STANDARD_GEBIET,
  type GebietKey,
} from "./regionen";

/**
 * Das Gebiet AM ABO — bewusst eine Liste, nicht das `Set` aus `lib/gebiet.ts`.
 *
 * Es ist ein serialisierter Schnappschuss: so kommt es aus dem Dienst, so geht
 * es zurück, so liegt es im Speicher. Die Mengen-Operationen von `lib/gebiet.ts`
 * arbeiten dagegen auf einem `Set`. `alsGebiet`/`alsListe` sind die Brücke; ein
 * gemeinsamer Typ für beide Welten hätte an jeder Grenze eine Umwandlung
 * versteckt.
 */
export type AboGebiet = string[] | null;

/** Abo-Gebiet -> `Gebiet` (Set) für die Helfer aus `lib/gebiet.ts`. */
export function alsGebiet(gebiet: AboGebiet): Gebiet {
  return gebiet === null ? null : new Set(gebiet);
}

/** `Gebiet` (Set) -> Abo-Gebiet, sortiert für einen stabilen Speicherstand. */
export function alsListe(gebiet: Gebiet): AboGebiet {
  return gebiet === null ? null : [...gebiet].sort();
}

/**
 * Das Gebiet, das an ein NEUES bzw. angeglichenes Abo geht — mit der
 * Gebietsgrenze darin.
 *
 * Warum das nicht schlicht `alsListe(gebiet)` sein kann: Ein Abo wird vom
 * Python-Dienst ausgewertet, nicht von dieser Oberfläche. Er kennt keine
 * Gebiete; für ihn heißt `null` schlicht „alle Kommunen überhaupt". Ein Thema,
 * das jemand in Nordfriesland mit „nie gewählt" anlegt, lieferte damit
 * Vorlagen aus allen anderen Gebieten — und zwar per MAIL, also an der sichtbarsten Stelle,
 * die dieses Werkzeug hat. Die Gebietsgrenze muss deshalb beim Anlegen in den
 * Schnappschuss wandern.
 *
 * Die beiden Fälle laufen bewusst auseinander:
 * - **Standard-Gebiet** (Osnabrück): Es ist der AUFFANG-Topf — was in keiner
 *   Gebietsliste steht, gehört dorthin (s. `GEBIET_FACETTEN`). Eine endliche
 *   Kommunenliste gibt es also gar nicht, und jede, die man hinschriebe, wäre
 *   am Tag der nächsten erfassten Kommune falsch. Dort bleibt `null` = „alle"
 *   die richtige Antwort; der Bestand ändert sich um kein Byte, keine
 *   Migration.
 * - **Aufgezähltes Gebiet** (Nordfriesland, Emsland): Seine Kommunen stehen
 *   fest, also wird „alle" hier zu genau dieser Liste aufgelöst. Das ist keine
 *   Notlösung, sondern das, was der Nutzer meint: alle SEINE Kommunen.
 *
 * Eine AUSDRÜCKLICHE Auswahl (`[]` oder eine Menge) bleibt unangetastet: Sie
 * enthält durch die Gebietsfilterung ohnehin nur Kommunen der aktiven Region,
 * und `[]` ist eine Aussage („bewusst alles abgewählt"), kein fehlender Wert.
 */
export function aboGebietFuer(gebiet: Gebiet, region?: GebietKey): AboGebiet {
  if (gebiet !== null) return alsListe(gebiet);
  if (!region || region === STANDARD_GEBIET) return null;
  return [...GEBIET_FACETTEN[region]].sort();
}

/** Ein geteiltes Thema, wie `GET /themen-geteilt` es liefert (ohne Adresse). */
export type GeteiltesThema = {
  id: string;
  titel: string;
  satz: string;
  gebiet: AboGebiet;
  letzterLauf: { stand: string | null; treffer: number } | null;
};

function text(wert: unknown, fallback = ""): string {
  return typeof wert === "string" && wert.trim() ? wert.trim() : fallback;
}

/**
 * Gebiets-Angabe des Dienstes auf die drei Zustände bringen.
 *
 * Alles, was keine Liste ist, wird `null` (= alle). Eine LEERE Liste bleibt
 * leer: sie heißt „bewusst alles abgewählt" und ist etwas anderes.
 */
export function normalisiereGebiet(wert: unknown): AboGebiet {
  if (!Array.isArray(wert)) return null;
  return wert.filter((g): g is string => typeof g === "string" && g.length > 0);
}

/** Ein geteiltes Thema aus der Dienst-Antwort. */
export function normalisiereGeteiltesThema(roh: unknown): GeteiltesThema {
  const o = (roh ?? {}) as Record<string, unknown>;
  const lauf = (o.letzter_lauf ?? null) as Record<string, unknown> | null;
  const treffer = Array.isArray(lauf?.treffer) ? lauf!.treffer.length : 0;
  return {
    id: text(o.id),
    titel: text(o.titel, "Ohne Titel"),
    satz: text(o.satz),
    gebiet: normalisiereGebiet(o.gebiet),
    letzterLauf: lauf ? { stand: text(lauf.stand) || null, treffer } : null,
  };
}

export function normalisiereGeteilteThemen(roh: unknown): GeteiltesThema[] {
  const liste = Array.isArray(roh)
    ? roh
    : ((roh ?? {}) as { themen?: unknown }).themen;
  return Array.isArray(liste) ? liste.map(normalisiereGeteiltesThema) : [];
}

/**
 * Die eigenen Themen aus der Redaktions-Liste nehmen.
 *
 * Der Dienst liefert bewusst ALLE geteilten Themen — er kann nicht entscheiden,
 * was die Oberfläche daraus macht, und die Antwort trägt keine Besitzer-Adresse.
 * Die eigenen stehen aber schon einen Abschnitt darüber; hier wären sie doppelt,
 * und „Thema übernehmen" böte an, sich selbst zu kopieren.
 */
export function ohneEigene(
  themen: readonly GeteiltesThema[],
  eigeneIds: readonly string[]
): GeteiltesThema[] {
  const meine = new Set(eigeneIds);
  return themen.filter((t) => !meine.has(t.id));
}

/** Ein fehlendes Feld heißt privat — Alt-Abos bleiben privat. */
export function istGeteilt(abo: { geteilt?: unknown } | null | undefined): boolean {
  return Boolean(abo?.geteilt);
}

/**
 * Weicht das Gebiet eines Abos vom aktuellen persönlichen Gebiet ab?
 *
 * Verglichen wird als MENGE. Die Reihenfolge der Auswahl ist bedeutungslos,
 * und ein Hinweis „weicht ab", der nur an der Sortierung hängt, wäre Rauschen.
 * `null` (alle) und `[]` (nichts) sind ausdrücklich verschieden.
 */
export function gebietWeichtAb(a: AboGebiet, b: AboGebiet): boolean {
  if (a === null || b === null) return (a === null) !== (b === null);
  if (a.length !== b.length) return true;
  const menge = new Set(a);
  return b.some((g) => !menge.has(g));
}

/**
 * Satz für den Abweichungs-Hinweis in der Abo-Liste — oder null, wenn nichts
 * abweicht. Das Abo-Gebiet ist ein Schnappschuss vom Anlegen; wer sein
 * persönliches Gebiet später ändert, soll nicht rätseln, warum ein Thema
 * andere Treffer meldet.
 */
export function abweichungsHinweis(aboGebiet: AboGebiet, meinGebiet: AboGebiet): string | null {
  if (!gebietWeichtAb(aboGebiet, meinGebiet)) return null;
  return "Das Gebiet dieses Themas weicht von deinem Gebiet ab.";
}

/** Kurzfassung des Abo-Gebiets für die Liste. */
export function gebietsLabel(gebiet: AboGebiet): string {
  if (gebiet === null) return "alle Kommunen";
  if (gebiet.length === 0) return "keine Kommune";
  if (gebiet.length === 1) return gebietsName(gebiet[0]);
  return `${gebietsName(gebiet[0])} und ${gebiet.length - 1} weitere`;
}

/** `"gemeinde:Probehain"` → `"Probehain"`. */
export function gebietsName(eintrag: string): string {
  return eintrag.startsWith("gemeinde:") ? eintrag.slice("gemeinde:".length) : eintrag;
}

/** Stand des letzten Laufs als Satz. */
export function standSatz(thema: GeteiltesThema): string {
  if (!thema.letzterLauf) return "Noch kein Lauf";
  const n = thema.letzterLauf.treffer;
  const treffer = n === 1 ? "1 Treffer" : `${n} Treffer`;
  const stand = thema.letzterLauf.stand;
  if (!stand) return treffer;
  return `${treffer}, Stand ${stand.slice(8, 10)}.${stand.slice(5, 7)}.${stand.slice(0, 4)}`;
}
