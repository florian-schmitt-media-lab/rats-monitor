"""Abzug jeder verschickten Abo-Mail: `abos/mails/<mail_id>.json` im privaten Bucket.

**Wozu:** Jede Abo-Mail trägt unten den Knopf „Feedback zu dieser Mail". Wer
ihn drückt, landet im Feedback-Dialog des Ratsmonitors, und das Feedback soll
sagen, welche Mail gemeint war, an wen sie ging und wie sie aussah. Die Mail
selbst kann das nicht mitschicken (die URL trägt keine Adresse und kein HTML),
also legt der Versand nach jeder zugestellten Mail einen Abzug ab, und der
Knopf trägt nur dessen signierte Id (`analytics_pseudonym.mailfeedback_token`).

**Drei Dinge, die man dem Modul nicht ansieht:**

1. **Der Prefix MUSS unter `abos/` liegen.** Der App-SA darf im privaten
   Bucket nur unterhalb von `abos/` und `analytics/` schreiben (bedingte
   IAM-Bindung, `docs/infra.md`). Ein anderer Prefix wäre ein stiller 403.
2. **Archivieren wirft nie.** Die Mail ist da schon zugestellt; ein fehlender
   Abzug kostet nur den Bezug im Feedback, ein Fehler hier kostete die
   Zustellmarke (Doppelversand im nächsten Lauf).
3. **Die Id ist Teil eines GCS-Schlüssels** und kommt im Feedback-Weg von
   außen zurück. `MAIL_ID_RE` ist deshalb die Grenze: kein Schlüssel ohne
   passende Id (Zwilling `frontend/lib/mail-feedback/bezug.ts`).

Aufbewahrung: 180 Tage per Lifecycle-Regel am Bucket (`setup_feedback_gcp.sh`).
"""
import datetime
import hashlib
import json
import re
import secrets

import s3util

PREFIX = "abos/mails/"

#: `<YYYYMMDD>-<bis 8 Zeichen Abo-Id>-<8 hex>`. Tag und Abo wie
#: `abo_mail.mail_kennung` (lesbar, sortierbar), dazu ein Zufallsteil (oder
#: der Hash der Saat), denn dasselbe Abo kann am selben Tag zweimal mailen.
MAIL_ID_RE = re.compile(r"\d{8}-[A-Za-z0-9_-]{0,8}-[0-9a-f]{8}")

_ABO_ZEICHEN = re.compile(r"[^A-Za-z0-9_-]")


def neue_mail_id(abo_id, heute=None, *, saat: str = None) -> str:
    """Mit `saat` (dem Idempotency-Key des Versands) stabil: baut ein Lauf
    dieselbe Mail neu, weil der erste Versand im Timeout hing, spielt Resend
    die erste Mail aus (24 Stunden lang, also auch über Mitternacht), und
    deren Knopf muss auf denselben Abzug zeigen. Der Tag fällt dann aus der
    Id heraus (`00000000`), denn den Tag des ersten Versuchs kennt der
    zweite nicht; der Abzug trägt seinen Versandzeitpunkt ohnehin selbst."""
    abo = _ABO_ZEICHEN.sub("", str(abo_id or ""))[:8]
    if saat:
        return f"00000000-{abo}-{hashlib.sha256(saat.encode('utf-8')).hexdigest()[:8]}"
    d = heute or datetime.date.today()
    return f"{d.strftime('%Y%m%d')}-{abo}-{secrets.token_hex(4)}"


def schluessel(mail_id: str) -> str:
    if not isinstance(mail_id, str) or not MAIL_ID_RE.fullmatch(mail_id):
        raise ValueError(f"keine Mail-Id: {mail_id!r}")
    return f"{PREFIX}{mail_id}.json"


def _bucket():
    name = s3util._ENV.get("FEEDBACK_GCS_BUCKET")
    if not name:
        raise RuntimeError("FEEDBACK_GCS_BUCKET ist nicht gesetzt")
    return s3util.get_bucket(name)


def archiviere(archiv: dict, *, bucket=None) -> bool:
    """Den Abzug schreiben, create-only. Rückgabe nur zur Information."""
    try:
        key = schluessel((archiv or {}).get("mail_id"))
        s3util.put_bytes(
            bucket if bucket is not None else _bucket(), key,
            json.dumps(archiv, ensure_ascii=False, separators=(",", ":")).encode(),
            content_type="application/json; charset=utf-8",
            cache_control="no-store", if_generation_match=0)
        return True
    except Exception as exc:  # noqa: BLE001 — die Mail ist schon zugestellt
        print(f"[mail-archiv] Abzug nicht geschrieben: {exc!r}", flush=True)
        return False
