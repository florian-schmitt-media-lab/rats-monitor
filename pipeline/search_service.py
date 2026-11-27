"""Cloud-Run-Service der Volltextsuche: haelt die FTS5-DB lokal (im tmpfs-RAM)
und beantwortet `GET /search?q=…` mit einer JSON-Trefferliste.

Ersetzt den bisherigen clientseitigen sql.js-httpvfs-Pfad (viele sequentielle
1-KB-Range-Requests -> 35-51 s Kaltstart) durch eine serverseitige FTS5-Query
(~0,3 s warm). Laedt die aktuelle, content-gehashte DB (aus dem
search-manifest.json) einmal beim Cold-Start herunter, cacht sie und swappt sie
hot, sobald der naechtliche Rebuild / stuendliche Append eine neue Hash-Version
schreibt.

Betrieb: scale-to-zero Cloud Run (min-instances=0). Der erste Request nach einer
Leerlaufphase zahlt den DB-Download als Cold-Start, danach ist alles warm.
Nennt das Manifest eine zstd-Kopie (`db_zst`), lädt er die (ein Drittel der
Bytes) und entpackt im selben Strom; jede Panne fällt auf die normale DB
zurück (s. `download_zst`, `zst_quelle`). Eine neue Hash-Version lädt eine warme
Instanz im Hintergrund und tauscht erst, wenn sie komplett da ist
(stale-while-revalidate, s. `DbHolder`); kein Request wartet darauf.
Entrypoint fuer gunicorn: `search_service:app`.

Gesucht wird ausschließlich in ÖFFENTLICHEN GCS-Daten (dieselben, die auch
das Frontend direkt lädt). Die Query-Sanitisierung (FTS5-Injection-Schutz)
liegt in search_query.build_match_query.

**Seit dem Analytics-Umbau schreibt der Service auch** (SPEC §7): je Suchanfrage
ein Journal-Objekt in den PRIVATEN Feedback-Bucket. Das ist kein Nebenher,
sondern der Grund, warum die Zählung überhaupt trägt: der Browser spricht
direkt mit diesem Service, vorbei an Vercel und an jedem Adblocker-Filter für
die App-Domain. Sechs Regeln dazu, die man dem Code nicht ansieht:

1. **Der SUCHBEGRIFF steht NICHT im Journal** (Recherchegeheimnis). Gezählt
   wird "hat gesucht" samt Trefferzahl; der Begriff läuft weiter über
   `/api/suchbegriff` ins Protokoll.
2. **Signierte Kennung statt nacktem Pseudonym.** Der Service ist
   `--allow-unauthenticated`; ein Pseudonym im Query-Parameter könnte jeder
   fälschen. Die Kennung trägt deshalb eine HMAC-Signatur
   (`analytics_pseudonym` prüft sie). Ohne Env-Secret gilt KEINE Kennung,
   dieselbe fail-closed-Regel wie `abo_auth.pruefe`.
3. **Fail-open, immer.** Der Write läuft nach dem Antwort-Bau und schluckt
   jeden Fehler; eine Suche darf an der Telemetrie nie scheitern.
4. **Ein Deckel je Kennung und Tag**, weil ein Objekt je Suchanfrage bei echter
   Suchfrequenz ein paar Dutzend am Tag sind. Ein Skript auf dem offenen
   Endpunkt wäre etwas anderes.
5. **Die Kennung steht im HEADER `X-Nutzungs-Kennung`, nicht in der Query.**
   Cloud Run protokolliert `httpRequest.requestUrl` vollständig. Mit der
   Kennung im Query-Parameter stünde in Cloud Logging je Suche
   `q=<Begriff>&nk=<base64({p:<pseudonym>,…})>` — trivial dekodierbar, und
   damit läge die Verknüpfung Suchbegriff↔Pseudonym in einem DRITTEN Speicher,
   den weder die Löschroutine noch die Datenschutz-Zusage aus SPEC §11
   abdeckt (Pseudonyme gelten als personenbezogen und bleiben im privaten
   Bucket). Der Query-Parameter `nk` bleibt als RÜCKFALL bestehen: ein
   Frontend-Deploy erreicht nicht jeden offenen Tab sofort, und diese Tabs
   sollen bis zum Reload nicht anonym zählen. Der Header gewinnt, wenn beides
   da ist.
   Ein eigener Header ist kein „simple header", löst also einen
   CORS-Preflight aus. Deshalb beantwortet der Dienst `OPTIONS /search` und
   nennt in `after_request` erlaubte Header, Methoden und ein `Max-Age` von
   24 h. **Das Max-Age ist der Grund, warum der Preflight keine Latenz
   kostet:** er passiert einmal am Tag je Origin, nicht je Suche.
6. **Ohne gültige Kennung wird gar nicht gezählt.** Denselben Endpunkt fragen
   auch `abo_service`/`abo_lauf` per HTTP ab (Env `SEARCH_URL`); ein einziger
   Abo-Lauf setzt Dutzende Suchen ab und dominierte damit die Kennzahl
   `suchen`. Das Warum in voller Länge steht am Docstring von `zaehle`.

Env (neu): ANALYTICS_PSEUDONYM_SECRET, FEEDBACK_GCS_BUCKET.
"""
import os
import sqlite3
import tempfile
import threading
import time

