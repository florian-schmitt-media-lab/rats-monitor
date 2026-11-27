"""Die Datenquelle der Gremien-Abos: Sitzungen, Vorlagen, Gremien-Stammdaten,
und welche davon zu einem Abo gehören.

Gelesen werden die öffentlichen Indexe über HTTPS (wie `abo_korpus`, ohne
Credentials): `data/sitzungen-aktuell.json` und `data/explorer-aktuell.json`
(Wrapper `{…, records}`, sechs Monate, `s3split`), mit Rückfall auf den
Voll-Index `data/sitzungen.json`/`data/explorer.json`, und `data/gremien.json`.
Das Aktuell-Fenster reicht: beobachtet werden Sitzungen der letzten 120 Tage
und alles Kommende. Dazu die fertigen KI-Kurzzusammenfassungen
(`data/summaries.json` je Vorlage, `data/sitzungs-summaries.json` je Sitzung)
für die Mail; der Lauf erzeugt keine eigenen, kostet also kein Modell.

**Zuordnung nur über die Namensregeln des Frontends** (`gremien_namen`, Port
von `frontend/lib/gremien.ts`). Ein Gremien-Abo trägt die Id aus
`gremien.json`; eine Sitzung gehört dazu, wenn ihr Freitext-Gremium über
`match` genau diese Id ergibt. Bei Mehrdeutigkeit (Amtsportal, gleichnamige
Gremien in mehreren Gemeinden ohne passende Kommune) gibt es keinen Treffer:
lieber eine Meldung zu wenig als die Sitzung einer fremden Gemeinde. Nur ein
Abo OHNE Id (Gremium fehlt in den Stammdaten) vergleicht über die Normalform
des Namens.

Eine Vorlage gehört zum Gremium, wenn eine Station ihrer Beratungsfolge auf
das Gremium fällt (ohne Datum oder im Beobachtungsfenster), oder wenn ein
Tagesordnungspunkt einer zugeordneten Sitzung auf sie verweist. Zum
Sitzungs-Abo gehört sie, wenn die Station am Sitzungstag liegt oder ein TOP
dieser Sitzung auf sie verweist.
"""
import json
import urllib.request

import abo_gremien
import gremien_namen
import s3util

TIMEOUT = 120
SITZUNGEN_KEYS = ("data/sitzungen-aktuell.json", "data/sitzungen.json")
EXPLORER_KEYS = ("data/explorer-aktuell.json", "data/explorer.json")
GREMIEN_KEY = "data/gremien.json"
ZUSAMMENFASSUNGEN_KEY = "data/summaries.json"
VORSCHAUEN_KEY = "data/sitzungs-summaries.json"


def _records(daten) -> list:
    """Aktuell-Wrapper `{records: […]}` oder nackte Liste des Voll-Index."""
    if isinstance(daten, dict):
        return list(daten.get("records") or [])
    return list(daten or [])


