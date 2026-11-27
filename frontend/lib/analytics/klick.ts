// Der reine Kern von `/api/klick` — was aus einem Mail-Klick-Token wird.
//
// Steht getrennt von der Route, damit die Sicherheitsentscheidungen ohne
// Next-Laufzeit prüfbar sind: Signaturpflicht, Zielhärtung, Zählentscheidung.

import { pruefeKlickToken, type AboArt } from "./klick-token";
import { sicheresZiel } from "../login-ziel";
import { leseFeedbackParam } from "@/lib/mail-feedback/param";

export type KlickErgebnis = {
  /** Wohin umgeleitet wird. Immer ein gehärteter, seiten-eigener Pfad. */
  ziel: string;
  /** Pseudonym des Empfängers, oder null. */
  nutzer: string | null;
  /** Mail-Kennung der Aussendung. */
  mail: string;
  /** Abo-Sorte der Mail (`thema`/`person`/`gremium`/`storyalarm`), null bei alten Tokens. */
  aboArt: AboArt | null;
  /** Nur bei gültiger Signatur wird gezählt. */
  zaehlen: boolean;
};

const NICHTS: KlickErgebnis = {
  ziel: "/",
  nutzer: null,
  mail: "",
  aboArt: null,
  zaehlen: false,
};

/**
 * Prüft das Token und härtet das Ziel.
 *
 * **Zwei Böden gegen Open Redirect:** die Signatur (das Ziel stammt aus unserer
 * eigenen Mail) UND `sicheresZiel` (relativer Pfad, kein `//`, kein Backslash,
 * kein CR/LF, keine encodierten Varianten). Der zweite Boden ist kein
 * Misstrauen gegen die Signatur, sondern gegen einen künftigen Fehler auf der
 * Python-Signierseite: eine falsch gebaute URL dort darf hier keine
 * Weiterleitung auf eine fremde Domain erzeugen.
 *
 * **Ungültig heisst: umleiten, aber nicht zählen.** Wer auf einen kaputten Link
 * klickt, soll trotzdem in der App landen; die Statistik bekommt davon nichts.
 */
export function werteKlickAus(
  token: string | null | undefined,
  secret: string,
): KlickErgebnis {
  const nutzlast = pruefeKlickToken(token, secret);
  if (!nutzlast) return NICHTS;
  const ziel = sicheresZiel(nutzlast.ziel);
  return {
    ziel,
    nutzer: nutzlast.nutzer,
    mail: nutzlast.mail,
    aboArt: nutzlast.aboArt,
    zaehlen: true,
  };
}

/** Das Journal-Detail eines gezählten Klicks (`abo_klick`).
 *
 *  `abo_art` steht nur da, wenn das Token eine Art trägt. Bei alten Tokens
 *  fehlt das Feld ganz: der Rollup zählt sie dann als „unbekannt", statt eine
 *  Art zu raten. */
export function klickDetail(
  ergebnis: Pick<KlickErgebnis, "ziel" | "mail" | "aboArt">,
): { mail: string; zielart: string; abo_art?: AboArt } {
  const detail: { mail: string; zielart: string; abo_art?: AboArt } = {
    mail: ergebnis.mail,
    zielart: zielart(ergebnis.ziel),
  };
  if (ergebnis.aboArt) detail.abo_art = ergebnis.aboArt;
  return detail;
}

/** Das erste Pfadsegment als grobe Art des Ziels („pdf", „vorlage", „person").
 *
 *  Reicht, um zu beantworten „wohin führen Alert-Klicks eigentlich"; der volle
 *  Pfad steht ohnehin nicht im Journal-Detail, weil er die Query trüge. */
export function zielart(ziel: string): string {
  // Der Feedback-Knopf der Abo-Mails führt auf `/?feedback-mail=…`; als
  // „start" verschwände er unter den Klicks auf die Startseite.
  if (leseFeedbackParam(String(ziel ?? "").split("?")[1] ?? "") !== null) return "feedback";
  const ohneQuery = String(ziel ?? "").split(/[?#]/)[0];
  const erstes = ohneQuery.split("/").filter(Boolean)[0];
  return erstes || "start";
}
