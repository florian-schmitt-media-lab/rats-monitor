// Welche Ausgabewege eine geänderte Kurzzusammenfassung rendern — und deshalb
// nach dem Schreiben frisch werden müssen.
//
// Die Liste steht hier und nicht in der Route, weil sie die Projektregel "eine
// Regel, mehrere Speisewege" bedient: eine Zusammenfassung erscheint an vier
// Stellen, und wer eine fünfte baut, muss die anderen enumerieren. Der Test
// daneben ist die Checkliste dafür.
//
// Historie, die den Aufwand rechtfertigt: Die Regenerierungs-Route hat jahrelang
// nur `/explorer` revalidiert, während der Kommentar in summaries-data.ts
// `revalidatePath("/")` behauptete. Der Archiv-Endpunkt fehlte ganz — genau der
// Weg, über den die on demand erzeugten Archiv-Zusammenfassungen laufen.
//
// Bewusst NICHT enthalten: `/sitzung/<slug>/<id>`. Die Seite zeigt je Tagesord-
// nungspunkt die Zusammenfassung der dort beratenen Vorlage, aber der Weg von
// der Vorlage zurück zu ihren Sitzungen steht in keinem Index, den diese
// Funktion hat. Sie fällt deshalb auf die normale ISR-Frist (300 s) zurück.

import { vorlagePfad } from "./vorlage-detail";
import { archivTeilVon } from "./explorer-archiv";
import { AKTUELL_TEILE, teilVon } from "./explorer-teile";
import { GEBIETE } from "./regionen";

/**
 * Alle Pfade, die nach dem Schreiben der Zusammenfassung dieser Vorlage neu
 * gerendert werden müssen. Der Detailpfad fehlt, wenn die Id nicht in Slug und
 * Source-Id zerlegbar ist.
 */
export function zuInvalidierendePfade(vorlageId: string): string[] {
  const pfade = [
    // Die Trefferliste des Aktuell-Fensters. Seit 2026-09-23 steht sie nicht
    // mehr im HTML von /explorer, sondern im Teil der Vorlage je Gebiet
    // (app/api/explorer-aktuell/[gebiet]/[teil]). Das Gebiet haengt an der
    // Kommune des Eintrags, nicht an der Id — also derselbe Teil in jedem
    // Gebiet; die fremden bauen nur ohne Wirkung neu.
    ...GEBIETE.map((g) => `/api/explorer-aktuell/${g}/${teilVon(vorlageId, AKTUELL_TEILE)}`),
    // Der Archiv-Teil derselben Liste: eigener Cache-Eintrag, weil er als
    // force-static Route-Handler ausgeliefert wird
    // (app/api/explorer-archiv/[gebiet]/[teil]) — genau der Teil der Vorlage,
    // aus demselben Grund in jedem Gebiet.
    ...GEBIETE.map((g) => `/api/explorer-archiv/${g}/${archivTeilVon(vorlageId)}`),
    // Der Heute-Feed.
    "/",
  ];
  const detail = vorlagePfad(vorlageId);
  if (detail) pfade.push(detail);
  return pfade;
}
