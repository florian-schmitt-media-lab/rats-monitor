// Die Bereichs-Navigation der Kopfleiste — eine Liste, keine im JSX verstreuten
// Links. Reine Daten + eine reine Funktion, damit die Reihenfolge, die
// „kommt bald"-Sperre und die Aktiv-Erkennung mit Vitest prüfbar sind
// (Schwester-Muster zu lib/url-state.ts: alles Testbare raus aus der Komponente).
//
// Reihenfolge und Beschriftungen kommen aus mockups/heute-stile/stil-01.html.

export type NavBereich = {
  label: string;
  /** Ziel-Pfad. `null` = Bereich ist angekündigt, aber noch nicht gebaut. */
  href: string | null;
  /** Lucide-Icon-Name, aufgelöst in der Komponente. */
  icon: "flame" | "sparkles" | "folder" | "siren" | "bell" | "bell-ring" | "users";
};

export const NAV_BEREICHE: NavBereich[] = [
  { label: "Heute", href: "/", icon: "flame" },
  // „Frag den Ratsmonitor" stand hier bis 2026-09-29 als ausgegrauter
  // Platzhalter. Er ist raus, bis die Funktion gebaut ist: die Leiste soll auf
  // den ersten Blick zeigen, was es gibt (mockups/heute-luft-varianten.html).
  { label: "Explorer", href: "/explorer", icon: "folder" },
  // Storyalarm seit 2026-10 (mockups/src/storyalarm/designziel.md): Funde, die
  // eine Geschichte sein könnten, für alle Eingeloggten.
  { label: "Storyalarm", href: "/storyalarm", icon: "siren" },
  // „Abos" ersetzt seit 2026-10 „Meine Themen" (mockups/src/gremien-abos/
  // variante-G.html, Hick und Occam): Gremien, Themen und Personen an einer
  // Stelle, die Leiste bleibt bei vier Bereichen.
  { label: "Abos", href: "/abos", icon: "bell-ring" },
  { label: "Mandatsträger", href: "/personen", icon: "users" },
];

/**
 * Gehört `pathname` zum Bereich `href`?
 *
 * „Heute" liegt auf `/` und ist damit Präfix von allem — ein reiner
 * `startsWith` würde den Eintrag auf jeder Seite hervorheben. Deshalb: die
 * Startseite nur bei exakter Übereinstimmung.
 */
export function istAktiv(href: string | null, pathname: string): boolean {
  if (!href) return false;
  if (href === "/") return pathname === "/";
  if (pathname === href) return true;
  // Detailseiten liegen nicht unter ihrer Übersicht: das Dossier eines
  // Mandatsträgers ist /person/<id>, die Übersicht /personen. Ein Präfix-
  // Vergleich fände das nie — deshalb die Zuordnung ausdrücklich.
  const nebenpfade = NEBENPFADE[href];
  return Boolean(nebenpfade?.some((p) => pathname.startsWith(p)));
}

/** Pfade, die fachlich zu einem Bereich gehören, aber woanders liegen. */
const NEBENPFADE: Record<string, string[]> = {
  // Das Gremienprofil gehoert zu den Stammdaten des Personen-Jobs und ist von
  // dort aus erreichbar (Dossier-Tabelle), nicht vom Explorer.
  "/personen": ["/person/", "/gremium/"],
  // Die Detailseiten einer Vorlage und einer Sitzung sind Recherche-Ziele des
  // Explorers; sie werden oft aus einer Abo-Mail heraus geöffnet, also ohne
  // History. Die Kopfleiste muss dann von selbst sagen, wo man ist.
  "/explorer": ["/pdf", "/vorlage/", "/sitzung/"],
  // Anlegen und Bearbeiten eines Themen-Abos (/themen-monitoring/neu,
  // /themen-monitoring/<id>/bearbeiten) gehören zu „Abos"; die alte Übersicht
  // /themen-monitoring leitet auf /abos?art=themen um (next.config.ts).
  // `istAktiv` vergleicht ausdrücklich kein Präfix, deshalb die Zuordnung hier.
  "/abos": ["/themen-monitoring/"],
  // Die Fundseite liegt unter der Liste; der Eintrag hält die Markierung dort.
  "/storyalarm": ["/storyalarm/"],
};

/**
 * Seiten OHNE die Bereichs-Kopfleiste. Bewusst eine kurze Ausnahmeliste statt
 * einer Einschluss-Liste: eine neue Seite bekommt die Navigation dann von
 * selbst und fällt nicht stillschweigend aus der App heraus.
 *
 * - `/pdf` bringt seine eigene klebende Werkzeugleiste mit; zwei Leisten
 *   übereinander fressen den halben Bildschirm eines Dokuments.
 * - `/login`, `/feedback`, `/statistik` liegen hinter dem Passwort-Gate
 *   (proxy.ts) und sind Werkzeuge der Entwicklung, keine Redaktionsbereiche.
 * - `/zugang/freischalten` ist die Bestätigungsseite aus der Mail an den Betreiber.
 */
const OHNE_KOPFLEISTE = ["/pdf", "/anmelden", "/login", "/feedback", "/statistik", "/zugang"];

export function zeigtKopfleiste(pathname: string): boolean {
  return !OHNE_KOPFLEISTE.some(
    (p) => pathname === p || pathname.startsWith(`${p}/`)
  );
}
