"""Storage-Helfer für den Ratsmonitor — Google Cloud Storage (GCS).

Früher S3/boto3, am 2026-06-19 auf GCS migriert. Lädt die App-Credentials
(Service-Account-JSON, base64-kodiert in GCP_SA_KEY) aus .env.local bzw. den
echten Env-Vars und stellt einen GCS-Bucket-Handle sowie idempotente Upload-/
JSON-Helfer bereit. Auf Cloud Run wird OHNE GCP_SA_KEY automatisch die
Service-Account-Identität (Application Default Credentials) verwendet.

Hinweis: Modul- und Funktionsnamen tragen aus Migrationsgründen weiter das
`s3`-Präfix (s3_key, s3_uri, get_client, …), sind aber vollständig GCS-backed.
Es gibt keinen boto3-/AWS-Code mehr. Siehe CLAUDE.md -> Infrastruktur.
"""
import os
import json
import base64
import random
import time
from urllib.parse import quote

from google.api_core import exceptions as gexc
from google.cloud import storage
from google.oauth2 import service_account

ROOT = os.path.dirname(os.path.abspath(__file__))
# .env.local liegt in der Repo-Wurzel (dort schreiben sie auch die Setup-Skripte),
# eine Ebene über pipeline/. Im Image fehlt sie, dort kommt alles aus der Job-Env.
ENV_PATH = os.path.join(os.path.dirname(ROOT), ".env.local")

# Adapter-Modell: pro Kommune ein eigener Präfix-Baum im Bucket:
#   <slug>/vorlagen/<datei>.pdf   – Original-PDFs
#   <slug>/meta/<name>.json       – Metadaten-JSON (Inkrementell-Lauf)
def vorlagen_prefix(slug: str) -> str:
    return f"{slug}/vorlagen"


def meta_prefix(slug: str) -> str:
    return f"{slug}/meta"


def load_env(path=ENV_PATH):
    env = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


# Reale Umgebungsvariablen (Cloud Run) haben Vorrang vor .env.local (lokal).
_ENV = {**load_env(), **{k: v for k, v in os.environ.items()}}
BUCKET = _ENV.get("GCS_BUCKET", "example-ratsmonitor-data")
PROJECT = _ENV.get("GCP_PROJECT") or _ENV.get("GOOGLE_CLOUD_PROJECT")
# Öffentliche Basis-URL der Vorlagen-PDFs. Die Objekte unter <slug>/vorlagen/
# sind public-read; ausgeliefert über den GCS-HTTPS-Endpoint (CloudFront-Ersatz).
# Überschreibbar (z.B. später eine eigene Domain via Load Balancer + Cloud CDN).
PUBLIC_BASE = _ENV.get("GCS_PUBLIC_BASE") or f"https://storage.googleapis.com/{BUCKET}"


def _credentials():
    """Service-Account aus GCP_SA_KEY (base64-JSON oder rohes JSON).

    Fehlt der Key (Cloud Run), wird None zurückgegeben -> der Client nutzt die
    Application Default Credentials der Laufzeit-Identität.
    """
    raw = _ENV.get("GCP_SA_KEY")
    if not raw:
        return None
    try:
        info = json.loads(base64.b64decode(raw))
    except Exception:
        info = json.loads(raw)
    return service_account.Credentials.from_service_account_info(info)


def get_client():
    """GCS-Bucket-Handle. (Name historisch; gibt einen Bucket, keinen Client.)

    Pro Thread einmal aufrufen — die Adapter halten den Handle in threading.local.
    """
    return get_bucket(BUCKET)


def get_bucket(name: str):
    """Bucket-Handle für einen BELIEBIGEN Bucket (z.B. den privaten Feedback-
    Bucket für die Kuratierungs-Overrides) mit denselben Credentials wie
    get_client()."""
    creds = _credentials()
    if creds is not None:
        client = storage.Client(project=PROJECT, credentials=creds)
    else:
        client = storage.Client(project=PROJECT) if PROJECT else storage.Client()
    return client.bucket(name)


def s3_key(slug: str, filename: str) -> str:
    return f"{vorlagen_prefix(slug)}/{filename}"


def vorlage_dir(slug: str, stem: str) -> str:
    """Ordner-pro-Vorlage: <slug>/vorlagen/<stem>/ (stem = sanitierter Dateiname
    ohne .pdf, identisch zum bisherigen Einzeldatei-Namen)."""
    return f"{vorlagen_prefix(slug)}/{stem}"


def doc_key(slug: str, stem: str, idx: int, rolle: str, label: str = None) -> str:
    """Objekt-Key eines Einzeldokuments im Ordner-pro-Vorlage-Layout.

    reihenfolge 0 / rolle 'vorlage'  -> <stem>/00_vorlage.pdf
    reihenfolge n / rolle 'anlage'   -> <stem>/<NN>_<sanitiertes-label>.pdf
    """
    from scrape_vorlagen import sanitize  # lokaler Import: vermeidet Zirkularität beim Modul-Load
    if rolle == "vorlage" or idx == 0:
        name = f"{idx:02d}_vorlage.pdf"
    else:
        lab = sanitize(label or rolle)[:80]
        name = f"{idx:02d}_{lab}.pdf"
    return f"{vorlage_dir(slug, stem)}/{name}"


