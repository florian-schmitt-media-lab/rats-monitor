// Server-seitige Persistenz der Nutzer-Einstellungen im PRIVATEN GCS-Bucket
// (derselbe wie beim Feedback — PII, getrennt vom public-read Daten-Bucket).
// Ein Objekt pro Nutzer:
//   preferences/<sha256(email)>.json
//     — { email, hiddenStaedte, gebiet, gebietKommunenStand, region, theme,
//         textgroesse, heuteSpalte, mandSeite, mandZuletzt, mandAnsichten, aboArt,
//         gebietAnsicht,
//         updatedAt }
//
// Der Dateiname ist der Hash der E-Mail (keine Klartext-Adresse im Objekt-Key);
// die Adresse selbst steht nur IM JSON. Credentials/SA-Muster identisch zu
// lib/feedback-store.ts (FEEDBACK_GCP_SA_KEY, base64-SA-JSON). NUR aus
// Server-Code importieren (Node-only: Buffer + SDK).

import { createHash } from "crypto";
import {
  type UserPreferences,
  EMPTY_PREFERENCES,
  mergePreferences,
  parsePreferences,
} from "@/lib/preferences";
import { getPrivateBucket } from "@/lib/gcs-private-bucket";
import { reportServerError } from "@/lib/error-reporting/server-reporter";

const PREFIX = "preferences/";

// Bewusst derselbe private Bucket wie das Feedback (gleiche Privacy-Klasse,
// gleicher Least-Privilege-SA), nur unter einem anderen Prefix — Auflösung
// zentral in lib/gcs-private-bucket.ts.
const getBucket = getPrivateBucket;

/** Ist der Store konfiguriert? (Bucket-Name gesetzt.) */
export function isPreferencesStoreConfigured(): boolean {
  return Boolean(process.env.FEEDBACK_GCS_BUCKET);
}

/** Objekt-Key für einen Nutzer: preferences/<sha256(lowercased email)>.json */
function prefsKey(email: string): string {
  const hash = createHash("sha256").update(email.trim().toLowerCase()).digest("hex");
  return `${PREFIX}${hash}.json`;
}

/**
 * Lädt die Einstellungen eines Nutzers. Existiert noch keine Datei (oder ist
 * sie defekt), kommen die leeren Prefs zurück — parsePreferences härtet den
 * (nicht vertrauenswürdigen) Inhalt.
 */
export async function loadPreferences(email: string): Promise<UserPreferences> {
  const file = getBucket().file(prefsKey(email));
  const [exists] = await file.exists();
  if (!exists) return EMPTY_PREFERENCES;
  const [buf] = await file.download();
  try {
    return parsePreferences(JSON.parse(buf.toString("utf8")));
  } catch (err) {
    // Die Datei existiert (oben geprüft) → ein Parse-Fehler heißt echte
    // Korruption, nicht „noch keine Prefs". Melden statt still schlucken; der
    // Nutzer bekommt die leeren Prefs, damit die Seite trotzdem lädt.
    await reportServerError(err, {
      source: "server-manual",
      custom_context: { route: "preferences-load", key: prefsKey(email) },
    });
    return EMPTY_PREFERENCES;
  }
}

/**
 * Speichert die Einstellungen eines Nutzers (überschreibt das Objekt). Der
 * Input wird vorher durch parsePreferences bereinigt und dann über den Bestand
 * gelegt — welches Feld dabei woher kommt, regelt `mergePreferences`
 * (lib/preferences.ts, dort mit Test): nur die `gesendet`en Felder ändern
 * sich, das Altfeld `hiddenStaedte` bleibt erhalten, und `region`/`theme`/
 * `textgroesse` gehen nie auf „nie gewählt" zurück.
 */
export async function savePreferences(
  email: string,
  prefs: UserPreferences,
  gesendet: readonly string[],
): Promise<UserPreferences> {
  const bestand = await loadPreferences(email);
  const merged = mergePreferences(bestand, parsePreferences(prefs), gesendet);
  const record = {
    email: email.trim().toLowerCase(),
    ...merged,
    updatedAt: new Date().toISOString(),
  };
  await getBucket()
    .file(prefsKey(email))
    .save(JSON.stringify(record), {
      contentType: "application/json",
      resumable: false,
    });
  return merged;
}
