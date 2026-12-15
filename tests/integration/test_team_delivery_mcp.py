"""Stateless Team MCP: simulated gateway, real client, loopback TLS and files."""

import asyncio
import base64
import hashlib
import sys
from io import BytesIO
from pathlib import Path

from mcp import types
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from PIL import Image

from .test_pinned_https import tls_server  # noqa: F401


def test_form_and_mock_without_shared_state(tmp_path: Path, tls_server):  # noqa: F811
    ca, port, tls = tls_server
    legacy = tmp_path / "tasks.sqlite"
    legacy.write_bytes(b"existing user state")
    folder = tmp_path / "产品"
    folder.mkdir()
    photo = folder / "front.jpg"
    design = tmp_path / "logo.png"
    Image.new("RGB", (8, 8), "gray").save(photo)
    Image.new("RGB", (8, 8), "green").save(design)
    image = BytesIO()
    Image.new("RGB", (64, 64), "blue").save(image, format="PNG")
    tls["body"] = content = image.getvalue()
    calls = tmp_path / "calls"
    child = r"""
import ssl,sys,json,sqlite3
from pathlib import Path
from ecommerce_product_image_creator import config,team_transport,server,download_safety,pinned_https
def forbidden(*args,**kw):raise AssertionError("No SQLite in the MCP path")
sqlite3.connect=forbidden
config.load_config=lambda:config.Config("fake-key")
class FakeGateway:
    status=200
    def request(self,method,path,**kwargs):
        assert "private-marker" not in path
        with Path(sys.argv[1]).open("a") as f: f.write(method+"\n")
        if method=="POST":
            body=kwargs["body"]
            assert b"six-view composite" in body
            assert path=="/v1/images/edits?async=true"
            if b"gpt-image-2.5-flare" in body:
                assert body.count(b'name="image[]"')==2
                assert body.index(next(Path(sys.argv[4]).glob("*.png")).read_bytes())<body.index(Path(sys.argv[5]).read_bytes())
                self.payload={"task_id":"mock-id"}
            else:
                assert body.count(b'name="image[]"')==1 and b"gpt-image-2.5-sunburst" in body
                self.payload={"task_id":"form-id"}
        else:
            assert path.startswith("/v1/images/tasks/")
            task=path.split("/")[-1]
            url="https://artifact.test/image?private-marker"
            if task=="untrusted":url="https://untrusted.invalid/image"
            if task=="timeout":raise TimeoutError("private-marker")
            status={"pending":"NOT_START","running":"IN_PROGRESS","failed":"FAILURE"}.get(task,"SUCCESS")
            self.payload={"data":{"task_id":task if task!="mismatch" else "wrong","status":status,"data":{"data":[{"url":url}]}}}
    def getresponse(self):return self
    def read(self,n):return json.dumps(self.payload).encode()
    def close(self):pass
team_transport._open_connection=lambda *a: FakeGateway()
from ecommerce_product_image_creator import dns_isolation
dns_isolation.resolve_in_process=lambda *a:("1.1.1.1",)
pinned_https._allow_test_loopback=lambda ip,port: str(ip)=="127.0.0.1"
pinned_https._ssl_context=lambda:ssl.create_default_context(cafile=sys.argv[2])
def loopback(url,host,addresses,limits):
    assert host=="artifact.test" and addresses==("1.1.1.1",)
    return pinned_https.open_pinned(url,host,("127.0.0.1",),limits,port=int(sys.argv[3]))
download_safety._open_pinned=loopback
download_safety._verify_peer=lambda r,h,a:r.hostname==h and r.peer=="127.0.0.1"
server.main()
"""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-c", child, str(calls), str(ca), str(port), str(folder), str(design)],
        env={
            "PRODUCT_IMAGE_STATE_DIR": str(tmp_path),
            "ENABLE_REAL_GENERATION": "true",
            "ENABLE_TEAM_QUERY": "true",
            "ENABLE_TEAM_DOWNLOAD": "true",
            "TEAM_DOWNLOAD_HOSTS": "artifact.test",
        },
    )

    async def run():
        async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
            await session.initialize()
            result = await session.call_tool(
                "generate_form",
                {"photos": [str(photo)], "prompt": "keep shape", "preview_only": False},
            )
            assert (
                result.structured_content
                and result.structured_content["upstream_task_id"] == "form-id"
            )
        # Fresh process knows only the supplier ID, no database, registration or review.
        async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
            await session.initialize()

            async def get(task, **options):
                result = await session.call_tool(
                    "get_product_image_task", {"upstream_task_id": task, **options}
                )
                assert "private-marker" not in result.model_dump_json()
                assert result.structured_content
                return result, result.structured_content

            for task in (
                "pending",
                "running",
                "timeout",
                "mismatch",
                "failed",
                "untrusted",
            ):
                response, info = await get(task, download=True)
                assert info["state"] == {
                    "timeout": "unknown",
                    "mismatch": "unknown",
                    "untrusted": "succeeded",
                }.get(task, task)
                assert response.is_error == (task not in ("pending", "running"))
            _, info = await get("form-id")
            assert info["result_available"] and not tls["requests"]
            response, info = await get("form-id", download=True, output_dir=str(folder))
            assert not response.is_error, info
            path = Path(info["path"])
            assert path.parent == folder and path.read_bytes() == content
            assert info["sha256"] == hashlib.sha256(content).hexdigest()
            args = {
                "form_image": str(path),
                "artwork": [str(design)],
                "prompt": "包装设计",
                "model": "gpt-image-2.5-flare",
                "preview_only": False,
            }
            mock = await session.call_tool("generate_mock", args)
            assert (
                mock.structured_content
                and mock.structured_content["upstream_task_id"] == "mock-id"
            )
            response, info = await get("mock-id", download=True)
            assert "path" not in info
            block = next(
                p for p in response.content if isinstance(p, types.ImageContent)
            )
            assert (
                block.mime_type == "image/png"
                and base64.b64decode(block.data) == content
            )
            tls["status"] = b"500 Internal Server Error"
            response, info = await get("mock-id", download=True)
            assert (
                response.is_error
                and info["state"] == "succeeded"
                and info["code"] == "DOWNLOAD_FAILED"
            )
            assert path.read_bytes() == content
            assert list(tmp_path.rglob("*.sqlite")) == [legacy]
            assert legacy.read_bytes() == b"existing user state"

    asyncio.run(run())
    assert calls.read_text().splitlines() == ["POST"] + ["GET"] * 8 + [
        "POST",
        "GET",
        "GET",
    ]
    assert len(tls["requests"]) == 3