def meta_key(slug: str, name: str) -> str:
    return f"{meta_prefix(slug)}/{name}"


def sitzungsdok_key(slug: str, sitzung_id: str, doktyp: str, doc_id: str) -> str:
    """Objekt-Key eines Sitzungsdokuments (Protokoll/BÜ/Tagesordnung ...).

    Layout: <slug>/sitzungen/<sitzung>/<doktyp>_<doc_id>.pdf
    Der doc_id (RIS-interne, stabile Dokument-ID) macht den Key idempotent -> die
    GCS-Existenz ist zugleich der zustandslose Dedup (wie bei den Vorlagen)."""
    from scrape_vorlagen import sanitize
    stem = sanitize(str(sitzung_id))[:80]
    name = f"{doktyp}_{sanitize(str(doc_id))}.pdf"
    return f"{slug}/sitzungen/{stem}/{name}"


def s3_uri(key: str) -> str:
    return f"gs://{BUCKET}/{key}"


def cdn_url(key: str):
    """Öffentliche GCS-URL für einen Objekt-Key (None bei leerem Key).

    Pfadsegmente werden URL-encodiert, '/' bleibt erhalten.
    """
    if not key:
        return None
    return f"{PUBLIC_BASE}/{quote(key, safe='/')}"


def object_exists(bucket, key: str):
    """Gibt die Objektgröße zurück, falls vorhanden, sonst None.

    get_blob() macht einen einzelnen GET (Metadaten) und liefert None, wenn das
    Objekt fehlt — damit identisch zum bisherigen HeadObject-Dedup.
    """
    blob = bucket.get_blob(key)
    return blob.size if blob is not None else None


def put_pdf_bytes(bucket, key: str, data: bytes, metadata=None):
    blob = bucket.blob(key)
    if metadata:
        blob.metadata = {k: str(v) for k, v in metadata.items()}
    blob.upload_from_string(data, content_type="application/pdf")


def put_bytes(bucket, key: str, data: bytes, content_type: str, cache_control: str = None,
              if_generation_match: int = None, metadata: dict = None):
    """Generischer Objekt-Upload (JSON-Index, Meta-Sidecars).

    if_generation_match: optionaler GCS-Precondition-Guard gegen Lost Updates
    (0 = nur anlegen, wenn das Objekt noch nicht existiert; sonst die per
    get_json_with_generation gelesene Generation). Bei Konflikt wirft GCS
    google.api_core.exceptions.PreconditionFailed. None (Default) = unbedingter
    Upload, exakt das Bestandsverhalten.

    metadata: benutzerdefinierte GCS-Objekt-Metadaten (Werte werden zu Strings).
    Sie stehen im list_blobs-Listing und sind damit die einzige Formatkennung,
    die sich über den ganzen Bestand auswerten lässt, ohne jedes Objekt einzeln
    zu lesen — bei zehntausenden Sidecars der Unterschied zwischen einem
    Listing je Kommune und ebenso vielen GETs. put_pdf_bytes konnte das schon.
    """
    blob = bucket.blob(key)
    if cache_control:
        blob.cache_control = cache_control
    if metadata:
        blob.metadata = {k: str(v) for k, v in metadata.items()}
    kwargs = {}
    if if_generation_match is not None:
        kwargs["if_generation_match"] = if_generation_match
    blob.upload_from_string(data, content_type=content_type, **kwargs)
    return getattr(blob, "generation", None)




# Wie oft ein überholter Lesevorgang neu ansetzen darf (s. get_json_with_generation).
GENERATION_VERSUCHE = 3


def get_json_with_generation(bucket, key: str, default=None):
    """Wie get_json, liefert zusätzlich die GCS-Generation des Objekts:
    (obj, generation); (default, 0) wenn das Objekt (noch) nicht existiert.
    Generation 0 taugt direkt als if_generation_match für „nur anlegen, wenn
    weiterhin niemand geschrieben hat" (Read-Merge-Write ohne Lost Update).

    Der Lesevorgang hat zwei Schritte: `get_blob` holt die Generation,
    `download_as_bytes` heftet genau diese Generation an die URL. Ersetzt ein
    zweiter Schreiber das Objekt dazwischen, antwortet GCS mit **404**, obwohl
    der Key existiert — am 2026-08-21 hat der stündliche Job so einen laufenden
    Backfill abgeschossen. Diese 404 heisst „deine Fassung ist überholt", nicht
    „weg": also das Blob neu holen und noch einmal lesen. Verschwindet der Key
    wirklich, ist das Ergebnis der leere Stand, kein Fehler."""
    for versuch in range(GENERATION_VERSUCHE):
        blob = bucket.get_blob(key)
        if blob is None:
            return default, 0
        try:
            return json.loads(blob.download_as_bytes()), blob.generation
        except gexc.NotFound:
            if versuch == GENERATION_VERSUCHE - 1:
                raise
    raise AssertionError("unerreichbar")


