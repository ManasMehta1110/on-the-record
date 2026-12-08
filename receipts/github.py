"""Minimal GitHub API client: REST GET and GraphQL.

Retries rate limits (waiting as GitHub asks, including GraphQL's in-body
RATE_LIMITED error), 5xx responses, dropped connections and unreadable JSON
(exponential back-off). Other HTTP errors fail at once. REST list endpoints
are paginated with `rest_pages`; `rest` returns one page only.

The token comes from `gh auth token` at first use. It is kept in memory only:
never printed, logged or written to disk.
"""

from __future__ import annotations

import http.client
import json
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

API = "https://api.github.com"
GH = r"C:\Program Files\GitHub CLI\gh.exe"
USER_AGENT = "on-the-record"
RETRIES = 5
DEFAULT_WAIT = 60
NETWORK_WAIT = 5  # doubled on each retry of a network or 5xx failure
PER_PAGE = 100
MAX_PAGES = 100

Opener = Callable[[urllib.request.Request], Any]
Sleeper = Callable[[float], None]


class GitHubError(RuntimeError):
    """A request failed for a reason retrying will not fix."""


def gh_token() -> str:
    """Read the token from the GitHub CLI. Raises if the CLI is not logged in."""
    out = subprocess.run([GH, "auth", "token"], capture_output=True, text=True, check=False)
    token = out.stdout.strip()
    if out.returncode != 0 or not token:
        raise GitHubError("gh auth token failed; run `gh auth login` first")
    return token


def _open(req: urllib.request.Request) -> Any:
    return urllib.request.urlopen(req, timeout=60)


class Client:
    """REST and GraphQL calls. `opener` and `sleep` are injectable for tests."""

    def __init__(
        self,
        token: str | None = None,
        opener: Opener = _open,
        sleep: Sleeper = time.sleep,
    ) -> None:
        self._token = token
        self._opener = opener
        self._sleep = sleep

    def _auth(self) -> str:
        if self._token is None:
            self._token = gh_token()
        return self._token

    def _request(self, req: urllib.request.Request) -> Any:
        for attempt in range(RETRIES):
            last = attempt == RETRIES - 1
            try:
                with self._opener(req) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                limited = e.code == 429 or (e.code == 403 and _is_rate_limit(e))
                if limited and not last:
                    self._sleep(_wait_seconds(e))
                    continue
                if e.code >= 500 and not last:
                    self._sleep(NETWORK_WAIT * 2**attempt)
                    continue
                raise GitHubError(f"HTTP {e.code} for {req.full_url}") from e
            except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
                # Dropped or reset connection, timeout, truncated or garbled
                # response (json.JSONDecodeError is a ValueError).
                if not last:
                    self._sleep(NETWORK_WAIT * 2**attempt)
                    continue
                raise GitHubError(f"network error for {req.full_url}: {e}") from e
        raise GitHubError(f"gave up after {RETRIES} attempts for {req.full_url}")

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._auth()}",
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
        }

    def rest(self, path: str, params: dict[str, str] | None = None) -> Any:
        query = "?" + urllib.parse.urlencode(params) if params else ""
        return self._request(urllib.request.Request(API + path + query, headers=self._headers()))

    def rest_pages(
        self, path: str, key: str | None = None, params: dict[str, str] | None = None
    ) -> list[Any]:
        """Every item of a paginated REST list.

        `key` names the list inside an object response (e.g. "check_runs");
        leave it out for endpoints that return a bare list.
        """
        items: list[Any] = []
        for page in range(1, MAX_PAGES + 1):
            q = {**(params or {}), "per_page": str(PER_PAGE), "page": str(page)}
            out = self.rest(path, q)
            batch = out if key is None else out.get(key)
            if not isinstance(batch, list):
                raise GitHubError(f"expected a list at {key or 'top level'} for {path}")
            items += batch
            total = None if key is None else out.get("total_count")
            if len(batch) < PER_PAGE or (isinstance(total, int) and len(items) >= total):
                return items
        raise GitHubError(f"more than {MAX_PAGES} pages for {path}")

    def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps({"query": query, "variables": variables}).encode()
        for attempt in range(RETRIES):
            req = urllib.request.Request(
                API + "/graphql", data=body, headers=self._headers(), method="POST"
            )
            out = self._request(req)
            if not isinstance(out, dict):
                raise GitHubError("GraphQL returned a non-object")
            errors = out.get("errors")
            if errors:
                limited = any(
                    isinstance(e, dict) and e.get("type") == "RATE_LIMITED" for e in errors
                )
                if limited and attempt < RETRIES - 1:
                    self._sleep(float(DEFAULT_WAIT))
                    continue
                raise GitHubError(f"GraphQL errors: {errors}")
            data = out.get("data")
            if not isinstance(data, dict):
                raise GitHubError("GraphQL returned no data")
            return data
        raise GitHubError(f"GraphQL rate limited {RETRIES} times")


def _is_rate_limit(e: urllib.error.HTTPError) -> bool:
    if e.headers.get("Retry-After") or e.headers.get("X-RateLimit-Remaining") == "0":
        return True
    try:
        text = e.read().decode("utf-8", "replace").lower()
    except Exception:
        return False
    return "rate limit" in text


def _wait_seconds(e: urllib.error.HTTPError) -> float:
    retry_after = e.headers.get("Retry-After")
    if retry_after and retry_after.isdigit():
        return float(retry_after)
    # The reset time belongs to the hourly quota. Only wait for it when that
    # quota is used up; a secondary (burst) limit clears much sooner.
    reset = e.headers.get("X-RateLimit-Reset")
    if e.headers.get("X-RateLimit-Remaining") == "0" and reset and reset.isdigit():
        return max(1.0, float(reset) - time.time() + 1)
    return float(DEFAULT_WAIT)
