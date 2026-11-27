"""Core-Datenhaltung für den Ratsmonitor (kommunenübergreifend).

Eine einzige Tabelle `vorlagen` hält die normalisierten Vorlagen ALLER Kommunen
(Adapter-Modell: je RIS-Familie ein Adapter, etwa ALLRIS für den Landkreis
Osnabrück und SessionNet für Melle/GMH/Bersenbrück). Der
Primärschlüssel ist eine synthetische ID `"<slug>:<source_id>"`, damit IDs aus
verschiedenen RIS kollisionsfrei nebeneinander liegen.

Dieses Modul ist die einzige Stelle, die das DB-Schema kennt. Adapter erzeugen
normalisierte Record-Dicts und schreiben ausschließlich über die Helfer hier.

Record-Schema (dict), das Adapter liefern:
    slug, stadt, quelle, source_id, vorlagennummer, betreff, dienststelle,
    vorlagenart, freigabedatum (YYYY-MM-DD), detail_url
PDF-Phase ergänzt:
    pdf_dateiname, pdf_url, pdf_doc_id, dokument_label, s3_key, s3_url
Optional (Allris): volfdnr (int).
"""
import json
import os
import sqlite3

ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(ROOT, "ratsmonitor.db")

# Spalten der vereinheitlichten Tabelle (Reihenfolge = CREATE-Reihenfolge)
COLUMNS = [
    "id", "stadt", "slug", "quelle", "source_id", "volfdnr",
    "vorlagennummer", "betreff", "dienststelle", "vorlagenart",
    "freigabedatum", "detail_url",
    "pdf_dateiname", "pdf_url", "pdf_doc_id", "dokument_label",
    "s3_key", "s3_url", "kommune",
]

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS vorlagen (
    id              TEXT PRIMARY KEY,   -- "<slug>:<source_id>"
    stadt           TEXT,               -- Anzeigename (Melle, Bramsche, ...)
    slug            TEXT,               -- melle / georgsmarienhuette / bersenbrueck / ...
    quelle          TEXT,               -- allris / session
    source_id       TEXT,               -- native ID des RIS (volfdnr / __kvonr / getfile-id)
    volfdnr         INTEGER,            -- Allris-spezifisch (nullable)
    vorlagennummer  TEXT,
    betreff         TEXT,
    dienststelle    TEXT,
    vorlagenart     TEXT,
    freigabedatum   TEXT,               -- ISO YYYY-MM-DD (Freigabe- bzw. Sitzungsdatum)
    detail_url      TEXT,
    pdf_dateiname   TEXT,
    pdf_url         TEXT,
    pdf_doc_id      TEXT,
    dokument_label  TEXT,
    s3_key          TEXT,
    s3_url          TEXT,
    kommune         TEXT                -- Mitgliedskommune (Samtgemeinde-Aufsplittung), sonst = stadt
)
"""

# 1:n-Tabellen rund um die Vorlage (relationales Modell, Vorstufe Knowledge Graph).
# Die Vorlage selbst (Haupt-PDF) liegt zusätzlich als dokumente-Zeile rolle='vorlage',
# reihenfolge=0 vor; Anlagen folgen mit reihenfolge>=1. Das Sammeldokument (Allris-
# Bundle aus Vorlage+Anlagen) wird bewusst NICHT erfasst — wir holen die Einzelanlagen.
CREATE_DOKUMENTE_SQL = """
CREATE TABLE IF NOT EXISTS dokumente (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    vorlage_id    TEXT NOT NULL,        -- FK -> vorlagen.id
    slug          TEXT,
    reihenfolge   INTEGER,              -- 0 = Vorlage (Haupt-PDF), 1..n = Anlagen
    rolle         TEXT,                 -- 'vorlage' | 'anlage'
    label         TEXT,                 -- Anzeigename des Dokuments im RIS
    quelle_doc_id TEXT,                 -- RIS-interne Dokument-ID (doc…/getfile-id/…)
    pdf_url       TEXT,                 -- RIS-Original-URL
    s3_key        TEXT,
    s3_url        TEXT,
    bytes         INTEGER,
    sha256        TEXT,
    UNIQUE(vorlage_id, s3_key)
)
"""

# Beratungsfolge: durch welche Gremien die Vorlage (mit Datum + Status) läuft.
CREATE_BERATUNGEN_SQL = """
CREATE TABLE IF NOT EXISTS beratungen (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    vorlage_id    TEXT NOT NULL,        -- FK -> vorlagen.id
    slug          TEXT,
    reihenfolge   INTEGER,              -- Reihenfolge in der Beratungsfolge
    gremium       TEXT,                 -- z.B. "Ausschuss für Stadtentwicklung und Umwelt"
    sitzungsdatum TEXT,                 -- ISO YYYY-MM-DD (nullable, falls noch ohne Termin)
    status        TEXT,                 -- z.B. Vorberatung / Entscheidung / Erledigt
    beschluss     TEXT,                 -- z.B. "ungeändert beschlossen" (nullable)
    oeffentlich   INTEGER               -- 1 / 0 / NULL (unbekannt)
)
"""

# Sitzung-Entität: eine RIS-Sitzung (Gremium + Termin). Träger der Protokolle/
# Beschlussübersichten/Tagesordnungen, die - anders als Vorlagen - oft erst Wochen
# NACH der Sitzung veröffentlicht werden. Getrennt von `vorlagen`, weil eine
# Sitzung n Vorlagen berät und eigene (spät nachgelieferte) Dokumente trägt.
CREATE_SITZUNGEN_SQL = """
CREATE TABLE IF NOT EXISTS sitzungen (
    id            TEXT PRIMARY KEY,     -- "<slug>:<source_id>" (SILFDNR / __ksinr / Token)
    slug          TEXT, stadt TEXT, quelle TEXT,
    source_id     TEXT,
    gremium       TEXT,
    gremium_id    TEXT,                 -- FK -> gremien.id (nullable)
    sitzungsdatum TEXT,                 -- ISO YYYY-MM-DD
    oeffentlich   INTEGER,              -- 1 / 0 / NULL
    kommune       TEXT,                 -- Mitgliedskommune (Samtgemeinde-Aufsplittung)
    detail_url    TEXT,
    tops          TEXT,                 -- Tagesordnung als JSON-Liste (Schema s. s3sitzungen)
    tops_stand    TEXT                  -- ISO YYYY-MM-DD des Laufs, der die TOPs zuletzt ersetzte
)
"""

# Dokumente einer Sitzung (Protokoll/Niederschrift, Beschlussübersicht,
# Tagesordnung, Einladung ...). Content-Hash (sha256) + freigabedatum tragen die
# Korrektur-/Genehmigungs-Erkennung: gleicher s3_key + neuer Hash = Neufassung.
CREATE_SITZUNGSDOKUMENTE_SQL = """
CREATE TABLE IF NOT EXISTS sitzungsdokumente (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    sitzung_id    TEXT NOT NULL,        -- FK -> sitzungen.id
    slug          TEXT,
    doktyp        TEXT,                 -- protokoll|beschlussuebersicht|tagesordnung|einladung|sonstige
    status        TEXT,                 -- vorlaeufig|genehmigt|NULL (Protokoll-Reifegrad)
    label         TEXT,
    quelle_doc_id TEXT,
    pdf_url       TEXT,
    s3_key        TEXT,
    s3_url        TEXT,
    bytes         INTEGER,
    sha256        TEXT,
    freigabedatum TEXT,                 -- ISO YYYY-MM-DD (Veröffentlichung des Dokuments)
    UNIQUE(sitzung_id, s3_key)
)
"""

# Stammdaten ("Golden Records") je Kommune — Referenz für späteres NER/Entity-Linking.
CREATE_GREMIEN_SQL = """
CREATE TABLE IF NOT EXISTS gremien (
    id          TEXT PRIMARY KEY,       -- "<slug>:<source_id>"
    slug        TEXT, stadt TEXT, quelle TEXT,
    source_id   TEXT,
    name        TEXT, kurzname TEXT, art TEXT,
    detail_url  TEXT,
    kommune     TEXT                    -- Mitgliedsgemeinde des Amts-/Samtgemeinde-Portals
)
"""

CREATE_PERSONEN_SQL = """
CREATE TABLE IF NOT EXISTS personen (
    id          TEXT PRIMARY KEY,       -- "<slug>:<source_id>"
    slug        TEXT, stadt TEXT, quelle TEXT,
    source_id   TEXT,
    name        TEXT, nachname TEXT, fraktion TEXT, detail_url TEXT,
    partei      TEXT,                   -- Partei/Waehlergemeinschaft (OParl kennt nur Fraktionen)
    canonical_id TEXT,                   -- kanonische Cross-Kommune-Person (person_merge)
    -- Phase-2-Anreicherung (aus den Personen-Detailseiten je RIS):
    vorname     TEXT, titel TEXT, gender TEXT, status TEXT,
    foto_url    TEXT,                    -- Original-URL im RIS
    foto_key    TEXT,                    -- in GCS gecachte Kopie (kein Hotlinking)
    email       TEXT, telefon TEXT, mobil TEXT, anschrift TEXT,
    geburtsdatum TEXT, beruf TEXT,
    oparl_id    TEXT,                    -- starkes Merge-Signal (OParl-Person-ID)
    raw_json    TEXT,                    -- vollstaendiger Quell-Blob (spaetere Auswertung)
    first_seen  TEXT, last_seen TEXT
)
"""

# Enrichment-Felder, die eine spaetere Anreicherung befuellt, aber ein spaeterer
# Bare-Lauf (nur Gremien-Scrape) NICHT ueberschreiben darf -> COALESCE beim Upsert.
_PERSON_ENRICH_COLS = ("partei", "vorname", "titel", "gender", "status", "foto_url", "foto_key",
                       "email", "telefon", "mobil", "anschrift", "geburtsdatum",
                       "beruf", "oparl_id", "raw_json")

CREATE_MITGLIEDSCHAFTEN_SQL = """
CREATE TABLE IF NOT EXISTS mitgliedschaften (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    slug        TEXT,
    person_id   TEXT,                   -- FK -> personen.id
    gremium_id  TEXT,                   -- FK -> gremien.id
    rolle       TEXT,                   -- z.B. Vorsitz / Mitglied / stellv. Mitglied
    von         TEXT, bis TEXT,         -- Mitgliedschaftszeitraum (ISO, NULL = offen)
    wahlperiode TEXT, stimmrecht INTEGER,
    UNIQUE(person_id, gremium_id, rolle)
)
"""

# Persistente Merge-Registry: person_id -> canonical_id (stabile IDs ueber Laeufe).
CREATE_PERSON_CANONICAL_MAP_SQL = """
CREATE TABLE IF NOT EXISTS person_canonical_map (
    person_id    TEXT PRIMARY KEY,
    canonical_id TEXT
)
"""

# Autorschaft: wer hat eine Vorlage eingebracht. Personen-Autorschaft existiert in
# keinem RIS strukturell -> abgeleitet aus der Urheber-Organisation (OParl
# underDirectionOf, meist Fraktion/Amt) plus Titel-Parsing ("Antrag der/des ...").
CREATE_VORLAGE_URHEBER_SQL = """
CREATE TABLE IF NOT EXISTS vorlage_urheber (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    vorlage_id      TEXT NOT NULL,        -- FK -> vorlagen.id
    slug            TEXT,
    urheber_typ     TEXT,                 -- 'fraktion' | 'person' | 'amt'
    organization_id TEXT,                 -- OParl-Org aus underDirectionOf
    person_id       TEXT,                 -- optional, aus Titel-Parsing
    quelle          TEXT,                 -- 'underDirectionOf' | 'titel'
    roh_text        TEXT                  -- gematchtes Fragment (Transparenz)
)
"""

# Additive Migrationen fuer bestehende Tabellen (Tabelle -> neue Spalten).
_ADD_COLUMNS = {
    "personen": [("canonical_id", "TEXT"), ("partei", "TEXT"),
                 ("vorname", "TEXT"), ("titel", "TEXT"), ("gender", "TEXT"),
                 ("status", "TEXT"), ("foto_url", "TEXT"), ("foto_key", "TEXT"),
                 ("email", "TEXT"), ("telefon", "TEXT"), ("mobil", "TEXT"),
                 ("anschrift", "TEXT"), ("geburtsdatum", "TEXT"), ("beruf", "TEXT"),
                 ("oparl_id", "TEXT"), ("raw_json", "TEXT"),
                 ("first_seen", "TEXT"), ("last_seen", "TEXT")],
    "mitgliedschaften": [("von", "TEXT"), ("bis", "TEXT"),
                         ("wahlperiode", "TEXT"), ("stimmrecht", "INTEGER"),
                         ("first_seen", "TEXT"), ("last_seen", "TEXT"),
                         # Zahl der Perioden, die die Quelle zu (Person, Gremium,
                         # Rolle) führt; > 1 heißt: `von` wäre ein Brückenwert.
                         ("perioden", "INTEGER")],
    # Tagesordnungen kamen erst mit dem Kalender-Lauf dazu; Feld-DBs haben sie nicht.
    "sitzungen": [("tops", "TEXT"), ("tops_stand", "TEXT")],
    # Die Kommune am Gremium kam mit den Amtsportalen (Nordfriesland) dazu.
    "gremien": [("kommune", "TEXT")],
}

_INDEX_SQL = [
    "CREATE INDEX IF NOT EXISTS idx_dokumente_vorlage ON dokumente(vorlage_id)",
    "CREATE INDEX IF NOT EXISTS idx_beratungen_vorlage ON beratungen(vorlage_id)",
    "CREATE INDEX IF NOT EXISTS idx_mitglied_gremium ON mitgliedschaften(gremium_id)",
    "CREATE INDEX IF NOT EXISTS idx_mitglied_person ON mitgliedschaften(person_id)",
    "CREATE INDEX IF NOT EXISTS idx_sitzdok_sitzung ON sitzungsdokumente(sitzung_id)",
    "CREATE INDEX IF NOT EXISTS idx_sitzungen_slug ON sitzungen(slug)",
    "CREATE INDEX IF NOT EXISTS idx_vorlage_urheber_vorlage ON vorlage_urheber(vorlage_id)",
    "CREATE INDEX IF NOT EXISTS idx_vorlage_urheber_person ON vorlage_urheber(person_id)",
]


def make_id(slug: str, source_id) -> str:
    return f"{slug}:{source_id}"


def connect(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    # WAL + busy_timeout: erlaubt nebenläufige Stadt-Läufe + Lesen während Schreiben
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db(conn: sqlite3.Connection):
    """Legt die Tabelle an bzw. migriert eine alte Ein-Kommunen-DB (Platzhalter musterstadt).

    Erkennung der Altschema-DB: Tabelle `vorlagen` existiert, hat aber KEINE
    Spalte `id`/`stadt`. Dann werden die bestehenden Zeilen verlustfrei in die
    neue Struktur übernommen (stadt=Musterstadt, slug=musterstadt, quelle=allris,
    source_id=volfdnr).
    """
    cur = conn.cursor()
    _create_aux_tables(cur)
    exists = cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='vorlagen'"
    ).fetchone()
    if not exists:
        cur.execute(CREATE_SQL)
        conn.commit()
        return

    cols = {r[1] for r in cur.execute("PRAGMA table_info(vorlagen)").fetchall()}
    if "id" in cols and "stadt" in cols:
        # bereits neues Schema – nur sicherstellen, dass es vollständig ist
        for c in COLUMNS:
            if c not in cols:
                cur.execute(f"ALTER TABLE vorlagen ADD COLUMN {c} TEXT")
        conn.commit()
        return

    # ---- Migration Altschema (volfdnr PK) -> neues Schema -------------------
    has_s3_key = "s3_key" in cols
    has_s3_url = "s3_url" in cols
    cur.execute("ALTER TABLE vorlagen RENAME TO vorlagen_old")
    cur.execute(CREATE_SQL)
    s3_key_sel = "s3_key" if has_s3_key else "NULL"
    s3_url_sel = "s3_url" if has_s3_url else "NULL"
    cur.execute(f"""
        INSERT INTO vorlagen
            (id, stadt, slug, quelle, source_id, volfdnr, vorlagennummer,
             betreff, dienststelle, vorlagenart, freigabedatum, detail_url,
             pdf_dateiname, pdf_url, pdf_doc_id, dokument_label, s3_key, s3_url)
        SELECT
            'musterstadt:' || volfdnr, 'Musterstadt', 'musterstadt', 'allris',
            CAST(volfdnr AS TEXT), volfdnr, vorlagennummer, betreff, dienststelle,
            vorlagenart, freigabedatum, detail_url, pdf_dateiname, pdf_url,
            pdf_doc_id, dokument_label, {s3_key_sel}, {s3_url_sel}
        FROM vorlagen_old
    """)
    cur.execute("DROP TABLE vorlagen_old")
    conn.commit()


def _create_aux_tables(cur):
    """Legt die 1:n- und Stammdaten-Tabellen an (idempotent)."""
    for sql in (CREATE_DOKUMENTE_SQL, CREATE_BERATUNGEN_SQL, CREATE_GREMIEN_SQL,
                CREATE_PERSONEN_SQL, CREATE_MITGLIEDSCHAFTEN_SQL,
                CREATE_PERSON_CANONICAL_MAP_SQL, CREATE_VORLAGE_URHEBER_SQL,
                CREATE_SITZUNGEN_SQL, CREATE_SITZUNGSDOKUMENTE_SQL):
        cur.execute(sql)
    _migrate_spalten(cur)
    for sql in _INDEX_SQL:
        cur.execute(sql)


def _migrate_spalten(cur):
    """Ergaenzt neue Spalten in bestehenden Tabellen (additiv, idempotent) —
    fuer DBs, die vor dem jeweiligen Feature entstanden."""
    for table, columns in _ADD_COLUMNS.items():
        have = {r[1] for r in cur.execute(f"PRAGMA table_info({table})")}
        for col, typ in columns:
            if col not in have:
                cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")


def replace_dokumente(conn: sqlite3.Connection, vorlage_id: str, slug: str, docs):
    """Ersetzt die Dokumente einer Vorlage (Vorlage + Anlagen) atomar.

    docs = Liste von dicts mit reihenfolge, rolle, label, quelle_doc_id, pdf_url,
    s3_key, s3_url, bytes, sha256. Idempotent: alter Stand wird vorher gelöscht.
    """
    conn.execute("DELETE FROM dokumente WHERE vorlage_id=?", (vorlage_id,))
    for d in docs:
        conn.execute("""
            INSERT INTO dokumente
                (vorlage_id, slug, reihenfolge, rolle, label, quelle_doc_id,
                 pdf_url, s3_key, s3_url, bytes, sha256)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(vorlage_id, s3_key) DO UPDATE SET
                reihenfolge=excluded.reihenfolge, rolle=excluded.rolle,
                label=excluded.label, quelle_doc_id=excluded.quelle_doc_id,
                pdf_url=excluded.pdf_url, s3_url=excluded.s3_url,
                bytes=excluded.bytes, sha256=excluded.sha256
        """, (vorlage_id, slug, d.get("reihenfolge"), d.get("rolle"), d.get("label"),
              d.get("quelle_doc_id"), d.get("pdf_url"), d.get("s3_key"),
              d.get("s3_url"), d.get("bytes"), d.get("sha256")))


def replace_beratungen(conn: sqlite3.Connection, vorlage_id: str, slug: str, rows):
    """Ersetzt die Beratungsfolge einer Vorlage atomar (idempotent)."""
    conn.execute("DELETE FROM beratungen WHERE vorlage_id=?", (vorlage_id,))
    for i, b in enumerate(rows):
        conn.execute("""
            INSERT INTO beratungen
                (vorlage_id, slug, reihenfolge, gremium, sitzungsdatum,
                 status, beschluss, oeffentlich)
            VALUES (?,?,?,?,?,?,?,?)
        """, (vorlage_id, slug, b.get("reihenfolge", i), b.get("gremium"),
              b.get("sitzungsdatum"), b.get("status"), b.get("beschluss"),
              b.get("oeffentlich")))


def upsert_gremium(conn, rec: dict):
    """Legt ein Gremium an bzw. aktualisiert es (idempotent).

    `kommune` (Mitgliedsgemeinde eines Amtsportals) laeuft per COALESCE — wie
    die Anreicherungsfelder in `upsert_person`: ein Lauf, der die Angabe nicht
    kennt (Amt-Mandant, aus einem Namen abgeleitetes Gremium ohne Ortsangabe),
    darf einen bereits gefuellten Wert nicht leeren. Die uebrigen Felder liefert
    jeder Lauf mit und bleiben autoritativ.
    """
    rid = make_id(rec["slug"], rec["source_id"])
    conn.execute("""
        INSERT INTO gremien (id, slug, stadt, quelle, source_id, name, kurzname,
                             art, detail_url, kommune)
        VALUES (:id,:slug,:stadt,:quelle,:source_id,:name,:kurzname,:art,:detail_url,:kommune)
        ON CONFLICT(id) DO UPDATE SET name=excluded.name, kurzname=excluded.kurzname,
            art=excluded.art, detail_url=excluded.detail_url,
            kommune=COALESCE(excluded.kommune, gremien.kommune)
    """, {"id": rid, "kurzname": None, "art": None, "detail_url": None,
          "kommune": None, **rec})
    return rid


# Felder, die ein Upsert nur befuellt, wenn der Aufrufer sie liefert (COALESCE) —
# so ueberschreibt der bare Gremien-Scrape die Anreicherung nicht mit NULL und
# umgekehrt. `name` bleibt autoritativ (jeder Lauf liefert es).
_PERSON_COALESCE_COLS = ("nachname", "fraktion", "detail_url") + _PERSON_ENRICH_COLS
_PERSON_UPSERT_COLS = ("id", "slug", "stadt", "quelle", "source_id", "name",
                       *_PERSON_COALESCE_COLS, "first_seen", "last_seen")


def upsert_person(conn, rec: dict):
    rid = make_id(rec["slug"], rec["source_id"])
    params = {c: rec.get(c) for c in _PERSON_UPSERT_COLS}
    params["id"] = rid
    set_parts = ["name=excluded.name"]
    set_parts += [f"{c}=COALESCE(excluded.{c}, personen.{c})" for c in _PERSON_COALESCE_COLS]
    set_parts.append("first_seen=COALESCE(personen.first_seen, excluded.first_seen)")
    set_parts.append("last_seen=COALESCE(excluded.last_seen, personen.last_seen)")
    cols = ",".join(_PERSON_UPSERT_COLS)
    placeholders = ",".join(f":{c}" for c in _PERSON_UPSERT_COLS)
    conn.execute(
        f"INSERT INTO personen ({cols}) VALUES ({placeholders}) "
        f"ON CONFLICT(id) DO UPDATE SET {', '.join(set_parts)}", params)
    return rid


def entferne_foto(conn, slug, source_id) -> None:
    """Leert `foto_url`/`foto_key` einer Person.

    Die EINE Ausnahme vom COALESCE-Upsert: nur für eine Quelle, die ausdrücklich
    „kein Bild" meldet (more! rubin `hasImage: 0`). Ein bloß gescheiterter
    Abruf ist kein solcher Beleg und darf kein Foto löschen."""
    conn.execute("UPDATE personen SET foto_url=NULL, foto_key=NULL WHERE id=?",
                 (make_id(slug, source_id),))


def upsert_mitgliedschaft(conn, slug, person_id, gremium_id, rolle,
                          von=None, bis=None, wahlperiode=None, stimmrecht=None,
                          first_seen=None, last_seen=None, perioden=None):
    """Legt eine Mitgliedschaft an bzw. reichert sie an (idempotent).

    Datierte Felder (von/bis/wahlperiode/stimmrecht) werden per COALESCE nur
    befuellt, nie geleert -> ein datenreicher RIS-Lauf (OParl) und ein barer
    Gremien-Lauf ueberschreiben sich nicht gegenseitig. `last_seen` markiert den
    aktuellen Lauf (Snapshot-Mechanik, s. close_stale_mitgliedschaften).

    Ausnahme `bis`: eine DATIERTE Quelle (`von` gesetzt, `bis` leer) sagt aktiv
    "laeuft" und loescht ein gespeichertes Ende. Ohne diese Regel gewaenne wegen
    UNIQUE(person_id, gremium_id, rolle) bei mehreren Amtsperioden derselben Rolle
    immer das Ende der ALTEN Periode, und amtierende Mitglieder saehen historisch
    aus. Quellen ohne Datumsangaben (`von` leer) leeren weiterhin nichts.

    Zweite Ausnahme `von`: meldet die Quelle mehrere Perioden (`perioden > 1`,
    manches ALLRIS), gibt es keinen einen Beginn, und ein gespeicherter aus
    einem Lauf, der nur die erste Periode las, wird gelöscht; `bis` kommt dann
    ebenso vollständig aus der Quelle (leer = eine Periode läuft). Das ist eine
    Aussage der Quelle, kein leerer Wert."""
    conn.execute("""
        INSERT INTO mitgliedschaften
            (slug, person_id, gremium_id, rolle, von, bis, wahlperiode, stimmrecht,
             first_seen, last_seen, perioden)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(person_id, gremium_id, rolle) DO UPDATE SET
            von=CASE WHEN excluded.perioden > 1 THEN NULL
                     ELSE COALESCE(excluded.von, mitgliedschaften.von) END,
            perioden=excluded.perioden,   -- Stand dieses Laufs, kein Gedächtnis
            bis=CASE WHEN excluded.perioden > 1 THEN excluded.bis
                     WHEN excluded.von IS NOT NULL AND excluded.bis IS NULL
                     THEN NULL ELSE COALESCE(excluded.bis, mitgliedschaften.bis) END,
            wahlperiode=COALESCE(excluded.wahlperiode, mitgliedschaften.wahlperiode),
            stimmrecht=COALESCE(excluded.stimmrecht, mitgliedschaften.stimmrecht),
            first_seen=COALESCE(mitgliedschaften.first_seen, excluded.first_seen),
            last_seen=COALESCE(excluded.last_seen, mitgliedschaften.last_seen)
    """, (slug, person_id, gremium_id, rolle, von, bis, wahlperiode, stimmrecht,
          first_seen, last_seen, perioden))


def laufend_am(bis, stichtag: str, *, von) -> bool:
    """Läuft diese Mitgliedschaft am Stichtag — die EINE Definition im Projekt.

    Ein fehlendes `bis` heißt „läuft". Ein `bis` in der ZUKUNFT heißt ebenfalls
    „läuft": es ist ein angekündigtes Ende, kein eingetretenes.

    **Ein `von` in der Zukunft heißt „läuft noch nicht"** (seit 2026-10-02).
    Nach der Kommunalwahl vom 13.09.2026 beginnt die neue Wahlperiode am
    01.11.2026; trägt ein RIS die Gewählten vorab ein, zählte die Regel sie
    sofort mit, und ein Rat stünde bis zum Amtsantritt mit alten
    UND neuen Mitgliedern da. `von` ist Pflicht-Keyword, damit kein Aufrufer
    die Regel stillschweigend halbiert. Ein fehlendes `von` heißt „läuft",
    SessionNet und regisafe liefern keins. Der Eintrittstag zählt mit.

    **Der Austrittstag zählt mit** (`bis >= stichtag`). Wer am 15.06. ausschied,
    war am 15.06. dabei — dieselbe Konvention wie `gremien_besetzung.am_stichtag`
    und `frontend/lib/gremien-stand.mitgliederAmStichtag`, die beide Ränder
    einschliessen. Mit `>` statt `>=` beantworteten Amtsstand und Historie
    denselben Tag verschieden: die Mitgliederliste eines Gremiums zeigte die
    Person nicht mehr, die datierte Besetzung desselben Tages schon.

    **Warum das eine eigene Funktion ist.** Bis zum 2026-09-17 stand die Regel
    als `bis IS NULL` an drei Stellen getrennt: im Amtsstand
    (`s3gremien.build_for_slug`), im Journal-Schnappschuss
    (`mitgliedschafts_historie.lauf_snapshot`) und im Leerlauf-Wächter. Solange
    ein Enddatum ausschließlich Vergangenes meinte, fielen alle drei Lesarten
    zusammen. Seit der Kommunalwahl vom 13.09.2026 tragen die
    Ratsinformationssysteme bei AMTIERENDEN Mandatsträgern das Ende der
    Wahlperiode ein, und die drei liefen auseinander.

    Was das kostete, an einem Tag gemessen: ein OParl-Portal führte morgens
    eine Handvoll Mitgliedschaften mit `endDate`, wenige Stunden später gut
    zwei Drittel, alle auf das Ende der Wahlperiode. Der Amtsstand leerte den Rat und markierte Gremien
    als `aufgeloest`, und der Leerlauf-Wächter hielt den GANZEN Wochenlauf an —
    zu Recht, denn aus seiner Sicht war zwei Dritteln der Kommune das Mandat
    entzogen worden. Kein Alarm, kein Fehler, nur kein Schreiben.

    Die Regel gehört deshalb vor alle Ausgabewege (CLAUDE.md: „Eine Regel, drei
    Speisewege"). `SQL_LAUFEND` ist dieselbe Aussage für Abfragen.
    """
    if not stichtag:
        # Ein leerer Stichtag machte JEDE Mitgliedschaft laufend („" ist kleiner
        # als jedes Datum) — ein stiller Totalausfall der Regel, der wie ein
        # gesunder Lauf aussähe. Lieber laut scheitern als still alles öffnen.
        raise ValueError("laufend_am braucht einen Stichtag (ISO-Tag)")
    return (not von or von <= stichtag) and (not bis or bis >= stichtag)


def kuenftig_am(von, stichtag: str, *, bis) -> bool:
    """Beginnt diese Mitgliedschaft erst nach dem Stichtag (gewählt, noch nicht
    im Amt). Das Gegenstück zu `laufend_am` auf der Beginn-Seite: eine solche
    Zeile ist weder laufend noch beendet.

    Ein `bis` VOR dem Beginn heißt: zurückgezogen, bevor es anfing (das RIS
    führt die Vorab-Zeile nicht mehr, `close_stale_mitgliedschaften` schließt
    sie auf den Lauftag). Das Mandat beginnt dann nie, ist also nicht künftig."""
    if not stichtag:
        raise ValueError("kuenftig_am braucht einen Stichtag (ISO-Tag)")
    return bool(von) and von > stichtag and (not bis or bis >= von)


def ohne_kuenftige_neben_bestand(mits: list, stichtag: str, schluessel) -> list:
    """Vor dem Falten der Perioden einer (Gremium, Rolle): eine KÜNFTIGE Periode
    fällt weg, solange dieselbe Rolle schon eine begonnene hat.

    Gefaltet ergäbe „2016–2021" plus „ab 01.11.2026" ein Mandat 2016–offen, also
    eines, das heute läuft (Anna Weber, ein ALLRIS-Portal). Eine Rolle mit NUR künftigen
    Perioden bleibt dagegen stehen: das ist das Mandat einer Erstgewählten, und
    `laufend_am` hält es bis zum Beginn aus jeder Ansicht heraus. Der erste Lauf
    ab dem Stichtag faltet dann alle Perioden wie gewohnt.

    `schluessel(m)` liefert (Gremium, Rolle) in der Schreibweise des Adapters."""
    def kuenftig(m):
        return kuenftig_am(m.get("von"), stichtag, bis=m.get("bis"))
    begonnen = {schluessel(m) for m in mits if not kuenftig(m)}
    return [m for m in mits if not (kuenftig(m) and schluessel(m) in begonnen)]


#: Dieselbe Regel wie `laufend_am`, für SQL. Erwartet den Stichtag als Parameter.
#: Der Vergleich MUSS `>=` sein wie dort — mit `>` fiel der Austrittstag hier
#: heraus und in `laufend_am` nicht, und genau diese Spaltung sollen die beiden
#: gemeinsam verhindern. `test_am_austrittstag_sagen_beide_ansichten_dasselbe`
#: haelt sie zusammen. `BETWEEN` schliesst beide Raender ein, und die eine
#: Stelle fuer den Stichtag haelt die Parameter-Tupel der Aufrufer unveraendert.
SQL_LAUFEND = "(? BETWEEN COALESCE({a}von, '') AND COALESCE({a}bis, '9999-12-31'))"


def sql_laufend(alias: str = "") -> str:
    """Das WHERE-Fragment für `laufend_am`, mit einem `?` für den Stichtag.
    `alias` ist der Tabellen-Alias der Mitgliedschaften („m")."""
    return SQL_LAUFEND.format(a=f"{alias}." if alias else "")


def sql_kuenftig(alias: str = "") -> str:
    """Das WHERE-Fragment für `kuenftig_am`, mit einem `?` für den Stichtag."""
    a = f"{alias}." if alias else ""
    return f"({a}von > ? AND COALESCE({a}bis, '9999-12-31') >= {a}von)"


def fraktionen_aus_rollen(conn, slug, stichtag: str = None) -> int:
    """„Sonstige" Gremien, in denen JEDES Mitglied eine Fraktionsrolle trägt,
    sind Fraktionen; Zahl der umgestuften Gremien.

    Manches Amtsportal führt „CDU Musterdorf" oder „SPD" als Gremium: der Name
    sagt nicht „Fraktion", die Rollen schon („Fraktionsmitglied",
    „Fraktionsvorsitzende/r"). JEDES, nicht irgendeins: SessionNet fasst Rollen
    zusammen („Mitglied, Fraktionsvorsitzender" in einem Aufsichtsrat), und
    Wilhelmshavens Partei „CDU" (Rolle „Parteimitglied") ist keine Fraktion."""
    from datetime import date
    stichtag = stichtag or date.today().isoformat()
    cur = conn.execute(f"""
        UPDATE gremien SET art = 'Fraktion/Gruppe'
        WHERE slug = ? AND art = 'Sonstige' AND id IN (
            SELECT gremium_id FROM mitgliedschaften
            WHERE slug = ? AND {sql_laufend()}
            GROUP BY gremium_id
            HAVING MIN(lower(COALESCE(rolle, '')) LIKE '%fraktion%') = 1)""",
        (slug, slug, stichtag))
    conn.commit()
    return cur.rowcount


def close_stale_mitgliedschaften(conn, slug, run_ts: str):
    """Schliesst offene Mitgliedschaften, die in diesem Lauf NICHT wiedergesehen
    wurden (Snapshot-Mechanik fuer RIS ohne eigenes 'bis', z.B. Session).

    Eine Mitgliedschaft mit bis IS NULL, deren last_seen aelter als der aktuelle
    Lauf ist (oder fehlt), gilt als beendet -> bis = run_ts. Wo das RIS ein bis
    liefert (OParl), ist bis bereits gesetzt und wird nicht angefasst."""
    conn.execute("""
        UPDATE mitgliedschaften SET bis=?, last_seen=?
        WHERE slug=? AND bis IS NULL AND (last_seen IS NULL OR last_seen < ?)
    """, (run_ts, run_ts, slug, run_ts))


def replace_vorlage_urheber(conn, vorlage_id: str, slug: str, rows):
    """Ersetzt die Urheber-Zuordnung einer Vorlage atomar (idempotent).

    rows = Liste dicts mit urheber_typ, organization_id, person_id, quelle, roh_text.
    """
    conn.execute("DELETE FROM vorlage_urheber WHERE vorlage_id=?", (vorlage_id,))
    for r in rows:
        conn.execute("""
            INSERT INTO vorlage_urheber
                (vorlage_id, slug, urheber_typ, organization_id, person_id, quelle, roh_text)
            VALUES (?,?,?,?,?,?,?)
        """, (vorlage_id, slug, r.get("urheber_typ"), r.get("organization_id"),
              r.get("person_id"), r.get("quelle"), r.get("roh_text")))


def save_canonical_ids(conn, registry: dict):
    """Schreibt die kanonischen IDs (person_id -> canonical_id) in personen und
    die persistente person_canonical_map (idempotent)."""
    for person_id, canonical_id in registry.items():
        conn.execute("UPDATE personen SET canonical_id=? WHERE id=?",
                     (canonical_id, person_id))
        conn.execute("""
            INSERT INTO person_canonical_map (person_id, canonical_id)
            VALUES (?,?)
            ON CONFLICT(person_id) DO UPDATE SET canonical_id=excluded.canonical_id
        """, (person_id, canonical_id))


def load_person_registry(conn) -> dict:
    """Liest die persistente Merge-Registry (person_id -> canonical_id)."""
    return {r[0]: r[1] for r in conn.execute(
        "SELECT person_id, canonical_id FROM person_canonical_map")}


def upsert_sitzung(conn, rec: dict) -> str:
    """Legt eine Sitzung an bzw. aktualisiert ihre Metadaten (idempotent).

    rec: slug, stadt, quelle, source_id, gremium, gremium_id?, sitzungsdatum,
    oeffentlich?, kommune?, detail_url?, tops?, tops_stand?. Rückgabe: die Sitzung-ID.

    `tops` folgt derselben Regel wie im GCS-Index (s3sitzungen._feld_erhaltend):
    ein FEHLENDES Feld heisst "nie nachgesehen" (stündlicher Dokumenten-Lauf) und
    darf den Stand des Kalender-Laufs nicht löschen; eine LEERE Liste heisst
    "nachgesehen, nichts gefunden" und wird geschrieben. Deshalb COALESCE — die
    leere Liste kommt als "[]" durch, das Fehlen als NULL.
    """
    sid = make_id(rec["slug"], rec["source_id"])
    tops = rec.get("tops")
    params = {"id": sid, "gremium_id": None, "oeffentlich": None, "kommune": None,
              "detail_url": None, **rec,
              "tops": None if tops is None else json.dumps(tops, ensure_ascii=False),
              # Der Stand gehoert zur Tagesordnung. Ohne neue TOPs bleibt er stehen.
              "tops_stand": None if tops is None else rec.get("tops_stand")}
    conn.execute("""
        INSERT INTO sitzungen
            (id, slug, stadt, quelle, source_id, gremium, gremium_id,
             sitzungsdatum, oeffentlich, kommune, detail_url, tops, tops_stand)
        VALUES (:id,:slug,:stadt,:quelle,:source_id,:gremium,:gremium_id,
                :sitzungsdatum,:oeffentlich,:kommune,:detail_url,:tops,:tops_stand)
        ON CONFLICT(id) DO UPDATE SET
            gremium=excluded.gremium, gremium_id=excluded.gremium_id,
            sitzungsdatum=excluded.sitzungsdatum, oeffentlich=excluded.oeffentlich,
            kommune=excluded.kommune, detail_url=excluded.detail_url,
            tops=COALESCE(excluded.tops, sitzungen.tops),
            tops_stand=COALESCE(excluded.tops_stand, sitzungen.tops_stand)
    """, params)
    return sid


def upsert_sitzungsdokument(conn, sitzung_id: str, slug: str, doc: dict) -> str:
    """Schreibt ein Sitzungsdokument content-hash-bewusst.

    Rückgabe:
      'new'       – Dokument (dieser s3_key) war noch nicht erfasst.
      'unchanged' – gleicher s3_key UND gleicher sha256 -> nichts zu tun.
      'changed'   – gleicher s3_key, ABER anderer sha256 -> Neufassung/Korrektur
                    (z.B. genehmigte statt vorläufige Niederschrift am selben Ort).

    Ein NEUES Dokument (anderer s3_key, z.B. genehmigte Fassung als eigene Datei)
    ist immer 'new'. Der Aufrufer nutzt den Rückgabewert für den Zwei-Stufen-Alarm.
    """
    row = conn.execute(
        "SELECT id, sha256 FROM sitzungsdokumente WHERE sitzung_id=? AND s3_key=?",
        (sitzung_id, doc.get("s3_key"))).fetchone()
    if row is None:
        conn.execute("""
            INSERT INTO sitzungsdokumente
                (sitzung_id, slug, doktyp, status, label, quelle_doc_id,
                 pdf_url, s3_key, s3_url, bytes, sha256, freigabedatum)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (sitzung_id, slug, doc.get("doktyp"), doc.get("status"), doc.get("label"),
              doc.get("quelle_doc_id"), doc.get("pdf_url"), doc.get("s3_key"),
              doc.get("s3_url"), doc.get("bytes"), doc.get("sha256"),
              doc.get("freigabedatum")))
        return "new"
    if row["sha256"] == doc.get("sha256"):
        return "unchanged"
    conn.execute("""
        UPDATE sitzungsdokumente SET doktyp=?, status=?, label=?, quelle_doc_id=?,
            pdf_url=?, s3_url=?, bytes=?, sha256=?, freigabedatum=? WHERE id=?
    """, (doc.get("doktyp"), doc.get("status"), doc.get("label"), doc.get("quelle_doc_id"),
          doc.get("pdf_url"), doc.get("s3_url"), doc.get("bytes"), doc.get("sha256"),
          doc.get("freigabedatum"), row["id"]))
    return "changed"


def sitzungsdokumente_for(conn, sitzung_id: str):
    return [dict(r) for r in conn.execute(
        "SELECT * FROM sitzungsdokumente WHERE sitzung_id=? ORDER BY id", (sitzung_id,))]


def dokumente_for(conn, vorlage_id: str):
    return [dict(r) for r in conn.execute(
        "SELECT * FROM dokumente WHERE vorlage_id=? ORDER BY reihenfolge", (vorlage_id,))]


def beratungen_for(conn, vorlage_id: str):
    return [dict(r) for r in conn.execute(
        "SELECT * FROM beratungen WHERE vorlage_id=? ORDER BY reihenfolge", (vorlage_id,))]


def _with_id(rec: dict) -> dict:
    r = {k: rec.get(k) for k in COLUMNS}
    r["id"] = make_id(rec["slug"], rec["source_id"])
    return r


def upsert_meta(conn: sqlite3.Connection, records):
    """Schreibt/aktualisiert die Metadaten (ohne PDF-/S3-Felder zu überschreiben).

    PDF-/S3-Felder werden bei ON CONFLICT bewusst NICHT angefasst, damit ein
    erneuter Listing-Lauf bereits hochgeladene PDFs nicht "vergisst".
    """
    cur = conn.cursor()
    for rec in records:
        r = _with_id(rec)
        cur.execute("""
            INSERT INTO vorlagen
                (id, stadt, slug, quelle, source_id, volfdnr, vorlagennummer,
                 betreff, dienststelle, vorlagenart, freigabedatum, detail_url, kommune)
            VALUES
                (:id, :stadt, :slug, :quelle, :source_id, :volfdnr, :vorlagennummer,
                 :betreff, :dienststelle, :vorlagenart, :freigabedatum, :detail_url, :kommune)
            ON CONFLICT(id) DO UPDATE SET
                stadt=excluded.stadt, slug=excluded.slug, quelle=excluded.quelle,
                source_id=excluded.source_id, volfdnr=excluded.volfdnr,
                vorlagennummer=excluded.vorlagennummer, betreff=excluded.betreff,
                dienststelle=excluded.dienststelle, vorlagenart=excluded.vorlagenart,
                freigabedatum=excluded.freigabedatum, detail_url=excluded.detail_url,
                kommune=excluded.kommune
        """, r)
    conn.commit()


def update_pdf(conn: sqlite3.Connection, id_: str, pdf: dict):
    """Schreibt die PDF-/S3-Felder einer Vorlage."""
    conn.execute("""
        UPDATE vorlagen SET pdf_dateiname=:pdf_dateiname, pdf_url=:pdf_url,
            pdf_doc_id=:pdf_doc_id, dokument_label=:dokument_label,
            s3_key=:s3_key, s3_url=:s3_url
        WHERE id=:id
    """, {"id": id_, **{k: pdf.get(k) for k in
          ("pdf_dateiname", "pdf_url", "pdf_doc_id", "dokument_label", "s3_key", "s3_url")}})


def pending_pdf_rows(conn: sqlite3.Connection, slug: str = None):
    """Zeilen ohne S3-PDF (s3_key IS NULL), optional auf eine Stadt gefiltert."""
    sql = "SELECT * FROM vorlagen WHERE s3_key IS NULL"
    params = []
    if slug:
        sql += " AND slug=?"
        params.append(slug)
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def summary(conn: sqlite3.Connection):
    rows = conn.execute("""
        SELECT stadt, COUNT(*) AS n, COUNT(s3_key) AS mit_s3,
               MIN(freigabedatum) AS von, MAX(freigabedatum) AS bis
        FROM vorlagen GROUP BY stadt ORDER BY stadt
    """).fetchall()
    return [dict(r) for r in rows]
