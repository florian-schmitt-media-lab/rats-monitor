// Die einzelnen Meldungen einer beobachteten Person: wohin sie führen, welche
// noch ungelesen sind und in welcher Reihenfolge sie stehen.
//
// WARUM dieses Modul: Bis hierhin war die Zahl an der Zeile eine Sackgasse —
// „10 neue Nennungen" stand in der Seitenspalte und auf `/personen`, aber die
// zehn Dokumente selbst waren in der ganzen Oberfläche nirgends aufgelistet;
// sie standen nur in den Abo-Mails. Die Angaben dafür liegen längst am Abo
// (`abo_person.meldungen_aus_nachrichten`): Dokument-Id, Titel, Kommune,
// Zustellzeitpunkt.

import type { Meldung } from "./abo-person";
import { stelleFuerLink } from "./fundstelle-sprung";
import { buildPdfHref } from "./pdf-nav";
import { sitzungPfad } from "./sitzung-detail";
import { vorlagePfad } from "./vorlage-detail";

/**
 * Der Weg zum gemeldeten Dokument, oder `null`.
 *
 * Zwei Formen kommen aus dem Zustell-Lauf: die blanke Vorlagen-Id
 * (`melle:VO/2026/118`) und die Sitzungs-Id mit dem Doktyp als Fragment
 * (`fuerstenau:2573#einladung`) — das Fragment benennt das Dokument innerhalb
 * der Sitzung und gehört nicht in den Pfad.
 *
 * Personen-Meldungen tragen als Id die Sidecar-Kennung (`melle/text/…txt`),
 * aus der sich keine Seite bilden lässt. Für sie springt der Link wie in der
 * Mail in den PDF-Viewer, mit dem Nachnamen als Suchbegriff und dem Beleg der
 * Wortmeldung (oder dem Suchausschnitt) als Sprungstelle.
 *
 * Eine Stammdaten-Meldung („Fraktionswechsel in Melle") hat kein Dokument und
 * bekommt deshalb keinen Link: ein Weg ins Leere wäre schlimmer als keiner.
 */
export function meldungsZiel(
  meldung: Pick<Meldung, "art"> & {
    id: string | null;
    pdf_view_url?: string | null;
    stelle?: string | null;
  },
  nachname = "",
): string | null {
  if (meldung.art !== "dokument") return null;
  const roh = (meldung.id || "").trim();
  const raute = roh.indexOf("#");
  const seite = !roh
    ? null
    : raute >= 0
      ? sitzungPfad(roh.slice(0, raute))
      : vorlagePfad(roh);
  if (seite) return seite;
  const pdf = (meldung.pdf_view_url || "").trim();
  if (!pdf) return null;
  return buildPdfHref(pdf, nachname, { stelle: stelleFuerLink(meldung.stelle || "") });
}

/**
 * Kennzeichnung jeder Zusammenfassung, die ein Modell formuliert hat.
 * Zwilling von `abo_mail.KI_ETIKETT`: die Mail und die Ansichten sagen dem
 * Leser mit demselben Wort, was maschinell formuliert ist.
 */
export const KI_ETIKETT = "KI-generierte Kurzzusammenfassung";

/** Zwilling von `abo_mail.ZITAT_ETIKETT`: über dem wörtlich geprüften Beleg. */
export const ZITAT_ETIKETT = "Wörtliches Zitat aus dem Dokument";

/** Zwilling von `abo_mail.ZITAT_UNGEPRUEFT`: Fundstelle ohne Prüfung. */
export const ZITAT_UNGEPRUEFT = "Von der KI zitierte Fundstelle, nicht geprüft";

/**
 * Was die beobachtete Person im gemeldeten Dokument gesagt hat, als KI-Text
 * gekennzeichnet, oder `null`. Die Zusammenfassung schreibt der Zustell-Lauf
 * (`abo_wortmeldung`) in ein eigenes Feld; ältere Meldungen haben keins.
 */
export function meldungsZusammenfassung(
  meldung: Pick<Meldung, "zusammenfassung">,
): string | null {
  const z = (meldung.zusammenfassung || "").trim();
  return z ? `${KI_ETIKETT}: ${z}` : null;
}

/**
 * Der Schlüssel, unter dem eine gelesene Meldung gemerkt wird.
 *
 * Die Abo-Id gehört hinein: Dasselbe Dokument kann zwei beobachtete Personen
 * nennen, und wer die eine Meldung gelesen hat, hat damit nicht die andere
 * gelesen. Stammdaten-Meldungen tragen keine Dokument-Id — dort trägt der
 * Zustellzeitpunkt die Unterscheidung.
 */
export function meldungsSchluessel(
  aboId: string,
  meldung: Pick<Meldung, "art" | "gemeldet_am"> & { id: string | null },
): string {
  return `${aboId}|${meldung.art}|${meldung.id || meldung.gemeldet_am}`;
}

/**
 * Ist diese Meldung noch ungelesen?
 *
 * Dieselbe Regel wie im Feed (`lib/besuch.istUngelesen`): tagesgenauer
 * Vergleich mit dem letzten Besuch und `>=`, plus die ausdrücklich gemerkten
 * Gelesen-Schlüssel. Beim allerersten Besuch ist bewusst NICHTS ungelesen —
 * sonst leuchtete der ganze Bestand rot, den man nie hätte sehen können.
 */
export function istMeldungUngelesen(
  aboId: string,
  meldung: Pick<Meldung, "art" | "gemeldet_am"> & { id: string | null },
  letzterBesuchIso: string | null,
  gelesen: ReadonlySet<string>,
): boolean {
  if (!letzterBesuchIso) return false;
  if (gelesen.has(meldungsSchluessel(aboId, meldung))) return false;
  return (meldung.gemeldet_am || "").slice(0, 10) >= letzterBesuchIso.slice(0, 10);
}
