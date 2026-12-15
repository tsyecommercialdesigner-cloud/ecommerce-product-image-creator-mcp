"""Multipart and response mapping for both stages and models."""

import hashlib
import socket
from dataclasses import replace
from email import policy
from email.parser import BytesParser
from io import BytesIO

import httpx2
import pytest
from PIL import Image

from ecommerce_product_image_creator.image_files import ImageInput
from ecommerce_product_image_creator.provider import (
    ENDPOINT,
    ImageRequest,
    ProviderError,
    build_query_path,
    parse_query,
    parse_submission,
    serialize_request,
)


def capture(candidate: ImageRequest):
    request = serialize_request(candidate)
    seen = []

    def receive(incoming):
        seen.append(incoming)
        return httpx2.Response(200, json={"task_id": "fixture-id"})

    with httpx2.Client(
        transport=httpx2.MockTransport(receive), trust_env=False
    ) as client:
        response = client.request(
            request.method, request.url, headers=request.headers, content=request.body
        )
    assert response.json() == {"task_id": "fixture-id"} and len(seen) == 1
    parsed = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: "
        + seen[0].headers["content-type"].encode()
        + b"\r\nMIME-Version: 1.0\r\n\r\n"
        + seen[0].content
    )
    return seen[0], list(parsed.iter_parts())


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("network forbidden")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)


def image_part(index: int) -> ImageInput:
    out = BytesIO()
    mime = "image/jpeg" if index % 2 else "image/png"
    Image.new("RGB", (index + 3, 4), (index, 20, 30)).save(
        out, format="JPEG" if index % 2 else "PNG"
    )
    data = out.getvalue()
    return ImageInput(data, hashlib.sha256(data).hexdigest(), mime)


@pytest.mark.parametrize("model", ["gpt-image-2.5-sunburst", "gpt-image-2.5-flare"])
@pytest.mark.parametrize(
    "stage,count", [("form", 1), ("form", 6), ("mock", 2), ("mock", 3)]
)
def test_model_stage_request_received(model, stage, count):
    candidate = ImageRequest(
        stage, model, "候选提示", tuple(image_part(i) for i in range(count))
    )
    received, parts = capture(candidate)
    assert str(received.url) == ENDPOINT and received.method == "POST"
    assert [p.get_param("name", header="content-disposition") for p in parts] == [
        "model",
        "prompt",
    ] + ["image[]"] * count
    assert parts[0].get_payload(decode=True) == model.encode()
    assert parts[1].get_payload(decode=True) == candidate.prompt.encode()
    assert [p.get_payload(decode=True) for p in parts[2:]] == [
        i.data for i in candidate.images
    ]
    assert [p.get_content_type() for p in parts[2:]] == [
        i.mime for i in candidate.images
    ]

    assert [p.get_filename() for p in parts[2:]] == [
        f"image-{n:02}.{'png' if n % 2 else 'jpg'}" for n in range(1, count + 1)
    ]


@pytest.mark.parametrize(
    "stage,count", [("form", 0), ("form", 7), ("mock", 0), ("mock", 1), ("mock", 4)]
)
def test_invalid_image_counts(stage, count):
    req = ImageRequest(
        stage,
        "gpt-image-2.5-sunburst",
        "prompt",
        tuple(image_part(i) for i in range(count)),
    )
    with pytest.raises(ProviderError):
        serialize_request(req)


@pytest.mark.parametrize(
    "change",
    [
        {"model": "other"},
        {"stage": "other"},
        {"prompt": " "},
        {"images": (replace(image_part(0), data=b"bad"),)},
        {"images": (replace(image_part(0), mime="text/plain"),)},
    ],
)
def test_unsupported_request_is_rejected(change):
    req = ImageRequest("form", "gpt-image-2.5-flare", "prompt", (image_part(0),))
    with pytest.raises(ProviderError):
        serialize_request(replace(req, **change))


@pytest.mark.parametrize(
    "status,payload,expected",
    [
        (200, {"task_id": "up-1"}, "accepted"),
        (200, {}, "unknown"),
        (200, {"task_id": "../bad"}, "unknown"),
        (200, {"task_id": "up-1", "data": "other"}, "unknown"),
        (429, {}, "unknown"),
        (503, {}, "unknown"),
        (200, [], "unknown"),
    ],
)
def test_fake_submission_identity_and_ambiguous_errors(status, payload, expected):
    calls = []

    def receiver(request):
        calls.append(request)
        return httpx2.Response(status, json=payload)

    with httpx2.Client(
        transport=httpx2.MockTransport(receiver), trust_env=False
    ) as client:
        response = client.post(ENDPOINT, content=b"fixture")
    result = parse_submission(response.status_code, response.json())
    assert result.state == expected and len(calls) == 1
    assert result.task_id == ("up-1" if expected == "accepted" else None)


@pytest.mark.parametrize(
    "status,remote_id,expected",
    [
        ("NOT_START", "up-1", "pending"),
        ("IN_PROGRESS", "up-1", "running"),
        ("SUCCESS", "up-1", "succeeded"),
        ("FAILURE", "up-1", "failed"),
        ("UNKNOWN", "up-1", "unknown"),
        ("SUCCESS", "other", "unknown"),
        ("SUCCESS", None, "unknown"),
    ],
)
def test_fake_query_bound_to_submission_identity(status, remote_id, expected):
    calls = []

    def receiver(request):
        calls.append(request)
        return httpx2.Response(
            200,
            json={
                "data": {
                    "task_id": remote_id,
                    "status": status,
                    "data": {"data": [{"url": "https://example.invalid/a"}]},
                }
            },
        )

    accepted = parse_submission(200, {"task_id": "up-1"})
    assert accepted.task_id == "up-1"
    with httpx2.Client(
        transport=httpx2.MockTransport(receiver), trust_env=False
    ) as client:
        response = client.get(
            "https://ai.t8star.org" + build_query_path(accepted.task_id)
        )
    result = parse_query(response.status_code, response.json(), accepted.task_id)
    assert result.state == expected and len(calls) == 1
    assert result.task_id == ("up-1" if expected != "unknown" else None)
