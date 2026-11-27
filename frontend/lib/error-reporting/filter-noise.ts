// Kanonischer Katalog bekannter Noise-Signaturen fuer das Error-Reporting.
//
// Zweck: Fehler herausfiltern, die ein echter User NIE zu sehen bekommt und
// die keinen App-Bug anzeigen (transiente Netzabbrueche, Extension-Muell,
// Cross-Realm-Rauschen), damit der Betreiber dafuer keine Debug-Mail bekommt.
//
// Leitplanke: IMMER so eng wie moeglich filtern. Ein Filter, der aus Versehen
// einen echten Fehler verschluckt, ist das schlimmere Ergebnis als eine
// ueberfluessige Mail. Deshalb koppeln die Aufrufer die breiteren Detektoren
// (z.B. isTransientNetworkError) bewusst an eine konkrete Best-Effort-Call-Site
// (siehe explorer-client.tsx, Warmup) statt sie global auf jeden Fehler zu
// werfen — sonst wuerde ein echt kaputter eigener Endpoint maskiert.

/**
 * Zieht eine Fehler-Message aus einem beliebigen Reject-Reason. Promise-
 * Rejections und window.onerror tragen keineswegs immer eine Error-Instanz:
 * es kann ein Plain-Object mit `.message` oder ein Bare-String sein. Alles
 * andere (null/undefined/Zahl/leeres Objekt) -> leerer String.
 */
export function extractMessage(reason: unknown): string {
  if (typeof reason === "string") return reason;
  if (reason instanceof Error) return reason.message;
  if (reason && typeof reason === "object" && "message" in reason) {
    const m = (reason as { message?: unknown }).message;
    if (typeof m === "string") return m;
  }
  return "";
}

/**
 * Der `name` eines Fehlers (z.B. "AbortError"), soweit vorhanden. Abbruch-
 * Fehler tragen ihre Signatur im Namen, nicht zuverlaessig in der Message.
 */
function extractName(reason: unknown): string {
  if (reason instanceof Error) return reason.name;
  if (reason && typeof reason === "object" && "name" in reason) {
    const n = (reason as { name?: unknown }).name;
    if (typeof n === "string") return n;
  }
  return "";
}

// Transport-/Abbruch-Fehler: die Anfrage bekam gar keine Antwort (Netzabbruch,
// DNS-Blip, Cold-Start-Timeout, Tab-Teardown waehrend eines laufenden Fetches).
// Das ist Umgebung, kein App-Bug. Bewusst NICHT enthalten: alles mit
// "HTTP <status>" — das ist eine echte Antwort des Dienstes und bleibt
// meldepflichtig.
const TRANSIENT_PATTERNS: RegExp[] = [
  /failed to fetch/i, // Chrome/Edge
  /load failed/i, // Safari/WebKit
  /networkerror when attempting to fetch/i, // Firefox
  /the network connection was lost/i, // iOS
  /the request timed out/i, // iOS
  /connection (was )?(lost|closed|refused|reset)/i,
  /\bcancell?ed\b/i, // "cancelled"/"canceled" (abgebrochener Request)
];

/**
 * True, wenn der Reason ein transienter Netz-/Transport-Fehler ist. Aufrufer
 * verwenden das an Best-Effort-Call-Sites (fire-and-forget-Pings), um solche
 * unsichtbaren Aussetzer nicht zu melden. Echte HTTP-Status-Fehler
 * ("… HTTP 500") matchen bewusst NICHT.
 */
export function isTransientNetworkError(reason: unknown): boolean {
  if (extractName(reason) === "AbortError") return true;
  const msg = extractMessage(reason);
  if (!msg) return false;
  return TRANSIENT_PATTERNS.some((re) => re.test(msg));
}