from flask import Flask, jsonify, request

import analytics_journal as aj
import analytics_pseudonym as ap
import s3util
import search_query as sq

MANIFEST_KEY = "data/search-manifest.json"
# Wie lange ein einmal geladener DB-Stand genutzt wird, bevor erneut gegen das
# Manifest auf eine neue Hash-Version geprueft wird. Kurz genug, dass ein
# naechtlicher Rebuild zeitnah greift, lang genug, dass nicht jeder Request das
# Manifest liest.
RELOAD_TTL = int(os.environ.get("SEARCH_RELOAD_TTL", "120"))
# Höchstens so viele Journal-Objekte je Kennung und Tag. 500 liegt weit über
# dem, was ein Mensch an einem Tag sucht, und weit unter dem, was ein Skript
# an Objekten anlegen könnte. In-Memory: der Deckel ist eine Kostenbremse,
# keine Zugangssperre — über mehrere Instanzen hinweg zählt jede für sich.
JOURNAL_DECKEL = int(os.environ.get("ANALYTICS_JOURNAL_DECKEL", "500"))
#: Der Header, in dem die signierte Nutzungs-Kennung steht (s. Regel 5 oben).
KENNUNG_HEADER = "X-Nutzungs-Kennung"
#: Wie lange der Browser den Preflight behalten darf. 24 h, damit die Kennung
#: nicht je Suche eine zweite Runde kostet.
PREFLIGHT_MAX_AGE = "86400"
#: Wie lange die Anfrage auf die geladene DB gewartet hat, in ganzen ms. Daran
#: erkennt das Frontend den Kaltstart: es markiert sein PostHog-Ereignis
#: `ladezeit` (art=suche) mit lage kalt/warm. Eine warme Instanz meldet ~0.
#: Der Browser liest den Header nur, weil `after_request` ihn per
#: `Access-Control-Expose-Headers` freigibt, sonst liefert `headers.get()` null.
WARTEZEIT_HEADER = "X-Such-Db-Wartezeit-Ms"


class Tagesdeckel:
    """Zählt Journal-Writes je Kennung und Tag; `darf` entscheidet und bucht.

    Der Tag kommt von außen (Europe/Berlin, `analytics_pseudonym.tag_berlin`),
    damit der Deckel dieselbe Tagesgrenze kennt wie die Journal-Objekte.
    Wechselt er, fällt der ganze Zähler weg — eine Instanz lebt selten länger
    als ein paar Stunden, ein Aufräumen je Kennung wäre Aufwand ohne Ertrag.
    """

    def __init__(self, grenze: int = JOURNAL_DECKEL):
        self._grenze = grenze
        self._lock = threading.Lock()
        self._tag = None
        self._zaehler = {}

    def darf(self, wer: str, tag: str) -> bool:
        with self._lock:
            if tag != self._tag:
                self._tag, self._zaehler = tag, {}
            gebucht = self._zaehler.get(wer, 0)
            if gebucht >= self._grenze:
                return False
            self._zaehler[wer] = gebucht + 1
            return True


