// Glue der Zugangsanfragen: Speicher im privaten Bucket, Versand über Resend,
// Meldung über das Fehler-Reporting. Die Logik liegt getestet in
// lib/zugang-ablauf.ts; hier steht nur, woher Speicher und Versand kommen.
//
//   zugang/anfragen.json   wer abgewiesen wurde (lib/zugang-anfrage.ts)
//   zugang/freigaben.json  was per Mail freigeschaltet ist (lib/zugang-freigaben.ts)

import { Resend } from "resend";
import { casUpdate, leseMitGeneration, type CasFileLike } from "./gcs-cas";
import { getPrivateBucket } from "./gcs-private-bucket";
import { parseRecipients } from "./mail-recipients";
import { reportServerError } from "./error-reporting/server-reporter";
import { parseAnfragen } from "./zugang-anfrage";
import { parseFreigaben, type Freigaben } from "./zugang-freigaben";
import type { AblaufDeps } from "./zugang-ablauf";

const ANFRAGEN = "zugang/anfragen.json";
const FREIGABEN = "zugang/freigaben.json";

function datei(key: string): CasFileLike {
  return getPrivateBucket().file(key) as unknown as CasFileLike;
}

export async function ladeFreigaben(): Promise<Freigaben> {
  return (await leseMitGeneration(datei(FREIGABEN), parseFreigaben)).wert;
}

/** Steht alles bereit, was die Abläufe brauchen? Sonst: Fehler mit Grund. */
function fehlendeKonfiguration(): string | null {
  if (!process.env.FEEDBACK_GCS_BUCKET) return "FEEDBACK_GCS_BUCKET";
  if (!process.env.USER_SESSION_SECRET) return "USER_SESSION_SECRET";
  if (!process.env.RESEND_API_KEY) return "RESEND_API_KEY";
  return null;
}

export function zugangDeps(kontext: { route: string; url: string }): AblaufDeps {
  const fehlt = fehlendeKonfiguration();
  if (fehlt) throw new Error(`Zugangsanfragen: ${fehlt} nicht gesetzt`);
  const resend = new Resend(process.env.RESEND_API_KEY);
  const from = process.env.FEEDBACK_FROM || "feedback@example.org";
  return {
    secret: process.env.USER_SESSION_SECRET!,
    jetzt: () => new Date(),
    basis: process.env.APP_BASE_URL,
    // Bewusst ERROR_REPORT_TO und nicht FEEDBACK_TO: die Anfrage geht nur an den Betreiber.
    betreiber: parseRecipients(process.env.ERROR_REPORT_TO || "absender@example.org"),
    ladeAnfragen: async () => (await leseMitGeneration(datei(ANFRAGEN), parseAnfragen)).wert,
    aendereAnfragen: (f) => casUpdate(datei(ANFRAGEN), parseAnfragen, f),
    aendereFreigaben: (f) => casUpdate(datei(FREIGABEN), parseFreigaben, f),
    async sende(m) {
      const { error } = await resend.emails.send({
        from,
        to: m.to,
        subject: m.subject,
        html: m.html,
        text: m.text,
        replyTo: m.replyTo ?? "absender@example.org",
      });
      if (error) throw new Error(`Resend: ${error.name}: ${error.message}`);
    },
    melden(err, step) {
      return reportServerError(err, {
        source: "server-api",
        url: kontext.url,
        custom_context: { route: kontext.route, step },
      });
    },
  };
}
