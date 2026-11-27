"""Tests für den Foto-Cache (scrape_stammdaten.cache_foto): Portraits werden nach
GCS gespiegelt (kein Hotlinking auf die RIS-Hosts), idempotent über die Objekt-
Existenz. Fake-Session + Fake-Bucket, kein Netz/kein echtes GCS."""
import scrape_stammdaten as SS

JPEG = b"\xff\xd8\xff\xe0" + b"x" * 40   # JPEG-Magic + Fuellbytes


class FakeBlob:
    def __init__(self, store, key):
        self.store, self.key, self.cache_control = store, key, None
    @property
    def size(self):
        return len(self.store[self.key]) if self.key in self.store else None
    def upload_from_string(self, data, content_type=None):
        self.store[self.key] = data


class FakeBucket:
    def __init__(self):
        self.store = {}
    def get_blob(self, key):
        return FakeBlob(self.store, key) if key in self.store else None
    def blob(self, key):
        return FakeBlob(self.store, key)


class FakeResp:
    def __init__(self, content, ctype="image/jpeg", status=200):
        self.content, self.status_code = content, status
        self.headers = {"content-type": ctype}
    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(str(self.status_code))


class FakeSession:
    def __init__(self, resp=None):
        self.resp, self.calls = resp, []
    def get(self, url, timeout=None):
        self.calls.append(url)
        return self.resp


def test_downloads_and_mirrors_to_gcs():
    bucket, sess = FakeBucket(), FakeSession(FakeResp(JPEG))
    key = SS.cache_foto(sess, bucket, "melle", "1599", "https://session.melle.info/bi/im/pe1599.jpg")
    assert key == "personen/foto/melle__1599.jpg"
    assert bucket.store[key] == JPEG
    assert len(sess.calls) == 1


def test_is_idempotent_no_redownload():
    bucket = FakeBucket()
    bucket.store["personen/foto/melle__1599.jpg"] = JPEG   # schon vorhanden
    sess = FakeSession()   # .get liefert None -> wuerde bei Aufruf krachen
    key = SS.cache_foto(sess, bucket, "melle", "1599", "https://x/im/pe1599.jpg")
    assert key == "personen/foto/melle__1599.jpg"
    assert sess.calls == []          # NICHT erneut geladen


def test_rejects_non_image_content():
    bucket = FakeBucket()
    sess = FakeSession(FakeResp(b"<html>404</html>", ctype="text/html"))
    key = SS.cache_foto(sess, bucket, "melle", "1599", "https://x/im/pe1599.jpg")
    assert key is None
    assert bucket.store == {}


def test_none_url_returns_none():
    assert SS.cache_foto(FakeSession(), FakeBucket(), "melle", "1", None) is None


def test_rejects_placeholder_default_image_without_download():
    # Manche Portale zeigen fuer Personen ohne Portrait default_m.svg — reine Platzhalter,
    # die nie als "Foto" gecacht/angezeigt werden duerfen. Kein Download-Versuch.
    bucket, sess = FakeBucket(), FakeSession()
    url = "https://ris.example/library/media/images/default_m.svg"
    assert SS.cache_foto(sess, bucket, "probehain", "X_Y", url) is None
    assert sess.calls == [] and bucket.store == {}


def test_rejects_placeholder_default_with_query():
    assert SS.cache_foto(FakeSession(), FakeBucket(), "melle", "1",
                         "https://x/images/DEFAULT_W.PNG?v=2") is None


def test_rejects_known_placeholder_bytes():
    # Der ALLRIS-Publickiosk liefert fuer Personen ohne Portrait ein generisches
    # "Leider noch kein Bild vorhanden."-JPEG (150x150, stabiler Inhalt) mit
    # 200/image/jpeg — nur ueber den Inhalts-Hash erkennbar.
    import hashlib
    placeholder = b"\xff\xd8\xff\xe0" + b"ALLRIS-Platzhalter"
    SS._PLACEHOLDER_MD5.add(hashlib.md5(placeholder).hexdigest())
    try:
        bucket = FakeBucket()
        sess = FakeSession(FakeResp(placeholder))
        assert SS.cache_foto(sess, bucket, "oparla", "9", "https://x/kp020?pic") is None
        assert bucket.store == {}
    finally:
        SS._PLACEHOLDER_MD5.discard(hashlib.md5(placeholder).hexdigest())


def test_rejects_svg_content_even_with_image_ctype():
    # Ein als image/svg+xml ausgeliefertes Platzhalter-SVG passiert den
    # ctype.startswith("image/")-Check — muss trotzdem verworfen werden.
    bucket = FakeBucket()
    sess = FakeSession(FakeResp(b'<?xml version="1.0"?><svg xmlns="..."></svg>',
                                ctype="image/svg+xml"))
    assert SS.cache_foto(sess, bucket, "melle", "2", "https://x/im/silhouette.svg") is None
    assert bucket.store == {}


def test_apply_enrichment_merges_nonempty_plus_foto_key():
    prec = {"slug": "melle", "source_id": "1", "name": "A", "fraktion": "CDU"}
    det = {"email": "a@b.de", "anschrift": "Melle", "telefon": None,
           "mobil": None, "foto_url": "http://x/p.jpg"}
    out = SS.apply_enrichment(prec, det, foto_key="personen/foto/melle__1.jpg")
    assert out["email"] == "a@b.de" and out["anschrift"] == "Melle"
    assert out["foto_url"] == "http://x/p.jpg"
    assert out["foto_key"] == "personen/foto/melle__1.jpg"
    assert out["fraktion"] == "CDU"                 # Basisfeld bleibt
    assert out.get("telefon") is None               # None wird NICHT gesetzt


def test_apply_enrichment_without_foto_key():
    out = SS.apply_enrichment({"name": "A"}, {"gender": "female"})
    assert out["gender"] == "female" and "foto_key" not in out
