"""Bucket-Ersatz für Tests, der GCS-GENERATIONEN nachbildet.

Wozu ein eigenes Modul: die Lost-Update-Tests brauchen einen Bucket, der eine
Precondition wirklich prüft — ein Fake, der `if_generation_match` ignoriert,
lässt jeden CAS-Test grün werden, auch wenn der Schutz gar nicht greift.
Genau dieser Fake stand bisher zweimal wörtlich im Repo (test_build_entities,
test_beschluss_status); die Index-Tests wären die dritte und vierte Kopie
gewesen.

Die Nachbildung ist an einer Stelle bewusst genau: `get_blob` hält Inhalt UND
Generation ZUM ABRUFZEITPUNKT fest. Ein Write danach macht die gelesene
Generation überholt, ändert aber nicht rückwirkend das schon Gelesene —
sonst liefe jeder Retry-Test ins Leere, weil der Mutator den frischen Stand
schon vor dem Konflikt sähe.
"""
import json

from google.api_core import exceptions as gexc


class FakeBlob:
    def __init__(self, bucket, key):
        self.name = key
        self._bucket = bucket
        self._data = bucket.objects[key]
        self.generation = bucket.generations.get(key, 0)
        # Wie in GCS: benutzerdefinierte Metadaten stehen schon im Listing.
        self.metadata = bucket.metadaten.get(key)

    @property
    def size(self):
        return len(self._data)

    def download_as_bytes(self):
        return self._data

    def delete(self):
        del self._bucket.objects[self.name]


class FakeBucket:
    """Minimaler Bucket mit Generationen und echter Precondition-Prüfung.

    `puts` protokolliert jeden erfolgreichen Upload als (key, generation-davor)
    — daran hängt der Nachweis, dass ohne Änderung NICHT geschrieben wird.
    """

    def __init__(self, objects=None):
        self.objects = {k: (v if isinstance(v, bytes) else v.encode())
                        for k, v in (objects or {}).items()}
        self.generations = {k: 1 for k in self.objects}
        self.metadaten = {}
        self.puts = []
        # Optionaler Störenfried: wird vor jedem Upload aufgerufen und darf den
        # Bucket verändern (fremder Schreiber genau in der Lücke).
        self.vor_put = None

    def json(self, key, default=None):
        roh = self.objects.get(key)
        return default if roh is None else json.loads(roh)

    def setze(self, key, obj):
        """Fremder Schreiber (ändert die Generation, ohne Precondition)."""
        self._store(key, json.dumps(obj).encode())

    def _store(self, key, data, if_generation_match=None, metadata=None):
        current = self.generations.get(key, 0)
        if if_generation_match is not None and if_generation_match != current:
            raise gexc.PreconditionFailed(
                f"412: generation mismatch für {key} "
                f"(erwartet {if_generation_match}, ist {current})")
        self.objects[key] = data if isinstance(data, bytes) else data.encode()
        self.generations[key] = current + 1
        if metadata is not None:
            self.metadaten[key] = metadata
        self.puts.append((key, current))

    def get_blob(self, key):
        return FakeBlob(self, key) if key in self.objects else None

    def list_blobs(self, prefix=""):
        return [FakeBlob(self, k) for k in sorted(self.objects)
                if k.startswith(prefix)]

    def blob(self, key):
        bucket = self

        class _Writer:
            def __init__(self):
                self.cache_control = None
                self.metadata = None
                self.name = key

            def upload_from_string(self, data, content_type=None,
                                   if_generation_match=None):
                if bucket.vor_put is not None:
                    bucket.vor_put()
                bucket._store(key, data, if_generation_match, self.metadata)
                self.generation = bucket.generations[key]

            def delete(self):
                del bucket.objects[key]

        return _Writer()
