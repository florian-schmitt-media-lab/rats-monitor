"""Tests für den gemeinsamen OpenAI-Client mit Key-Failover (openai_client.py).

Kein Netz: `post` wird als Fake injiziert. Geprüft werden Key-Auswahl
(api_keys) und die Failover-Logik von post_chat: JEDER Fehlschlag eines Keys
(Transportfehler ODER jeder Nicht-200-Status, inkl. 401/403/429/400/5xx) ->
nächster Key; alle Keys durch -> Fehler; 200 -> Rohantwort. Fehler-Bodies
werden um key-förmige Zeichenketten bereinigt.
"""
import pytest

import openai_client as oc


class _Err(RuntimeError):
    """Stellvertreter-Fehlerklasse (wie OpenAIError/OpenAIEntitiesError)."""


class _FakeResp:
    def __init__(self, status_code=200, payload=None, text="boom"):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


# --- api_keys ---------------------------------------------------------------

def test_api_keys_orders_primary_then_backup():
    env = {"OPENAI_API_KEY": "prim", "OPENAI_API_KEY_BACKUP": "back"}
    assert oc.api_keys(env) == ["prim", "back"]


def test_api_keys_drops_empty_values():
    env = {"OPENAI_API_KEY": "prim", "OPENAI_API_KEY_BACKUP": "  "}
    assert oc.api_keys(env) == ["prim"]


def test_api_keys_dedupes_preserving_order():
    env = {"OPENAI_API_KEY": "same", "OPENAI_API_KEY_BACKUP": "same"}
    assert oc.api_keys(env) == ["same"]


def test_api_keys_empty_env_returns_empty():
    assert oc.api_keys({}) == []


# --- post_chat --------------------------------------------------------------

def _capturing_post(responses):
    """Gibt nacheinander die vorgegebenen Fake-Responses zurück und merkt sich
    die gesendeten Header/URLs."""
    calls = []

    def post(url, json=None, timeout=None, headers=None):
        calls.append({"url": url, "payload": json, "headers": headers})
        resp = responses[len(calls) - 1]
        if isinstance(resp, Exception):
            raise resp
        return resp

    post.calls = calls
    return post


def test_failover_from_429_to_backup_returns_parsed_dict():
    post = _capturing_post([
        _FakeResp(status_code=429, text="quota"),
        _FakeResp(status_code=200, payload={"ok": True}),
    ])
    out = oc.post_chat({"m": 1}, timeout=5, error_cls=_Err,
                       keys=["prim", "back"], post=post, log=lambda *a: None)
    assert out == {"ok": True}
    assert len(post.calls) == 2
    # Der zweite (Backup-)Key muss im Bearer-Header stehen.
    assert post.calls[1]["headers"]["Authorization"] == "Bearer back"


@pytest.mark.parametrize("status", [401, 403, 429, 400, 500, 503])
def test_failover_on_any_non_200_status(status):
    # Widerruf (401), Sperre (403), Budget/Ratelimit (429), Request-Bug (400)
    # und Serverfehler (5xx) schalten ALLE auf den nächsten Key.
    post = _capturing_post([
        _FakeResp(status_code=status, text="boom"),
        _FakeResp(status_code=200, payload={"ok": True}),
    ])
    out = oc.post_chat({}, timeout=5, error_cls=_Err,
                       keys=["prim", "back"], post=post, log=lambda *a: None)
    assert out == {"ok": True}
    assert len(post.calls) == 2
    assert post.calls[1]["headers"]["Authorization"] == "Bearer back"


@pytest.mark.parametrize("status", [400, 500])
def test_non_key_status_exhausts_all_keys_before_raising(status):
    # Auch ein deterministischer 400/5xx probiert alle Keys, bevor er wirft —
    # der letzte Fehler-Body bleibt zur Diagnose in der Meldung.
    post = _capturing_post([
        _FakeResp(status_code=status, text="first"),
        _FakeResp(status_code=status, text="cause-detail"),
    ])
    with pytest.raises(_Err) as exc:
        oc.post_chat({}, timeout=5, error_cls=_Err,
                     keys=["prim", "back"], post=post, log=lambda *a: None)
    assert len(post.calls) == 2
    assert "erschoepft" in str(exc.value)
    assert "cause-detail" in str(exc.value)


def test_all_keys_429_raises_with_exhaustion_message():
    post = _capturing_post([
        _FakeResp(status_code=429, text="quota1"),
        _FakeResp(status_code=429, text="quota2"),
    ])
    with pytest.raises(_Err) as exc:
        oc.post_chat({}, timeout=5, error_cls=_Err,
                     keys=["prim", "back"], post=post, log=lambda *a: None)
    assert len(post.calls) == 2
    assert "erschoepft" in str(exc.value)


def test_no_keys_raises_exact_not_set_message():
    with pytest.raises(_Err) as exc:
        oc.post_chat({}, timeout=5, error_cls=_Err, keys=[], post=lambda **k: None)
    assert str(exc.value) == "OPENAI_API_KEY not set"


def test_returns_raw_dict_without_parsing():
    post = _capturing_post([_FakeResp(status_code=200,
                                      payload={"choices": [1, 2, 3]})])
    out = oc.post_chat({}, timeout=5, error_cls=_Err, keys=["k"], post=post)
    assert out == {"choices": [1, 2, 3]}


def test_non_json_200_body_raises():
    post = _capturing_post([_FakeResp(status_code=200, payload=None,
                                      text="<html>oops</html>")])
    with pytest.raises(_Err):
        oc.post_chat({}, timeout=5, error_cls=_Err, keys=["k"], post=post)


def test_transport_error_on_last_key_raises_exhaustion_message():
    import requests
    post = _capturing_post([requests.RequestException("conn reset")])
    with pytest.raises(_Err) as exc:
        oc.post_chat({}, timeout=5, error_cls=_Err, keys=["k"], post=post,
                     log=lambda *a: None)
    assert "erschoepft" in str(exc.value)
    assert "Transportfehler" in str(exc.value)


def test_exhaustion_message_scrubs_key_material():
    # OpenAIs 401-Body echot ein (maskiertes) Key-Fragment zurück -> darf nicht
    # in Log/Mail landen. Der Scrub ersetzt jedes sk-…-Muster.
    leaked = "Incorrect API key provided: sk-proj-SECRETmiddle1234ABCD."
    post = _capturing_post([_FakeResp(status_code=401, text=leaked)])
    with pytest.raises(_Err) as exc:
        oc.post_chat({}, timeout=5, error_cls=_Err, keys=["sk-proj-realkey000"],
                     post=post, log=lambda *a: None)
    msg = str(exc.value)
    assert "sk-proj-SECRETmiddle1234ABCD" not in msg
    assert "sk-proj-realkey000" not in msg
    assert "sk-***" in msg


def test_transport_error_fails_over_to_next_key():
    import requests
    post = _capturing_post([
        requests.RequestException("conn reset"),
        _FakeResp(status_code=200, payload={"ok": 1}),
    ])
    out = oc.post_chat({}, timeout=5, error_cls=_Err,
                       keys=["prim", "back"], post=post)
    assert out == {"ok": 1}
    assert len(post.calls) == 2
