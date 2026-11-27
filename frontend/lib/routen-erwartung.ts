// Was der Routen-Wächter (lib/routen-waechter.ts) nach jedem Build erwartet.
// Die Detailseiten kommen zusätzlich aus lib/detailseiten.ts (DETAILSEITEN).
//
// Wer eine Seite bewusst dynamisch macht, trägt sie in ERLAUBT_DYNAMISCH ein,
// mit dem Grund. Ohne Eintrag bricht der Build ab: eine dynamische Seite, die
// einen der großen Indexe lädt, kostet auf kalter Instanz 4–8 s je Aufruf.
// Bewusst OHNE Imports (scripts/routen-waechter.mjs lädt die Datei direkt).

/** Muss vorgerendert sein (○ statisch oder ● ISR). */
export const ERWARTET_ISR = [
  "/",
  "/explorer",
  "/gebiet",
  "/themen",
  "/storyalarm",
  "/login",
  "/api/gebiet-daten",
  "/api/explorer-aktuell/[gebiet]/[teil]",
  "/api/explorer-archiv/[gebiet]/[teil]",
  "/api/mandatstraeger/[gebiet]",
  "/api/portal-gebiete",
] as const;

/** Darf je Aufruf rendern. API-Routen sind ohnehin erlaubt, außer sie stehen oben. */
export const ERLAUBT_DYNAMISCH: Record<string, string> = {
  "/personen": "liest ?p= für das Dossier, lädt keinen Index (die Liste kommt aus /api/mandatstraeger)",
  "/gremium/[slug]/[sourceId]": "liest ?stand=, ISR würde den Stichtag verschlucken",
  "/pdf": "PDF-Viewer, liest ?url= und Markierungen",
  "/feedback": "Admin-Ansicht, frische Daten aus dem privaten Bucket",
  "/statistik": "Admin-Ansicht, liest Filter aus der URL",
  "/statistik/protokoll": "Admin-Ansicht, liest Filter aus der URL",
  "/anmelden": "liest ?next=, ?abgelehnt= und ?fehler= für den Login-Rückweg",
  "/zugang/freischalten": "liest ?t= und die Session: Bestätigungsseite der Freischalt-Mail",
  "/abos": "liest ?art= für die gewählte Kachel, lädt keinen Index (Abos kommen im Browser)",
  "/themen-monitoring/neu": "liest Vorbelegung aus der URL, lädt nur kleine Zähler",
  "/themen-monitoring/[id]/bearbeiten": "Abo kommt erst im Browser, lädt nur kleine Zähler",
};
