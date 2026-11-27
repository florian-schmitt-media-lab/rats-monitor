// Lesezugriff auf den Abzug einer verschickten Abo-Mail im privaten Bucket
// (`abos/mails/<mailId>.json`, geschrieben von `mail_archiv.py` nach jedem
// Versand). Server-only.

import { getPrivateBucket } from "@/lib/gcs-private-bucket";
import { istMailId } from "@/lib/mail-feedback/bezug";

/** Der Abzug als Objekt, oder null, wenn es ihn nicht gibt. Wirft bei
 *  GCS-Fehlern; `ermittleMailBezug` fängt das ab. */
export async function leseMailAbzug(mailId: string): Promise<Record<string, unknown> | null> {
  if (!istMailId(mailId)) return null;
  const file = getPrivateBucket().file(`abos/mails/${mailId}.json`);
  try {
    const [buf] = await file.download();
    return JSON.parse(buf.toString("utf8")) as Record<string, unknown>;
  } catch (err) {
    if ((err as { code?: unknown })?.code === 404) return null;
    throw err;
  }
}
