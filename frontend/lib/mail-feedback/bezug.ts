// Der Bezug eines Feedbacks auf die Abo-Mail, aus der es kam.
//
// Der Knopf „Feedback zu dieser Mail geben" trägt ein signiertes Token mit
// nur der Mail-Id (`analytics_pseudonym.mailfeedback_token`, Präfix
// `mailfb:`). Was die Mail war, an wen sie ging und wie sie aussah, liegt als
// Abzug im privaten Bucket (`abos/mails/<id>.json`, `mail_archiv.py`). Hier
// wird das Token geprüft und der Abzug zu einem schlanken Bezug verdichtet,
// der am Feedback-Datensatz und in der Entwickler-Mail steht. Das HTML der
// Mail bleibt im Bucket; die Übersicht zeigt es über eine Admin-Route.
//
// Server-only (Buffer/crypto über `pruefeSigniert`).

import { pruefeSigniert } from "@/lib/analytics/kennung";

export type MailArt = "thema" | "person" | "gremium" | "storyalarm";

export type MailBezug = {
  mailId: string;
  art?: MailArt;
  takt?: string;
  betreff?: string;
  /** ISO-Zeit des Versands (UTC, `…Z`). */
  gesendet?: string;
  /** Adresse, an die die Mail ging (kann eine Zusatz-Adresse sein). */
  empfaenger?: string;
  abos?: { aboId: string; titel: string }[];
  /** Wer beim Absenden angemeldet war; weicht bei weitergeleiteten Mails ab. */
  angemeldetAls?: string;
  /** Token gültig, aber kein Abzug (abgelaufen oder nie geschrieben). */
  abzugFehlt?: boolean;
  /** Aus einer Mail geöffnet, aber ohne gültiges Token (Mail ohne Secret
   *  verschickt, Token vom Mailprogramm abgeschnitten). `mailId` ist leer. */
  ohneBezug?: boolean;
};

/** Zwilling von `mail_archiv.MAIL_ID_RE`; die Id wird Teil eines GCS-Schlüssels. */
const MAIL_ID_RE = /^\d{8}-[A-Za-z0-9_-]{0,8}-[0-9a-f]{8}$/;

export function istMailId(id: unknown): id is string {
  return typeof id === "string" && MAIL_ID_RE.test(id);
}

/** Die Mail-Id aus dem Token des Feedback-Knopfs, oder null. */
export function pruefeMailFeedbackToken(
  token: string | null | undefined,
  secret: string,
): string | null {
  const daten = pruefeSigniert(token, secret, "mailfb:");
  const m = (daten as { m?: unknown } | null)?.m;
  return istMailId(m) ? m : null;
}

const ARTEN: readonly MailArt[] = ["thema", "person", "gremium", "storyalarm"];

function text(v: unknown, max = 300): string | undefined {
  return typeof v === "string" && v ? v.slice(0, max) : undefined;
}

/** Den Abzug auf das verdichten, was am Feedback stehen darf. Der Abzug kommt
 *  aus dem eigenen Bucket, wird aber trotzdem wie Fremdeingabe behandelt: er
 *  landet escaped in Mail und Übersicht, und nur Zeichenketten zählen. */
function verdichte(mailId: string, abzug: Record<string, unknown>): MailBezug {
  const bezug: MailBezug = { mailId };
  if (ARTEN.includes(abzug.art as MailArt)) bezug.art = abzug.art as MailArt;
  const felder = {
    takt: text(abzug.takt, 40),
    betreff: text(abzug.betreff),
    gesendet: text(abzug.gesendet, 40),
    empfaenger: text(abzug.empfaenger, 200),
  };
  for (const [k, v] of Object.entries(felder)) {
    if (v) (bezug as Record<string, unknown>)[k] = v;
  }
  if (Array.isArray(abzug.abos)) {
    bezug.abos = abzug.abos
      .filter((a): a is Record<string, unknown> => Boolean(a) && typeof a === "object")
      .map((a) => ({ aboId: text(a.abo_id, 80), titel: text(a.titel) ?? "" }))
      .filter((a): a is { aboId: string; titel: string } => Boolean(a.aboId))
      .slice(0, 50);
  }
  return bezug;
}

/** Token prüfen, Abzug lesen, Bezug bauen. Wirft nie: ein Feedback geht auch
 *  ohne Bezug durch. `null` heißt „kein gültiges Token". */
export async function ermittleMailBezug(
  token: string | null | undefined,
  opts: {
    secret: string;
    lese: (mailId: string) => Promise<unknown>;
    angemeldetAls?: string | null;
  },
): Promise<MailBezug | null> {
  const mailId = pruefeMailFeedbackToken(token, opts.secret);
  if (!mailId) return null;
  let abzug: unknown = null;
  try {
    abzug = await opts.lese(mailId);
  } catch (err) {
    console.error("[mail-feedback] Abzug nicht lesbar:", err);
  }
  const bezug: MailBezug =
    abzug && typeof abzug === "object"
      ? verdichte(mailId, abzug as Record<string, unknown>)
      : { mailId, abzugFehlt: true };
  if (opts.angemeldetAls) bezug.angemeldetAls = opts.angemeldetAls;
  return bezug;
}
