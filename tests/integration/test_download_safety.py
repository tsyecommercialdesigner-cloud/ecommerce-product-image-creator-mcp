"""Download policy and streaming checks, without an upstream service."""

import socket
from contextlib import contextmanager
from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image

from ecommerce_product_image_creator import dns_isolation, download_safety
from ecommerce_product_image_creator.image_files import ResourceBudget


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def deny(*_args, **_kwargs):
        raise AssertionError("network forbidden")

    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket, "create_connection", deny)


@pytest.fixture
def download_case(monkeypatch):
    monkeypatch.setenv("TEAM_DOWNLOAD_HOSTS", "artifact.example.org")
    monkeypatch.setattr(dns_isolation, "resolve_in_process", lambda *_: ("1.1.1.1",))
    stream = BytesIO()
    Image.new("RGB", (8, 8), "red").save(stream, format="PNG")
    calls = []
    response = SimpleNamespace(
        status_code=200,
        headers={"content-type": "image/png"},
        body=stream.getvalue(),
        peer="1.1.1.1",
        tls=True,
    )

    def chunks(chunk_size):
        for i in range(0, len(response.body), chunk_size):
            yield response.body[i : i + chunk_size]

    response.iter_raw = chunks

    @contextmanager
    def open_pinned(url, host, addresses, limits):
        calls.append((host, addresses))
        yield response

    monkeypatch.setattr(download_safety, "_open_pinned", open_pinned)
    monkeypatch.setattr(
        download_safety, "_verify_peer", lambda r, h, ips: r.tls and r.peer in ips
    )

    def fetch(url="https://artifact.example.org/result", max_bytes=100000):
        limits = download_safety.DownloadLimits(max_bytes, 8, 1, 1, 5, 16384, 3, 8)
        return download_safety.fetch_image(
            url, limits, ResourceBudget(100000, 10000, 100000)
        )

    return fetch, calls, response


@pytest.mark.parametrize(
    "url",
    [
        "https://untrusted.invalid/result",
        "file:///etc/passwd",
        "http://artifact.example.org/result",
        "https://user@artifact.example.org/result",
        "https://127.0.0.1/",
        "https://[::1]/",
        "https://artifact.example.org:444/",
        "https://artifact.example.org/#frag",
        "https://artifact.example.org\\@evil.test/",
    ],
)
def test_unsafe_url_rejected_before_transport(url, download_case):
    fetch, calls, _ = download_case
    with pytest.raises(ValueError):
        fetch(url)
    assert not calls


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.1",
        "169.254.169.254",
        "0.0.0.0",
        "224.0.0.1",
        "::1",
        "fc00::1",
        "fe80::1",
        "::ffff:127.0.0.1",
    ],
)
def test_forbidden_dns_answer_blocks_even_mixed_set(
    address, download_case, monkeypatch
):
    fetch, calls, _ = download_case
    monkeypatch.setattr(
        dns_isolation, "resolve_in_process", lambda *_: ("1.1.1.1", address)
    )
    with pytest.raises(ValueError, match="download_dns_unverified"):
        fetch()
    assert not calls


def test_rebinding_or_unverified_tls_stops_before_body(download_case):
    fetch, calls, response = download_case
    response.peer = "127.0.0.1"
    with pytest.raises(ValueError, match="download_peer_unverified"):
        fetch()
    response.peer = "1.1.1.1"
    response.tls = False
    with pytest.raises(ValueError, match="download_peer_unverified"):
        fetch()
    assert len(calls) == 2


@pytest.mark.parametrize("status", [301, 302, 307, 308, 429, 500])
def test_redirect_and_error_status_never_followed(status, download_case):
    fetch, calls, response = download_case
    response.status_code = status
    response.headers["location"] = "https://elsewhere.test"
    with pytest.raises(ValueError, match="download_status_rejected"):
        fetch()
    assert len(calls) == 1


@pytest.mark.parametrize(
    "change",
    ["length_large", "length_wrong", "mime", "mismatch", "invalid_image", "size"],
)
def test_stream_and_content_fail_closed(change, download_case):
    fetch, _, response = download_case
    if change == "length_large":
        response.headers["content-length"] = "100001"
    elif change == "length_wrong":
        response.headers["content-length"] = str(len(response.body) + 1)
    elif change == "mime":
        response.headers["content-type"] = "text/html"
    elif change == "mismatch":
        response.headers["content-type"] = "image/jpeg"
    elif change == "invalid_image":
        response.body = b"not an image"
    with pytest.raises(ValueError):
        fetch(max_bytes=16 if change == "size" else 100000)


@pytest.mark.parametrize("times", [(0.0, 10.0), (0.0, 0.01, 10.0)])
def test_total_budget_includes_dns_and_stream(times, download_case, monkeypatch):
    fetch, calls, _ = download_case
    timestamps = iter(times)
    monkeypatch.setattr(download_safety, "_monotonic", lambda: next(timestamps))
    with pytest.raises(ValueError, match="download_deadline_exceeded"):
        fetch()
    assert len(calls) == len(times) - 2