#: Parallel-Download der Such-DB (transfer_manager, Threads) — per Default AUS.
#: Gemessen 2026-09-24 mit der 980-MiB-DB: GCS→Cloud Run deckelt bei ~60–70
#: MiB/s je Instanz, egal ob 1, 2 oder 4 vCPU, Threads oder Prozesse, sogar beim
#: Schreiben nach /dev/null. Der Einzel-Stream erreicht das mit ~0,3 vCPU; 8
#: Threads brauchen dafür die ganze vCPU und waren auf gen1 (gVisor) mit 21–72 s
#: sogar langsamer. Der Pfad bleibt, damit eine geänderte Netzlage ein
#: Env-Schalter ist (SEARCH_DL_WORKERS>1), kein Umbau.
DOWNLOAD_WORKERS = int(os.environ.get("SEARCH_DL_WORKERS", "1"))
DOWNLOAD_CHUNK_MIB = int(os.environ.get("SEARCH_DL_CHUNK_MIB", "32"))
#: So lange wartet `/warmup` höchstens auf einen laufenden Hintergrund-Tausch.
#: Cloud Run (request-based billing) drosselt die CPU, sobald kein Request mehr
#: offen ist; ein Download im Hintergrund kommt dann kaum voran. Der
#: Warmup-Ping des Explorers hält die Instanz deshalb wach, bis der Tausch
#: durch ist (~15 s), aber nie bis an das Request-Timeout (120 s).
WARMUP_REFRESH_WAIT = float(os.environ.get("SEARCH_WARMUP_REFRESH_WAIT", "60"))


def _entferne(pfad):
    try:
        os.remove(pfad)
    except OSError:
        pass


def _download_chunked(blob, filename, workers):
    from google.cloud.storage import transfer_manager
    transfer_manager.download_chunks_concurrently(
        blob, filename,
        chunk_size=DOWNLOAD_CHUNK_MIB * 2**20,
        worker_type=transfer_manager.THREAD,
        max_workers=workers,
    )


def download_db(blob, filename, workers=None, chunked=None) -> str:
    """Laedt `blob` nach `filename` und liefert die Methode, die getragen hat
    (fuers Log). Default ist der Einzel-Stream (s. DOWNLOAD_WORKERS). Mit
    workers>1 erst parallel in Stuecken, bei jedem Fehler Rueckfall auf den
    Einzel-Stream: langsamer, aber eine Suche, die 18 s braucht, ist besser
    als eine, die gar nicht antwortet."""
    workers = DOWNLOAD_WORKERS if workers is None else workers
    if workers > 1:
        try:
            (chunked or _download_chunked)(blob, filename, workers)
            return f"parallel {workers}x{DOWNLOAD_CHUNK_MIB} MiB"
        except Exception as e:  # noqa: BLE001
            print(f"search-db: Parallel-Download gescheitert, Rueckfall auf "
                  f"Einzel-Stream: {type(e).__name__}: {e}", flush=True)
    blob.download_to_filename(filename)
    return "einzel-stream"


def download_zst(blob, filename) -> str:
    """Lädt die zstd-komprimierte Kopie der DB und entpackt sie im selben
    Strom nach `filename` (keine zweite Datei im tmpfs). Gemessen 2026-09-24:
    zstd -3 macht aus 980 MiB 307 MiB, und weil GCS→Cloud Run bei ~60–70 MiB/s
    je Instanz deckelt, ist die kleinere Datei der einzige Hebel am Kaltstart.
    Ein abgeschnittener Strom wirft hier nicht zwingend; das fängt erst
    `pruefe_db` mit der entpackten Größe aus dem Manifest."""
    import zstandard
    with open(filename, "wb") as f:
        with zstandard.ZstdDecompressor().stream_writer(f, closefd=False) as w:
            blob.download_to_file(w)
    return f"zstd {getattr(blob, 'size', 0) / 2**20:.0f} MiB"


