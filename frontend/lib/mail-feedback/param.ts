// Der Query-Parameter, mit dem der Knopf „Feedback zu dieser Mail geben" aus
// einer Abo-Mail den Feedback-Dialog öffnet (`/?feedback-mail=<token>`).
// Zwilling: `abo_mail.FEEDBACK_PARAM`. Bewusst ohne Krypto-Import: das Modul
// läuft im Browser (AppChrome), geprüft wird das Token erst auf dem Server.

export const FEEDBACK_MAIL_PARAM = "feedback-mail";

/** Das Token aus der Query; `""` = Dialog ohne Bezug öffnen, `null` = kein
 *  Feedback-Link. */
export function leseFeedbackParam(search: string): string | null {
  return new URLSearchParams(search).get(FEEDBACK_MAIL_PARAM);
}

/** Pfad samt Query und Anker ohne den Feedback-Parameter, damit Neuladen,
 *  Teilen und Zurück den Dialog nicht wieder öffnen. */
export function ohneFeedbackParam(pfad: string): string {
  const url = new URL(pfad, "http://x");
  url.searchParams.delete(FEEDBACK_MAIL_PARAM);
  return url.pathname + url.search + url.hash;
}
