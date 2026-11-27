// Die Admin-Ansicht einer verschickten Abo-Mail (/api/feedback-admin/<id>/mail).

/** Jedem Link das Ziel nehmen. Die Links einer Abo-Mail führen über
 *  `/api/klick` mit dem Pseudonym der Empfängerin im Token: ein Klick beim
 *  Nachsehen zählte als ihrer, und der Feedback-Knopf öffnete den Dialog
 *  unter fremdem Namen. Angesehen wird die Mail, nicht bedient. */
export function entschaerfeLinks(html: string): string {
  return html.replace(/(<a\b[^>]*?)\s+href\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi, "$1");
}

const APP_STANDARD = "https://ratsmonitor.example.org";

/** Link „Mail ansehen" für die Entwickler-Mail. Aus der festen App-Adresse
 *  (`APP_BASE_URL`, sonst die Produktionsdomain), nie aus dem Host-Header der
 *  Anfrage: sonst stünde in der Mail ein Link auf eine fremde Domain. */
export function mailAnsehenUrl(feedbackId: string, basis = process.env.APP_BASE_URL): string {
  const b = (basis || APP_STANDARD).replace(/\/+$/, "");
  return `${b}/api/feedback-admin/${encodeURIComponent(feedbackId)}/mail`;
}