def zst_quelle(manifest: dict):
    """(zst_key, entpackte Größe), wenn das Manifest eine komprimierte Kopie
    GENAU der DB nennt, die unter `db` steht; sonst None.

    Die Bindung an `db` ist Absicht: ein Lauf, der das Manifest per
    `dict(prev)` fortschreibt, ohne `db_zst` zu kennen (alte Revision), trägt
    das `db_zst` der VORIGEN DB weiter. Ohne diese Prüfung lüde der Dienst
    unter dem neuen Key den alten Stand."""
    db = manifest.get("db")
    zst = manifest.get("db_zst")
    groesse = manifest.get("db_size")
    if not db or zst != f"{db}.zst":
        return None
    if not isinstance(groesse, int) or isinstance(groesse, bool) or groesse <= 0:
        return None
    return zst, groesse


def pruefe_db(pfad: str, erwartete_groesse=None) -> None:
    """Wirft, wenn die geladene Datei die laufende DB nicht ersetzen darf:
    Größe weicht vom GCS-Objekt ab (abgeschnittener Download) oder SQLite kann
    `docs`/`docs_fts` nicht lesen. Bewusst billig (zwei LIMIT-1-Queries), kein
    `integrity_check` über ~1 GB."""
    ist = os.path.getsize(pfad)
    if erwartete_groesse is not None and ist != erwartete_groesse:
        raise RuntimeError(f"Such-DB unvollständig: {ist} statt {erwartete_groesse} Bytes")
    con = sqlite3.connect(f"file:{pfad}?mode=ro&immutable=1", uri=True)
    try:
        con.execute("SELECT rowid FROM docs LIMIT 1").fetchall()
        con.execute("SELECT rowid FROM docs_fts LIMIT 1").fetchall()
    finally:
        con.close()


def needs_reload(cached_key, manifest_key) -> bool:
    """Neu laden, wenn das Manifest einen gueltigen, ANDEREN DB-Key nennt als der
    aktuell gecachte (oder noch gar nichts gecacht ist). Ein leerer Manifest-Key
    fuehrt NIE zu einem Reload (nicht auf 'nichts' umschwenken)."""
    return bool(manifest_key) and manifest_key != cached_key


