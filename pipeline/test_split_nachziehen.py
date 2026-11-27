"""Die Zeit-Split-Ableitung darf einen parallel gewonnenen Stand nicht verlieren.

Seit 2026-09-24 mergen drei Gruppen des Stundenlaufs nebeneinander in
`explorer.json`/`sitzungen.json`. `_cas` schützt die volle Datei; die Ableitung
schreibt danach unbedingt. Schreibt eine zweite Gruppe zwischen dem eigenen CAS
und dem eigenen Split, darf die Aktuell-Datei danach nicht den älteren Stand
tragen."""
import json
from datetime import date

import fake_gcs
import s3index
import s3sitzungen
import s3split


def _heute():
    return date.today().isoformat()


def test_explorer_split_holt_den_fremden_stand_nach():
    s3 = fake_gcs.FakeBucket({s3index.INDEX_KEY: json.dumps([])})
    fremd = {"id": "b:2", "slug": "b", "freigabedatum": _heute()}
    eigen = {"id": "a:1", "slug": "a", "freigabedatum": _heute()}
    gesehen = []

    def fremder_schreiber():
        # Gruppe B schreibt genau zwischen unserem CAS und unserem Split.
        if s3.puts and s3.puts[-1][0] == s3index.INDEX_KEY and not gesehen:
            gesehen.append(1)
            s3.setze(s3index.INDEX_KEY, [eigen, fremd])
    s3.vor_put = fremder_schreiber

    s3index._cas(s3, lambda alt: alt + [eigen])

    ids = {r["id"] for r in s3.json(s3split.EXPLORER_AKTUELL_KEY)["records"]}
    assert ids == {"a:1", "b:2"}


def test_sitzungen_split_holt_den_fremden_stand_nach():
    s3 = fake_gcs.FakeBucket({s3sitzungen.INDEX_KEY: json.dumps([])})
    fremd = {"id": "b:s2", "slug": "b", "sitzungsdatum": _heute()}
    eigen = {"id": "a:s1", "slug": "a", "sitzungsdatum": _heute()}
    gesehen = []

    def fremder_schreiber():
        if s3.puts and s3.puts[-1][0] == s3sitzungen.INDEX_KEY and not gesehen:
            gesehen.append(1)
            s3.setze(s3sitzungen.INDEX_KEY, [eigen, fremd])
    s3.vor_put = fremder_schreiber

    s3sitzungen._cas(s3, lambda alt: alt + [eigen])

    ids = {r["id"] for r in s3.json(s3split.SITZUNGEN_AKTUELL_KEY)["records"]}
    assert ids == {"a:s1", "b:s2"}


def test_ohne_fremden_schreiber_genau_ein_split():
    s3 = fake_gcs.FakeBucket({s3index.INDEX_KEY: json.dumps([])})
    s3index._cas(s3, lambda alt: alt + [{"id": "a:1", "slug": "a",
                                         "freigabedatum": _heute()}])
    splits = [k for k, _g in s3.puts if k == s3split.EXPLORER_AKTUELL_KEY]
    assert len(splits) == 1
