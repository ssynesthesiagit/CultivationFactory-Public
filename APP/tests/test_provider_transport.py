"""Synthetic transport boundaries; no sockets, model clients or real CLIs."""
import io
import json
import urllib.error
import urllib.request

import pytest

from agent_seats import d1
from agent_seats.providers import complete


@pytest.mark.parametrize("protocol", ["chat", "d1"])
@pytest.mark.parametrize("case", ["exact-limit", "oversize", "malformed"])
def test_seat_json_bounds_and_decode_errors_close_before_return(monkeypatch, protocol, case):
    expected = {"choices": [{"message": {"content": "A"}}], "usage": {"total_tokens": 7}}
    encoded = json.dumps(expected).encode()
    limit = 1024 * 1024
    raw = b"not json" if case == "malformed" else encoded + b" " * (
        limit - len(encoded) + (case == "oversize")
    )
    reads, calls = [], []

    class Response(io.BytesIO):
        def read(self, size):
            reads.append(size)
            return super().read(size)

    response = Response(raw)

    def open_response(request, timeout):
        calls.append((request, timeout))
        return response

    monkeypatch.setattr(urllib.request, "urlopen", open_response)

    def invoke():
        if protocol == "d1":
            return d1._read(urllib.request.Request("http://unit.test/decide"), 2)
        return complete({"kind": "openai_compatible", "base_url": "http://unit.test",
                         "model": "fake", "timeout_s": 2}, "prompt")

    if case == "oversize":
        with pytest.raises(ValueError) as error:
            invoke()
        assert str(error.value) == (
            "Decision reply is too large." if protocol == "d1" else "Provider reply is too large."
        )
    elif case == "malformed":
        with pytest.raises(json.JSONDecodeError):
            invoke()
    else:
        result = invoke()
        assert result == (expected if protocol == "d1" else ("A", {"total_tokens": 7}))
    assert response.closed
    assert reads == [limit + 1]
    assert len(calls) == 1 and calls[0][1] == 2


@pytest.mark.parametrize("protocol", ["chat", "d1"])
@pytest.mark.parametrize("failure", [
    TimeoutError("synthetic deadline"),
    urllib.error.URLError("synthetic connection failure"),
    urllib.error.HTTPError("http://unit.test", 403, "Forbidden", {}, None),
])
def test_seat_transport_errors_propagate_without_retry(monkeypatch, protocol, failure):
    calls = []

    def fail(request, timeout):
        calls.append((request, timeout))
        raise failure

    monkeypatch.setattr(urllib.request, "urlopen", fail)
    with pytest.raises(type(failure)) as error:
        if protocol == "d1":
            d1._read(urllib.request.Request("http://unit.test/decide"), 2)
        else:
            complete({"kind": "openai_compatible", "base_url": "http://unit.test",
                      "model": "fake", "timeout_s": 2}, "prompt")
    assert error.value is failure
    assert len(calls) == 1 and calls[0][1] == 2