class Quelle:
    def __init__(self, sitzungen, vorlagen, gremien, *, zusammenfassungen=None,
                 vorschauen=None):
        self.sitzungen = list(sitzungen or [])
        self.vorlagen = list(vorlagen or [])
        self.gremien = dict(gremien or {})
        # KI-Kurzzusammenfassungen: Vorlage-Id -> Text, Sitzungs-Id -> Text.
        self.zusammenfassungen = dict(zusammenfassungen or {})
        self.vorschauen = dict(vorschauen or {})
        self._s_slug, self._v_slug, self._s_id, self._v_id = {}, {}, {}, {}
        for s in self.sitzungen:
            self._s_slug.setdefault(s.get("slug"), []).append(s)
            self._s_id[s.get("id")] = s
        for v in self.vorlagen:
            self._v_slug.setdefault(v.get("slug"), []).append(v)
            self._v_id[v.get("id")] = v
        self._lookups = {}

    def kurzfassung(self, ereignis: dict):
        """Die fertige KI-Kurzzusammenfassung zu einer Meldung oder None: zur
        neuen Vorlage ihre Zusammenfassung, zu einer Sitzungsmeldung die
        Vorschau aus der Einladung. Welche davon die Mail zeigt, entscheidet
        `abo_gremien_mail`."""
        e = ereignis or {}
        if e.get("art") == "vorlage_neu":
            return self.zusammenfassungen.get(e.get("vid"))
        if e.get("art") == "anlage_neu":
            return None
        return self.vorschauen.get(e.get("sid"))

    def _lookup(self, slug):
        if slug not in self._lookups:
            self._lookups[slug] = gremien_namen.baue_lookup(self.gremien.get(slug) or [])
        return self._lookups[slug]

    def passt(self, gremium: dict, name, kommune) -> bool:
        """Gehört der Freitext-Gremiumsname `name` zum Gremium des Abos?"""
        gremium = gremium or {}
        if not name:
            return False
        if gremium.get("id"):
            g = gremien_namen.match(self._lookup(gremium.get("slug")), name, kommune)
            return bool(g) and g.get("id") == gremium["id"]
        if gremien_namen.normalize(gremium.get("name")) not in gremien_namen.kandidaten(name):
            return False
        soll = gremium.get("kommune")
        return not (soll and kommune and not gremien_namen.gleiche_kommune(soll, kommune))

    def _mit_termin(self, v: dict, termin: dict, sitzungen) -> dict:
        """Die Vorlage samt der Sitzung, in der sie beraten wird (für die
        Gruppierung der Mail). Zwei Sitzungen am selben Tag: keine Zuordnung."""
        passend = [s for s in sitzungen
                   if termin and s.get("sitzungsdatum") == termin.get("sitzungsdatum")]
        s = passend[0] if len(passend) == 1 else {}
        return dict(v, _termin={"gremium": (termin or {}).get("gremium"),
                                "sitzungsdatum": (termin or {}).get("sitzungsdatum"),
                                "sid": s.get("id"), "uhrzeit": s.get("uhrzeit")})

    def fuer_abo(self, abo: dict, heute) -> tuple:
        """(sitzungen, vorlagen) dieses Abos."""
        gremium = (abo or {}).get("gremium") or {}
        slug = gremium.get("slug")
        if (abo or {}).get("typ") == "sitzung":
            s = self._s_id.get(((abo.get("sitzung") or {}).get("id")))
            sitzungen = [s] if s else []
            tag = (s or {}).get("sitzungsdatum") or (abo.get("sitzung") or {}).get("sitzungsdatum")

            def station_passt(b):
                return b.get("sitzungsdatum") == tag
        else:
            sitzungen = [s for s in self._s_slug.get(slug) or []
                         if abo_gremien.im_fenster(s.get("sitzungsdatum"), heute)
                         and self.passt(gremium, s.get("gremium"), s.get("kommune"))]

            def station_passt(b):
                return (not b.get("sitzungsdatum")
                        or abo_gremien.im_fenster(b.get("sitzungsdatum"), heute))
        vorlagen, gesehen = [], set()
        for v in self._v_slug.get(slug) or []:
            for b in v.get("beratungen") or []:
                if station_passt(b) and self.passt(gremium, b.get("gremium"), v.get("kommune")):
                    vorlagen.append(self._mit_termin(v, b, sitzungen))
                    gesehen.add(v.get("id"))
                    break
        for s in sitzungen:
            for t in s.get("tops") or []:
                vid = (t or {}).get("vorlage_id")
                if vid and vid not in gesehen and vid in self._v_id:
                    gesehen.add(vid)
                    vorlagen.append(self._mit_termin(
                        self._v_id[vid], {"gremium": s.get("gremium"),
                                          "sitzungsdatum": s.get("sitzungsdatum")},
                        [s]))
        return sitzungen, vorlagen


# ---------------------------------------------------------------------------
# Laden (Netz)
# ---------------------------------------------------------------------------
def _hole(key: str):  # http-konvention: eigener Bucket
    url = f"{s3util.PUBLIC_BASE}/{key}"
    with urllib.request.urlopen(url, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def _erste(keys, hole) -> list:
    """Der erste lesbare Index aus `keys`. Fehlt die Aktuell-Datei oder ist sie
    unlesbar, gilt der Voll-Index: lieber langsamer als blind."""
    letzter = None
    for key in keys:
        try:
            records = _records(hole(key))
        except Exception as exc:  # noqa: BLE001 - nächster Kandidat
            letzter = exc
            print(f"[gremien-quelle] {key} nicht lesbar: {exc!r}", flush=True)
            continue
        if records:
            return records
        # Leer ist verdächtiger als unlesbar: dann erst recht der Voll-Index.
        # Ist auch der leer, meldet es das Leer-Signal des Laufs.
        print(f"[gremien-quelle] {key} ist leer", flush=True)
    if letzter is not None:
        raise RuntimeError(f"kein Index lesbar ({', '.join(keys)})") from letzter
    return []


def _texte(key: str, hole) -> dict:
    """Id -> Text aus einem KI-Artefakt (`summaries.json`,
    `sitzungs-summaries.json`). Einträge ohne Text (Marker wie
    `uebersprungen`) fallen weg. Unlesbar heißt leer: die Kurzzusammenfassung
    ist Zugabe, die Meldung geht auch ohne sie raus."""
    try:
        daten = hole(key) or {}
    except Exception as exc:  # noqa: BLE001 - ohne Zugabe weiter
        print(f"[gremien-quelle] {key} nicht lesbar, Mails ohne KI-Text: {exc!r}",
              flush=True)
        return {}
    if not isinstance(daten, dict):
        return {}
    return {k: v["text"] for k, v in daten.items()
            if isinstance(v, dict) and isinstance(v.get("text"), str) and v["text"].strip()}


def lade(hole=None) -> Quelle:
    hole = hole or _hole
    return Quelle(_erste(SITZUNGEN_KEYS, hole), _erste(EXPLORER_KEYS, hole),
                  hole(GREMIEN_KEY) or {},
                  zusammenfassungen=_texte(ZUSAMMENFASSUNGEN_KEY, hole),
                  vorschauen=_texte(VORSCHAUEN_KEY, hole))
