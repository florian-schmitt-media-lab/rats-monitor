"""Tests für `mail_archiv`: der Abzug jeder verschickten Abo-Mail im privaten
Bucket, auf den der Feedback-Knopf der Mail verweist."""
import datetime
import json

import pytest

import mail_archiv
from fake_gcs import FakeBucket


def test_mail_id_aus_tag_abo_und_zufall():
    a = mail_archiv.neue_mail_id("a1b2c3d4e5f6", datetime.date(2026, 10, 9))
    b = mail_archiv.neue_mail_id("a1b2c3d4e5f6", datetime.date(2026, 10, 9))
    assert a.startswith("20261009-a1b2c3d4-")
    assert a != b, "zwei Mails desselben Abos am selben Tag brauchen zwei Ids"
    assert mail_archiv.MAIL_ID_RE.fullmatch(a)


def test_mail_id_haelt_fremde_zeichen_aus_der_abo_id_heraus():
    mid = mail_archiv.neue_mail_id("../x/y", datetime.date(2026, 10, 9))
    assert mail_archiv.MAIL_ID_RE.fullmatch(mid)
    assert "/" not in mid and "." not in mid


def test_schluessel_liegt_unter_abos():
    # Der App-SA darf im privaten Bucket nur unterhalb von abos/ schreiben
    # (bedingte IAM-Bindung). Ein anderer Prefix wäre ein stiller 403.
    mid = mail_archiv.neue_mail_id("abc", datetime.date(2026, 10, 9))
    assert mail_archiv.schluessel(mid) == f"abos/mails/{mid}.json"


def test_schluessel_lehnt_kaputte_id_ab():
    with pytest.raises(ValueError):
        mail_archiv.schluessel("../../feedback/x")


def test_archiviere_schreibt_den_abzug():
    bucket = FakeBucket()
    mid = mail_archiv.neue_mail_id("abc", datetime.date(2026, 10, 9))
    assert mail_archiv.archiviere({"mail_id": mid, "betreff": "B", "html": "<p>x</p>"},
                                  bucket=bucket)
    assert bucket.json(f"abos/mails/{mid}.json")["betreff"] == "B"


def test_archiviere_wirft_nie():
    class Kaputt:
        def blob(self, key):
            raise RuntimeError("GCS weg")

    mid = mail_archiv.neue_mail_id("abc", datetime.date(2026, 10, 9))
    assert mail_archiv.archiviere({"mail_id": mid}, bucket=Kaputt()) is False
    assert mail_archiv.archiviere({"mail_id": "kaputt/../x"}, bucket=FakeBucket()) is False
    assert mail_archiv.archiviere(None, bucket=FakeBucket()) is False


def test_mail_id_aus_einer_saat_ist_stabil():
    """Gremien-Mails tragen einen Idempotency-Key: baut der nächste Lauf
    dieselbe Mail neu, weil der erste Versand im Timeout hing, spielt Resend
    die erste aus. Ihr Knopf muss auf denselben Abzug zeigen."""
    tag = datetime.date(2026, 10, 9)
    a = mail_archiv.neue_mail_id("gr-abo-1", tag, saat="gremien-abc")
    assert a == mail_archiv.neue_mail_id("gr-abo-1", tag, saat="gremien-abc")
    assert a != mail_archiv.neue_mail_id("gr-abo-1", tag, saat="gremien-xyz")
    assert mail_archiv.MAIL_ID_RE.fullmatch(a)
    # Auch über Mitternacht: der Stunden-Takt um 18:35 und der Morgen-Lauf um
    # 6:35 liegen innerhalb der 24 Stunden, in denen Resend wiederholt.
    morgen = tag + datetime.timedelta(days=1)
    assert a == mail_archiv.neue_mail_id("gr-abo-1", morgen, saat="gremien-abc")
