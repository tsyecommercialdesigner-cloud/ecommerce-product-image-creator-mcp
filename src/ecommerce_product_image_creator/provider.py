"""Map one generation to multipart and parse gateway receipts without I/O."""

import hashlib
import math
import re
from dataclasses import dataclass, field
from typing import Any

from .image_files import ImageInput

ENDPOINT = "https://ai.t8star.org/v1/images/edits?async=true"
MODELS = frozenset({"gpt-image-2.5-sunburst", "gpt-image-2.5-flare"})


class ProviderError(ValueError):
    """Sanitized local mapping error."""


@dataclass(frozen=True)
class ImageRequest:
    stage: str
    model: str
    prompt: str = field(repr=False)
    images: tuple[ImageInput, ...] = field(repr=False)


@dataclass(frozen=True)
class ProviderResult:
    state: str
    task_id: str | None = None
    image_urls: tuple[str, ...] = field(default=(), repr=False)
    cost: float | None = None

    @property
    def result_available(self) -> bool:
        return len(self.image_urls) == 1


@dataclass(frozen=True)
class SerializedRequest:
    method: str
    url: str
    headers: dict[str, str]
    body: bytes = field(repr=False)


def serialize_request(request: ImageRequest) -> SerializedRequest:
    """Encode already validated images in input order, with no local filenames."""
    if (
        request.model not in MODELS
        or not request.prompt.strip()
        or (request.stage == "form" and not 1 <= len(request.images) <= 6)
        or (request.stage == "mock" and not 2 <= len(request.images) <= 3)
        or request.stage not in {"form", "mock"}
    ):
        raise ProviderError("Invalid image request")
    fields = (("model", request.model), ("prompt", request.prompt))
    values = [value.encode("utf-8") for _, value in fields]
    for image in request.images:
        if (
            image.mime not in ("image/png", "image/jpeg")
            or hashlib.sha256(image.data).hexdigest() != image.sha256
        ):
            raise ProviderError("Invalid image data")
        values.append(image.data)
    digest = hashlib.sha256()
    for value in values:
        digest.update(len(value).to_bytes(8, "big"))
        digest.update(value)
    seed = digest.hexdigest()
    boundary = f"product-image-{seed}"
    counter = 0
    while any(("--" + boundary).encode("ascii") in value for value in values):
        counter += 1
        boundary = f"product-image-{seed}-{counter}"
    chunks: list[bytes] = []
    for name, value in fields:
        chunks.extend(
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                value.encode("utf-8"),
                b"\r\n",
            )
        )
    for index, image in enumerate(request.images, 1):
        extension = "png" if image.mime == "image/png" else "jpg"
        chunks.extend(
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="image[]"; filename="image-{index:02}.{extension}"\r\nContent-Type: {image.mime}\r\n\r\n'.encode(),
                image.data,
                b"\r\n",
            )
        )
    chunks.append(f"--{boundary}--\r\n".encode())
    return SerializedRequest(
        "POST",
        ENDPOINT,
        {"Content-Type": f"multipart/form-data; boundary={boundary}"},
        b"".join(chunks),
    )


def _id(value: Any) -> str | None:
    return (
        value
        if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value)
        else None
    )


def transport_unknown() -> ProviderResult:
    return ProviderResult("unknown")


def build_query_path(task_id: str) -> str:
    if not _id(task_id):
        raise ProviderError("Invalid upstream task identifier")
    return f"/v1/images/tasks/{task_id}"


def parse_submission(http_status: int, payload: Any) -> ProviderResult:
    if http_status != 200 or not isinstance(payload, dict):
        return transport_unknown()
    if "code" in payload and payload["code"] != "success":
        return transport_unknown()
    raw_data = payload.get("data")
    candidates = [payload.get("task_id")]
    if isinstance(raw_data, str):
        candidates.append(raw_data)
    elif isinstance(raw_data, dict):
        candidates.append(raw_data.get("task_id"))
    ids = {_id(value) for value in candidates if value is not None}
    if None in ids or len(ids) != 1:
        return transport_unknown()
    return ProviderResult("accepted", task_id=next(iter(ids)))


def parse_query(http_status: int, payload: Any, task_id: str) -> ProviderResult:
    if not _id(task_id) or http_status != 200 or not isinstance(payload, dict):
        return transport_unknown()
    if "code" in payload and payload["code"] != "success":
        return transport_unknown()
    if "task_id" in payload and _id(payload["task_id"]) != task_id:
        return transport_unknown()
    data = payload.get("data")
    if not isinstance(data, dict) or _id(data.get("task_id")) != task_id:
        return transport_unknown()
    status = data.get("status")
    states = {
        "NOT_START": "pending",
        "IN_PROGRESS": "running",
        "FAILURE": "failed",
        "SUCCESS": "succeeded",
    }
    if not isinstance(status, str) or status not in states:
        return transport_unknown()
    cost = data.get("cost")
    try:
        amount = (
            float(cost)
            if isinstance(cost, (int, float))
            and not isinstance(cost, bool)
            and math.isfinite(cost)
            and cost >= 0
            else None
        )
    except (OverflowError, ValueError):
        amount = None
    urls: tuple[str, ...] = ()
    inner = data.get("data")
    if (
        status == "SUCCESS"
        and isinstance(inner, dict)
        and isinstance(inner.get("data"), list)
    ):
        items = inner["data"]
        if all(
            isinstance(item, dict) and isinstance(item.get("url"), str) and item["url"]
            for item in items
        ):
            urls = tuple(item["url"] for item in items)
    return ProviderResult(
        states[status],
        task_id=task_id,
        image_urls=urls,
        cost=amount,
    )
