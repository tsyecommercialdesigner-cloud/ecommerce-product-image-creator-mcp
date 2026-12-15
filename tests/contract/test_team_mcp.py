"""Paid boundary simulated in an independent MCP subprocess."""

import asyncio
import sys
from pathlib import Path

import pytest
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from PIL import Image


@pytest.mark.parametrize("case", ["accepted", "timeout", "missing", "retired"])
def test_one_explicit_generation(tmp_path: Path, case: str):
    photos = []
    for i in range(4):
        path = tmp_path / f"{i}.png"
        Image.new("RGB", (8, 8), (i, 40, 20)).save(path)
        photos.append(str(path))
    calls = tmp_path / "calls"
    code = """
import sys,sqlite3
from pathlib import Path
from ecommerce_product_image_creator import config,team_transport,server
def forbidden(*a,**kw): raise AssertionError("no SQLite")
sqlite3.connect=forbidden
def load():
    if sys.argv[2]=='missing': raise config.ConfigError('private-marker')
    return config.Config('fake-key')
config.load_config=load
class Connection:
    status=200
    def request(self,method,path,**kw):
        assert method=='POST' and path=='/v1/images/edits?async=true'
        assert kw['body'].count(b'name="image[]"')==4
        with Path(sys.argv[1]).open('ab') as f: f.write(b'1')
        if sys.argv[2]=='timeout': raise TimeoutError('private-marker')
    def getresponse(self):return self
    def read(self,n):return b'{"task_id":"original-id"}'
    def close(self): pass
team_transport._open_connection=lambda *a:Connection()
server.main()
"""

    async def run():
        env = {"ENABLE_REAL_GENERATION": "true"}
        if case == "retired":
            env["TEAM_MODE"] = "false"
        params = StdioServerParameters(
            command=sys.executable, args=["-c", code, str(calls), case], env=env
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
            await session.initialize()
            args = {"photos": photos, "prompt": "front"}
            preview = await session.call_tool("generate_form", args)
            assert not preview.is_error and not calls.exists()
            result = await session.call_tool(
                "generate_form", {**args, "preview_only": False}
            )
            assert "private-marker" not in result.model_dump_json()
            assert result.structured_content
            info = result.structured_content
            if case == "accepted":
                assert not result.is_error and info["upstream_task_id"] == "original-id"
                assert calls.read_bytes() == b"1"
            elif case == "timeout":
                assert result.is_error and info["state"] == "unknown"
                assert "sent_this_call" not in info and calls.read_bytes() == b"1"
            else:
                assert (
                    result.is_error
                    and info["sent_this_call"] is False
                    and not calls.exists()
                )

    asyncio.run(run())