class DbHolder:
    """Haelt die aktuell geladene DB (lokaler Pfad + Hash-Key) thread-sicher und
    laedt/swappt sie bei Bedarf. Jede Suche oeffnet eine eigene read-only
    immutable Connection auf die lokale Datei -> keine geteilte Connection, keine
    Thread-Locks in SQLite, volle Parallelitaet der Reads.

    **Stale-while-revalidate.** Nur der allererste Load (noch gar keine DB)
    blockiert den Request. Ist schon eine DB da und die TTL abgelaufen, laeuft
    Manifest-Check und Download der neuen Hash-Version in EINEM Hintergrund-
    Thread; bis der fertig ist, sucht jeder Request in der alten DB weiter.
    Vorher zahlte auf einer warmen Instanz je Manifest-Wechsel (der Append
    laeuft mehrmals am Tag) ein Nutzer ~18 s Download. Scheitert der Tausch,
    bleibt die alte DB und der naechste TTL-Ablauf versucht es erneut."""

    def __init__(self, bucket=None, reload_ttl: int = RELOAD_TTL, download=None,
                 download_komprimiert=None):
        self._bucket = bucket
        self._reload_ttl = reload_ttl
        self._download = download or download_db
        self._download_zst = download_komprimiert or download_zst
        # RLock: der Erst-Load haelt den Lock schon, wenn _download_and_swap
        # ihn fuer den Tausch noch einmal nimmt.
        self._lock = threading.RLock()
        self._key = None
        self._path = None
        self._checked_at = 0.0
        self._refresh = None  # laufender Hintergrund-Thread oder None

    def bucket(self):
        if self._bucket is None:
            self._bucket = s3util.get_client()
        return self._bucket

    @property
    def key(self):
        return self._key

    def _manifest(self) -> dict:
        m = s3util.get_json(self.bucket(), MANIFEST_KEY, default={}) or {}
        return m if isinstance(m, dict) else {}

    def path(self) -> str:
        """Lokaler Pfad der aktuellen DB. Ohne DB: blockierender Erst-Load unter
        dem Lock. Mit DB: nach Ablauf der TTL einen Hintergrund-Refresh
        anstossen (hoechstens einen gleichzeitig) und sofort den alten Pfad
        liefern."""
        with self._lock:
            if self._path is None:
                m = self._manifest()
                self._checked_at = time.monotonic()
                if needs_reload(self._key, m.get("db")):
                    self._download_and_swap(m["db"], zst_quelle(m))
                return self._path
            stale = (time.monotonic() - self._checked_at) >= self._reload_ttl
            if stale and self._refresh is None:
                self._checked_at = time.monotonic()
                self._refresh = threading.Thread(
                    target=self._refresh_im_hintergrund, name="search-db-refresh",
                    daemon=True)
                self._refresh.start()
            return self._path

    def wait_for_refresh(self, timeout=None) -> bool:
        """Wartet auf einen laufenden Hintergrund-Refresh. True, wenn keiner
        (mehr) laeuft."""
        t = self._refresh
        if t is not None:
            t.join(timeout)
            return not t.is_alive()
        return True

    def _refresh_im_hintergrund(self):
        try:
            m = self._manifest()
            if needs_reload(self._key, m.get("db")):
                self._download_and_swap(m["db"], zst_quelle(m))
        except Exception as e:  # noqa: BLE001 — alte DB bleibt, naechste TTL probiert neu
            print(f"search-db: Hintergrund-Tausch gescheitert, alte DB bleibt "
                  f"({self._key}): {type(e).__name__}: {e}", flush=True)
        finally:
            with self._lock:
                self._refresh = None

    def _lade_komprimiert(self, zst, ziel):
        """Versucht die komprimierte Kopie; liefert die Methode fürs Log oder
        None, wenn irgendetwas nicht trägt (dann lädt der Aufrufer die normale
        DB, die Datei `ziel` überschreibt er dabei)."""
        zkey, groesse = zst
        try:
            blob = self.bucket().get_blob(zkey)
            if blob is None:
                raise RuntimeError(f"Objekt fehlt in GCS: {zkey}")
            art = self._download_zst(blob, ziel)
            pruefe_db(ziel, groesse)
            return art
        except Exception as e:  # noqa: BLE001 — Rückfall auf die normale DB
            print(f"search-db: komprimierte Kopie untauglich, Rückfall auf die "
                  f"normale DB: {type(e).__name__}: {e}", flush=True)
            return None

    def _download_and_swap(self, key: str, zst=None):
        """`zst` = (Key, entpackte Größe) aus `zst_quelle` oder None."""
        tmp = tempfile.NamedTemporaryFile(prefix="search-", suffix=".db", delete=False)
        tmp.close()
        t0 = time.monotonic()
        try:
            art = self._lade_komprimiert(zst, tmp.name) if zst else None
            if art is None:
                blob = self.bucket().get_blob(key)
                if blob is None:
                    raise RuntimeError(f"Such-DB-Objekt fehlt in GCS: {key}")
                art = self._download(blob, tmp.name)
                pruefe_db(tmp.name, getattr(blob, "size", None))
        except BaseException:
            _entferne(tmp.name)
            raise
        dauer = time.monotonic() - t0
        mib = os.path.getsize(tmp.name) / 2**20
        # MiB/s bezogen auf die entpackte Größe; beim zstd-Pfad lief nur ein
        # Drittel davon über die Leitung (steht in `art`).
        print(f"search-db: {key} geladen in {dauer:.1f} s ({mib:.0f} MiB, "
              f"{mib / max(dauer, 1e-6):.0f} MiB/s effektiv, {art})", flush=True)
        # Der Tausch selbst ist eine Zuweisung unter dem Lock: ein Reader
        # bekommt entweder alt oder neu, nie etwas dazwischen. Die alte Datei
        # darf sofort weg — offene Connections lesen auf Linux weiter
        # (unlink, nicht truncate).
        with self._lock:
            old = self._path
            self._path, self._key = tmp.name, key
        if old:
            _entferne(old)

    def search(self, term: str, limit=None) -> list:
        # limit ist der roh durchgereichte ?limit=-Wert (str/int/None) — clamp_limit
        # macht daraus einen sicheren int in [1, MAX_LIMIT]; None -> Default 50.
        #
        # Zwei Versuche wegen des Tauschs: zwischen `path()` und dem Öffnen kann
        # `_download_and_swap` die alte Datei löschen (`unable to open database
        # file`). Offene Connections lesen weiter (unlink), nur das Öffnen
        # scheitert. Dann ist `_path` schon die neue DB, und der zweite Versuch
        # nimmt sie. Hat sich der Pfad nicht geändert, ist die aktuelle DB selbst
        # das Problem, und der Fehler geht nach oben.
        for versuch in (1, 2):
            path = self.path()
            try:
                con = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
                try:
                    return sq.run_search(con, term, limit=sq.clamp_limit(limit))
                finally:
                    con.close()
            except sqlite3.OperationalError:
                with self._lock:
                    getauscht = self._path != path
                if versuch == 2 or not getauscht:
                    raise


