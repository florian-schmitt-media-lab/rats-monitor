// Kurzlebiges Abo-Token — die TS-Hälfte von `abo_auth.py` im Pipeline-Repo.
//
// **ZWILLINGS-IMPLEMENTIERUNG.** Format und Normalisierung müssen exakt zu
// `abo_auth.signiere`/`abo_auth.pruefe` passen; wer hier etwas ändert, zieht
// die Python-Seite nach (und umgekehrt). Signiert wird nur hier, geprüft nur
// dort — der Browser trägt das Token bloß weiter.
//
// **Warum es das gibt:** Die Themen-Seite ruft den Abo-Dienst direkt aus dem
// Browser (eine Vorschau dauert 40 bis 90 Sekunden und liefe in das Zeitlimit
// einer Vercel-Funktion). Der Dienst steht damit offen im Netz. Bis hierher
// war die Adresse selbst der einzige „Schlüssel" zu einer Abo-Liste, und die
// Antwort maskierte sie — eine Krücke, kein Zugriffsschutz. Seit dem
// Login-Zwang kennt Next die Adresse aus der Anmeldung und kann sie
// beglaubigen.

import { createHmac } from "crypto";

/** 15 Minuten — lang genug für eine 90-Sekunden-Vorschau, kurz genug, dass
 *  ein aus dem Netzwerk-Tab kopiertes Token schnell wertlos ist. */
export const ABO_TOKEN_GUELTIG_MS = 15 * 60 * 1000;

/** Dieselbe Vergleichsform wie `abo_auth.normiere` und `abo_service._normiert`. */
export function normiereEmail(email: string): string {
  return (email ?? "").trim().toLowerCase();
}

/**
 * Signiert `email` bis `ablaufMs` zu `base64url(JSON).base64url(HMAC)`.
 *
 * Die Nutzlast wird als kompaktes JSON ohne Leerzeichen serialisiert und die
 * Schlüsselreihenfolge (`email`, dann `exp`) festgehalten — Python signiert
 * exakt dieselbe Zeichenkette, und schon ein Leerzeichen Unterschied würde
 * jede Prüfung scheitern lassen.
 */
export function signiereAboToken(
  email: string,
  ablaufMs: number,
  secret: string
): string {
  const nutzlast = Buffer.from(
    JSON.stringify({ email: normiereEmail(email), exp: Math.floor(ablaufMs / 1000) })
  ).toString("base64url");
  const sig = createHmac("sha256", secret).update(nutzlast).digest("base64url");
  return `${nutzlast}.${sig}`;
}
