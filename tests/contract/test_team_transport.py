"""One-shot transport with fake connections and isolated credentials."""

import hashlib
from io import BytesIO

import pytest
from PIL import Image

from ecommerce_product_image_creator import config, provider, team_transport
from ecommerce_product_image_creator.image_files import ImageInput


def request():
    buf = BytesIO()
    Image.new("RGB", (3, 3)).save(buf, format="PNG")
    data = buf.getvalue()
    return provider.ImageRequest(
        "form",
        "gpt-image-2.5-sunburst",
        "test prompt",
        (ImageInput(data, hashlib.sha256(data).hexdigest(), "image/png"),),
    )


def test_disabled_generation_does_not_open_socket(monkeypatch):
    monkeypatch.delenv("ENABLE_REAL_GENERATION", raising=False)

    def forbidden(*_args):
        raise AssertionError("network boundary reached")

    monkeypatch.setattr(team_transport, "_open_connection", forbidden)
    monkeypatch.setattr(config, "load_config", forbidden)
    with pytest.raises(ValueError, match="team_generation_disabled"):
        team_transport.submit_once(request())


@pytest.mark.parametrize("failure", [False, True])
def test_fake_transport_sends_only_one_post(monkeypatch, failure):
    calls = []

    class Response:
        status = 200

        def read(self, _limit):
            return b'{"task_id":"test-id"}'

    class Connection:
        def request(self, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if failure:
                raise TimeoutError("sensitive transport detail")

        def getresponse(self):
            return Response()

        def close(self):
            calls.append("closed")

    monkeypatch.setenv("ENABLE_REAL_GENERATION", "true")
    monkeypatch.delenv("TEAM_MODE", raising=False)
    monkeypatch.setattr(team_transport, "_open_connection", lambda *_: Connection())
    monkeypatch.setattr(config, "load_config", lambda: config.Config("fixture-key"))
    result = team_transport.submit_once(request())
    assert result.state == ("unknown" if failure else "accepted")
    assert len([item for item in calls if isinstance(item, tuple)]) == 1
    assert calls[-1] == "closed"
    assert "fixture-key" not in repr(result)


def test_team_is_default_but_paid_generation_is_opt_in(monkeypatch):
    monkeypatch.delenv("TEAM_MODE", raising=False)
    monkeypatch.delenv("ENABLE_REAL_GENERATION", raising=False)
    assert config.remote_mode_allowed() and not config.generation_enabled()
    monkeypatch.setenv("ENABLE_REAL_GENERATION", "true")
    assert config.generation_enabled()
    for value in ("false", "invalid"):
        monkeypatch.setenv("TEAM_MODE", value)
        assert not config.remote_mode_allowed() and not config.generation_enabled()


def test_team_query_is_opt_in_and_uses_original_task_id(monkeypatch):
    calls = []

    class Response:
        status = 200

        def read(self, _limit):
            return b'{"data":{"task_id":"up-1","status":"SUCCESS"}}'

    class Connection:
        def request(self, method, path, **kwargs):
            calls.append((method, path))

        def getresponse(self):
            return Response()

        def close(self):
            calls.append("closed")

    monkeypatch.setattr(team_transport, "_open_connection", lambda *_: Connection())
    monkeypatch.setattr(config, "load_config", lambda: config.Config("fixture-key"))
    monkeypatch.delenv("TEAM_MODE", raising=False)
    monkeypatch.delenv("ENABLE_TEAM_QUERY", raising=False)
    with pytest.raises(ValueError, match="team_query_disabled"):
        team_transport.query_once("up-1")
    assert calls == []
    monkeypatch.setenv("ENABLE_TEAM_QUERY", "true")
    with pytest.raises(ValueError, match="Invalid upstream task identifier"):
        team_transport.query_once("../other")
    payload = team_transport.query_once("up-1")
    assert (
        provider.parse_query(200, __import__("json").loads(payload), "up-1").state
        == "succeeded"
    )
    assert calls == [("GET", "/v1/images/tasks/up-1"), "closed"]