def create_app(holder: DbHolder = None, journal=None, deckel=None) -> Flask:
    app = Flask(__name__)
    holder = holder or DbHolder()
    deckel = deckel if deckel is not None else Tagesdeckel()

    def zaehle(kennung, treffer: int) -> None:
        """Eine Suche im Journal vermerken. Wirft nie (s. Modul-Docstring 3).

        **Ohne gültige Kennung wird NICHT gezählt** — das ist keine übertriebene
        Strenge, sondern der einzige Weg, `suchen` als Kennzahl zu retten.
        Derselbe Endpunkt wird nämlich auch maschinell befragt: `abo_service`/
        `abo_lauf` rufen ihn per HTTP (Env `SEARCH_URL`), und ein einziger
        Abo-Lauf setzt Dutzende Suchen ab. In Produktion belegt: zehn frische
        Journal-Objekte binnen Sekunden, alle `quelle: "search"`, alle ohne
        Nutzer, alle mit demselben Zeitstempel. Gezählt hätte `suchen` damit
        „wie oft hat die Pipeline den Index befragt", nicht „wie oft hat jemand
        recherchiert" — und `suchen` ist eine der vier Zielmetriken im
        Recherche-Output vor der Chefredaktion.

        Eine Lücke entsteht dadurch nicht: die App ist komplett
        anmeldepflichtig, jede echte Suche kommt aus einem angemeldeten Browser
        und trägt eine Kennung von `/api/nutzung/kennung`. Wer ohne Kennung
        anfragt, ist eine Maschine oder greift den offenen Endpunkt direkt ab.
        Ein `nutzer: null`-Ereignis wäre ohnehin wertlos gewesen: weder einem
        Nutzer noch der Ausschlussliste (SPEC §5.5) zuzuordnen, also nur
        geeignet, die Zahlen zu verfälschen.
        """
        pseudo = ap.kennung_pruefe(kennung)
        if not pseudo:
            return
        if not deckel.darf(pseudo, ap.tag_berlin()):
            return
        aj.sicher_schreibe("search", pseudo, [
            {"art": "feature", "name": "search_performed",
             "detail": {"treffer": treffer}}], journal=journal)

    def warte_auf_db() -> str:
        """Holt die geladene DB und liefert die Wartezeit in ms (als String für
        den Header). Blockiert nur beim Erst-Load; wer dabei am Lock ansteht,
        wartet mit und meldet das ebenso."""
        t0 = time.monotonic()
        holder.path()
        return str(int((time.monotonic() - t0) * 1000))

    @app.get("/health")
    def health():
        return jsonify(ok=True)

    @app.get("/warmup")
    def warmup():
        # Zieht die DB (Cold-Start-Kosten), damit die naechste echte Suche warm
        # ist. Das Frontend pingt das beim Aktivieren der Volltextsuche.
        # Seit dem Hintergrund-Tausch: läuft gerade einer, wartet der Warmup
        # (gedeckelt) darauf. Sonst käme der Download bei gedrosselter CPU
        # zwischen den Requests kaum voran (s. WARMUP_REFRESH_WAIT).
        # Gemessen wird nur der Erst-Load: das Warten auf einen Hintergrund-
        # Tausch ist kein Kaltstart, eine alte DB war ja schon da.
        wartezeit = warte_auf_db()
        holder.wait_for_refresh(WARMUP_REFRESH_WAIT)
        antwort = jsonify(ok=True, key=holder.key)
        antwort.headers[WARTEZEIT_HEADER] = wartezeit
        return antwort

    @app.get("/search")
    def search():
        # ?limit= optional (Default 50). Das Frontend schickt limit+1 als Lookahead,
        # um "es gibt mehr Treffer" zu erkennen ("Mehr laden"). clamp_limit deckelt.
        q = request.args.get("q", "")
        wartezeit = warte_auf_db()
        hits = holder.search(q, request.args.get("limit"))
        antwort = jsonify(hits)
        antwort.headers[WARTEZEIT_HEADER] = wartezeit
        # Erst die Antwort bauen, dann zählen: ein GCS-Schluckauf soll die
        # Trefferliste nicht anfassen können. Ein leeres `q` ist keine Suche,
        # sondern ein geleertes Suchfeld — und `/warmup` erst recht nicht.
        if q.strip():
            # Header VOR Query: die Query landet in den Cloud-Run-Request-Logs,
            # der Header nicht (s. Regel 5 im Modul-Docstring). Der Rückfall
            # bleibt für ausgelieferte Clients, die den Header noch nicht
            # schicken.
            kennung = request.headers.get(KENNUNG_HEADER) or request.args.get("nk")
            zaehle(kennung, len(hits))
        return antwort

    @app.route("/search", methods=["OPTIONS"])
    def search_preflight():
        # `X-Nutzungs-Kennung` ist kein „simple header": der Browser fragt vor
        # der Suche per OPTIONS nach. Flask beantwortete das zwar auch
        # automatisch, aber ohne die Erlaubnis-Header unten wäre der Preflight
        # abgelehnt und die Kennung fiele weg. Der Rumpf ist leer — alles
        # Nötige setzt `cors`.
        return "", 204

    @app.get("/terms")
    def terms():
        # Schreibvarianten des Suchbegriffs fuers PDF-Highlighting im Viewer —
        # Python bleibt die einzige Wahrheit dafuer (search_query.highlight_terms).
        # BEWUSST OHNE DB-Zugriff: reine String-Arbeit, antwortet also auch bei
        # kalter oder kaputter DB und kostet keinen Cold-Start-Download.
        q = request.args.get("q", "")
        resp = jsonify(q=q, terms=sq.highlight_terms(q))
        # Explizit, NICHT ueber den after_request-Hook: der setzt Cache-Control
        # nur per setdefault (30 s). Die Varianten einer Eingabe aendern sich nie
        # -> lange cachebar.
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    @app.after_request
    def cors(resp):
        # Oeffentliche, read-only Suche ueber oeffentliche Daten -> jede Origin darf.
        resp.headers["Access-Control-Allow-Origin"] = "*"
        # Ohne diese drei Zeilen lehnt der Browser den Preflight ab und die
        # Suche liefe ohne Kennung — die Zählung wäre still komplett anonym.
        # `Max-Age` macht den Preflight bezahlbar: einmal am Tag je Origin
        # statt einmal je Suche.
        resp.headers["Access-Control-Allow-Headers"] = KENNUNG_HEADER
        resp.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
        resp.headers["Access-Control-Max-Age"] = PREFLIGHT_MAX_AGE
        # Eigene Antwort-Header sieht der Browser nur, wenn sie hier freigegeben
        # sind (s. WARTEZEIT_HEADER). Ergänzen statt überschreiben, falls eine
        # Route schon etwas freigibt.
        frei = resp.headers.get("Access-Control-Expose-Headers")
        if not frei:
            resp.headers["Access-Control-Expose-Headers"] = WARTEZEIT_HEADER
        elif WARTEZEIT_HEADER.lower() not in frei.lower():
            resp.headers["Access-Control-Expose-Headers"] = \
                f"{frei}, {WARTEZEIT_HEADER}"
        resp.headers.setdefault("Cache-Control", "public, max-age=30")
        return resp

    return app


app = create_app()
