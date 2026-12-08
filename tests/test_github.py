from __future__ import annotations

import http.client
import io
import json
import urllib.error
import urllib.request
from email.message import Message
from typing import Any

import pytest

from receipts import github as g


class Resp(io.BytesIO):
    def __enter__(self) -> Resp:
        return self

    def __exit__(self, *a: object) -> None:
        self.close()


def http_error(code: int, headers: dict[str, str] | None = None, body: str = "") -> Exception:
    msg = Message()
    for k, val in (headers or {}).items():
        msg[k] = val
    return urllib.error.HTTPError("https://x", code, "err", msg, io.BytesIO(body.encode()))


class Opener:
    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = outcomes
        self.requests: list[urllib.request.Request] = []

    def __call__(self, req: urllib.request.Request) -> Resp:
        self.requests.append(req)
        out = self.outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return Resp(json.dumps(out).encode())


def client(outcomes: list[Any]) -> tuple[g.Client, Opener, list[float]]:
    opener = Opener(outcomes)
    slept: list[float] = []
    return g.Client(token="TOKEN", opener=opener, sleep=slept.append), opener, slept


def test_rest_builds_url_and_headers() -> None:
    c, op, _ = client([{"ok": 1}])
    assert c.rest("/repos/o/r", {"per_page": "5"}) == {"ok": 1}
    req = op.requests[0]
    assert req.full_url == "https://api.github.com/repos/o/r?per_page=5"
    assert req.get_header("Authorization") == "Bearer TOKEN"
    assert req.get_method() == "GET"


def test_graphql_posts_query_and_returns_data() -> None:
    c, op, _ = client([{"data": {"x": 1}}])
    assert c.graphql("query{x}", {"a": 1}) == {"x": 1}
    req = op.requests[0]
    assert req.get_method() == "POST"
    assert isinstance(req.data, bytes)
    assert json.loads(req.data) == {"query": "query{x}", "variables": {"a": 1}}


@pytest.mark.parametrize(
    "payload",
    [{"errors": [{"message": "bad"}], "data": None}, {"data": None}, [1, 2]],
)
def test_graphql_errors_raise(payload: Any) -> None:
    c, _, _ = client([payload])
    with pytest.raises(g.GitHubError):
        c.graphql("q", {})


def test_retries_on_retry_after() -> None:
    c, _, slept = client([http_error(403, {"Retry-After": "7"}), {"ok": 1}])
    assert c.rest("/x") == {"ok": 1}
    assert slept == [7.0]


def test_retries_on_429_without_headers_uses_default() -> None:
    c, _, slept = client([http_error(429), {"ok": 1}])
    assert c.rest("/x") == {"ok": 1}
    assert slept == [float(g.DEFAULT_WAIT)]


def test_retries_on_rate_limit_body() -> None:
    c, _, slept = client([http_error(403, body="You have exceeded a secondary rate limit"), {}])
    assert c.rest("/x") == {}
    assert len(slept) == 1


def test_403_permission_error_is_not_retried() -> None:
    c, op, slept = client([http_error(403, body="Resource not accessible")])
    with pytest.raises(g.GitHubError, match="HTTP 403"):
        c.rest("/x")
    assert slept == []
    assert len(op.requests) == 1


def test_404_is_not_retried() -> None:
    c, _, slept = client([http_error(404)])
    with pytest.raises(g.GitHubError, match="HTTP 404"):
        c.rest("/x")
    assert slept == []


@pytest.mark.parametrize(
    "exc",
    [
        urllib.error.URLError(ConnectionResetError(10054, "reset by peer")),
        ConnectionResetError(10054, "reset by peer"),
        TimeoutError("timed out"),
        http.client.IncompleteRead(b"partial"),
        http.client.RemoteDisconnected("closed"),
    ],
)
def test_network_errors_are_retried_with_backoff(exc: Exception) -> None:
    c, _, slept = client([exc, exc, {"ok": 1}])
    assert c.rest("/x") == {"ok": 1}
    assert slept == [g.NETWORK_WAIT, g.NETWORK_WAIT * 2]


@pytest.mark.parametrize("code", [500, 502, 503, 504])
def test_5xx_is_retried(code: int) -> None:
    c, _, slept = client([http_error(code), {"ok": 1}])
    assert c.rest("/x") == {"ok": 1}
    assert slept == [g.NETWORK_WAIT]


def test_network_error_gives_up_as_github_error() -> None:
    reset = ConnectionResetError(10054, "reset")
    c, op, slept = client([reset for _ in range(g.RETRIES)])
    with pytest.raises(g.GitHubError, match="network error"):
        c.rest("/x")
    assert len(op.requests) == g.RETRIES
    assert len(slept) == g.RETRIES - 1


def test_5xx_gives_up_as_github_error() -> None:
    c, _, _ = client([http_error(502) for _ in range(g.RETRIES)])
    with pytest.raises(g.GitHubError, match="HTTP 502"):
        c.rest("/x")


def test_gives_up_after_retries() -> None:
    c, op, slept = client([http_error(429) for _ in range(g.RETRIES)])
    with pytest.raises(g.GitHubError):
        c.rest("/x")
    assert len(op.requests) == g.RETRIES
    assert len(slept) == g.RETRIES - 1


def test_reset_header_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("receipts.github.time.time", lambda: 1000.0)
    e = http_error(403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1030"})
    assert isinstance(e, urllib.error.HTTPError)
    assert g._wait_seconds(e) == 31.0


def test_token_is_fetched_lazily_once(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def fake_token() -> str:
        calls.append(1)
        return "T"

    monkeypatch.setattr(g, "gh_token", fake_token)
    opener = Opener([{}, {}])
    c = g.Client(opener=opener, sleep=lambda s: None)
    assert calls == []
    c.rest("/a")
    c.rest("/b")
    assert calls == [1]


def test_gh_token_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    class Out:
        returncode = 1
        stdout = ""

    monkeypatch.setattr("receipts.github.subprocess.run", lambda *a, **k: Out())
    with pytest.raises(g.GitHubError, match="gh auth login"):
        g.gh_token()
