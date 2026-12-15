"""One-request HTTPS transport for Team image tools."""

from __future__ import annotations

import http.client
import json
import os
from urllib.parse import urlsplit

from . import config, provider

TIMEOUT_SECONDS = 30.0
RESPONSE_LIMIT = 65536


def _open_connection(host: str, timeout: float) -> http.client.HTTPSConnection:
    return http.client.HTTPSConnection(host, timeout=timeout)


def query_once(upstream_id: str) -> bytes:
    """Only query a gateway task at the configured provider."""
    if (
        not config.remote_mode_allowed()
        or os.getenv("ENABLE_TEAM_QUERY", "").lower() != "true"
    ):
        raise ValueError("team_query_disabled")
    path = provider.build_query_path(upstream_id)
    credential = config.load_config().api_key
    host = urlsplit(provider.ENDPOINT).hostname
    if host is None:
        raise ValueError("team_query_invalid")
    connection = None
    try:
        connection = _open_connection(host, TIMEOUT_SECONDS)
        connection.request(
            "GET",
            path,
            headers={"Authorization": "Bearer " + credential},
        )
        response = connection.getresponse()
        body = response.read(RESPONSE_LIMIT + 1)
        if response.status != 200 or len(body) > RESPONSE_LIMIT:
            raise ValueError("team_query_response_invalid")
        return body
    except (OSError, ValueError, http.client.HTTPException):
        raise ValueError("team_query_transport_failed") from None
    finally:
        if connection is not None:
            try:
                connection.close()
            except OSError:
                pass


def submit_once(request: provider.ImageRequest) -> provider.ProviderResult:
    """A single explicit MCP submission. No local transaction, replay or retry."""
    if not config.generation_enabled():
        raise ValueError("team_generation_disabled")
    wire = provider.serialize_request(request)
    credential = config.load_config().api_key
    target = urlsplit(wire.url)
    if target.hostname is None:
        raise ValueError("team_request_invalid")
    connection = None
    try:
        connection = _open_connection(target.hostname, TIMEOUT_SECONDS)
        path = target.path + ("?" + target.query if target.query else "")
        connection.request(
            "POST",
            path,
            body=wire.body,
            headers={**wire.headers, "Authorization": "Bearer " + credential},
        )
        response = connection.getresponse()
        body = response.read(RESPONSE_LIMIT + 1)
        if len(body) > RESPONSE_LIMIT:
            return provider.transport_unknown()
        try:
            payload = json.loads(body)
        except (ValueError, RecursionError):
            return provider.transport_unknown()
        return provider.parse_submission(response.status, payload)
    except (OSError, ValueError, http.client.HTTPException):
        return provider.transport_unknown()
    finally:
        if connection is not None:
            try:
                connection.close()
            except OSError:
                pass
