"""Registry von more! rubin (adapter_gremieninfo): Papenburg."""
import re

import adapter_gremieninfo as GI


def test_papenburg_ist_ein_rubin_portal_mit_einer_koerperschaft():
    cfg = GI.CITIES["papenburg"]
    assert cfg == {"slug": "papenburg", "stadt": "Stadt Papenburg",
                   "base": "https://papenburg.gremien.info/",
                   "vorlagenart_karte": {"Sitzungsvorlage": "Beschlussvorlage"}}


def test_slugs_sind_env_tauglich():
    for slug in GI.CITIES:
        assert re.fullmatch(r"[a-z]+", slug)