def _log(msg):
    # flush gehört in den Default, nicht in den Aufruf: ein übergebenes Log
    # nimmt nur die Nachricht entgegen (log=zeilen.append im Test).
    print(msg, flush=True)


# Wie oft ein Read-Merge-Write bei fremdem Zwischen-Schreiber neu ansetzt und
# wie lange er dazwischen wartet. Die Zahlen stammen aus der Abnahme gegen
# echtes GCS (2026-08-24): drei Prozesse im Dauerfeuer, 12 Runden je Prozess —
# mit 5 Versuchen OHNE Pause verlor einer von dreien den Wettlauf komplett.
CAS_VERSUCHE = 8
CAS_BACKOFF_SEK = 0.05


def cas_update(bucket, key: str, mutator, *, default=None,
               content_type: str = "application/json; charset=utf-8",
               cache_control: str = None, versuche: int = None, log=None,
               schlaf=None, mit_generation: bool = False):
    """Read-Merge-Write MIT Precondition: liest frisch, lässt `mutator` den
    neuen Stand bauen und schreibt ihn mit `if_generation_match` der gelesenen
    Generation. Gibt den geschriebenen Stand zurück (None = nicht geschrieben).

    Ohne diesen Weg verliert der zweite Schreiber still: beide lesen denselben
    Stand, beide schreiben das ganze Objekt, die früher geschriebene Änderung
    ist weg — ohne Fehler, ohne Log, ohne Spur.

    `mit_generation=True` gibt (Stand, Generation des eigenen Writes) zurück;
    daran erkennt eine Ableitung, ob die Quelle danach noch jemand schrieb
    (`s3split.nachziehen`).

    `mutator(alt)` bekommt den frischen Stand und gibt den neuen zurück; gibt
    er `None` zurück, wird NICHT geschrieben (das Objekt behält seine
    Generation und das Frontend seinen Cache).

    **Der mutator muss wiederholbar sein.** Bei einem Konflikt läuft er ein
    zweites Mal auf dem frischen Stand — er darf deshalb nichts ausserhalb
    hochzählen, ohne es zu Beginn zurückzusetzen, und den übergebenen Stand
    gefahrlos verändern (jeder Versuch liest neu).

    Zwei Rennen führen zurück an den Anfang: `PreconditionFailed` (jemand hat
    zwischen unserem GET und PUT geschrieben) und `NotFound` — das ist NICHT
    "Objekt weg", sondern "die Generation, die wir gerade gelesen haben, wurde
    unter uns ersetzt" (s. get_json_with_generation). Nach `versuche` Runden
    wird geworfen: still aufgeben wäre genau der Fehler, den diese Funktion
    behebt.
    """
    versuche = CAS_VERSUCHE if versuche is None else versuche
    schlaf = time.sleep if schlaf is None else schlaf
    letzter = None
    for runde in range(versuche):
        try:
            alt, generation = get_json_with_generation(bucket, key, default=default)
            neu = mutator(alt)
            if neu is None:
                return None
            geschrieben = put_bytes(bucket, key,
                                    json.dumps(neu, ensure_ascii=False).encode("utf-8"),
                                    content_type=content_type, cache_control=cache_control,
                                    if_generation_match=generation)
            return (neu, geschrieben) if mit_generation else neu
        except (gexc.PreconditionFailed, gexc.NotFound) as e:
            letzter = e
            (log or _log)(f"[s3util] {key} parallel geändert "
                          f"-> erneut lesen+mergen")
            # Warten, und zwar UNGLEICH lang: ohne Pause laufen zwei Schreiber
            # in einen Livelock (beide lesen gleich schnell neu und stossen
            # wieder zusammen), ohne Jitter warten sie im Gleichtakt und
            # treffen sich erneut.
            if runde + 1 < versuche:
                schlaf(CAS_BACKOFF_SEK * (2 ** runde) * (0.5 + random.random()))
    raise RuntimeError(
        f"{key}: {versuche} Versuche am fremden Schreiber gescheitert") from letzter


def get_json(bucket, key: str, default=None):
    """Liest ein JSON-Objekt aus GCS (default, falls das Objekt nicht existiert).

    Trägt denselben Retry wie `get_json_with_generation` — aus demselben Grund
    und mit derselben Begründung (s. dort): das Lesen hat zwei Schritte, und
    ein fremder Schreiber genau dazwischen macht daraus eine **404 auf einen
    existierenden Key**. Ohne den Retry stirbt jeder Leser an einer fremden
    Änderung, `load_index()` eingeschlossen.
    """
    for versuch in range(GENERATION_VERSUCHE):
        blob = bucket.get_blob(key)
        if blob is None:
            return default
        try:
            return json.loads(blob.download_as_bytes())
        except gexc.NotFound:
            if versuch == GENERATION_VERSUCHE - 1:
                raise
    raise AssertionError("unerreichbar")


def copy_object(bucket, src_key: str, dst_key: str):
    """Serverseitige Kopie innerhalb des Buckets (für Layout-Migrationen)."""
    bucket.copy_blob(bucket.blob(src_key), bucket, dst_key)


def delete_object(bucket, key: str):
    bucket.blob(key).delete()
