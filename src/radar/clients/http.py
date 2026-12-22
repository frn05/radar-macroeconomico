"""Small HTTP layer with retry and exponential backoff."""
from __future__ import annotations

import json
import random
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


class BCBHTTPError(RuntimeError):
    """HTTP or content error returned by a BCB API."""


def get_json(
    url: str,
    *,
    params: dict[str, str | int] | None = None,
    timeout: int = 30,
    max_attempts: int = 5,
) -> dict[str, Any] | list[Any]:
    if params:
        separator = "&" if "?" in url else "?"
        query_string = urlencode(
            params,
            quote_via=quote,
            safe="",
        )
        url = f"{url}{separator}{query_string}"

    headers = {
        "Accept": "application/json",
        "User-Agent": "radar-macroeconomico/0.2",
    }
    retry_status = {408, 429, 500, 502, 503, 504}

    for attempt in range(1, max_attempts + 1):
        request = Request(url, headers=headers, method="GET")

        try:
            with urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8-sig")

            try:
                payload = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise BCBHTTPError(
                    f"Invalid JSON response from {url}: {raw[:200]!r}"
                ) from exc

            if not isinstance(payload, (dict, list)):
                raise BCBHTTPError(f"Unexpected JSON format from {url}")

            return payload

        except HTTPError as exc:
            if exc.code not in retry_status or attempt == max_attempts:
                body = exc.read().decode("utf-8", errors="replace")[:500]
                raise BCBHTTPError(
                    f"HTTP {exc.code} from {url}: {body}"
                ) from exc

        except (URLError, TimeoutError, ConnectionError) as exc:
            if attempt == max_attempts:
                raise BCBHTTPError(
                    f"Connection failure from {url}: {exc}"
                ) from exc

        time.sleep(min(2 ** (attempt - 1) + random.random(), 30))

    raise BCBHTTPError(f"Unexpected failure querying {url}")
