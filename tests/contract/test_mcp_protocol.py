import asyncio
import json
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import pytest
from mcp import types
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.shared.exceptions import MCPError


def test_stdio_sdk_initialization_discovery_and_errors(tmp_path: Path) -> None:
    async def run() -> None:
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-c",
                "from ecommerce_product_image_creator.server import server\ndef probe(fail: bool=False) -> str:\n if fail: raise ValueError('Probe failed')\n return 'phase2a-ok'\nserver.add_tool(probe,name='phase2a_probe')\nserver.run(transport='stdio')",
            ],
            env={"ZHENZHEN_GPTIMAGEGEN_API_KEY": "real-secret-test"},
        )
        error_path = tmp_path / "stderr.log"
        with error_path.open("w", encoding="utf-8") as errors:
            async with (
                stdio_client(params, errlog=errors) as (read, write),
                ClientSession(read, write) as session,
            ):
                info = await session.initialize()
                assert info.protocol_version
                assert info.server_info.version == version(
                    "ecommerce-product-image-creator-mcp"
                )
                tools = await session.list_tools()
                assert {tool.name for tool in tools.tools} == {
                    "phase2a_probe",
                    "generate_form",
                    "get_product_image_task",
                    "generate_mock",
                }
                good = await session.call_tool("phase2a_probe", {"fail": False})
                assert isinstance(good, types.CallToolResult)
                assert good.is_error is False
                bad = await session.call_tool("phase2a_probe", {"fail": True})
                assert isinstance(bad, types.CallToolResult)
                assert bad.is_error is True
                invalid = await session.call_tool(
                    "phase2a_probe", {"fail": "real-secret-test"}
                )
                assert isinstance(invalid, types.CallToolResult)
                assert invalid.is_error is True
                with pytest.raises(MCPError):
                    await session.send_request(
                        types.Request(method="invalid/method", params=None),
                        types.EmptyResult,
                    )
        logged = error_path.read_text(encoding="utf-8")
        assert "real-secret-test" not in logged
        assert "phase2a_probe" in logged
        assert "Probe failed" not in logged

    asyncio.run(run())


def test_stdio_raw_stdout_protocol_and_eof_shutdown(tmp_path: Path) -> None:
    """Capture the actual subprocess streams without an SDK parser hiding bytes."""
    init = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "offline-contract", "version": "1"},
        },
    }
    proc = subprocess.run(
        [sys.executable, "-m", "ecommerce_product_image_creator.server"],
        input=json.dumps(init) + "\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0
    frames = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert frames and all(item.get("jsonrpc") == "2.0" for item in frames)
    assert any(item.get("id") == 1 and "result" in item for item in frames)
    assert "Traceback" not in proc.stderr


def test_sdk_cancel_pending_probe_and_session_remains_usable(tmp_path: Path) -> None:
    """An isolated async replacement makes cancellation observable, not billable."""
    stopped = tmp_path / "cancel-observed.txt"
    child = r"""
import asyncio,sys
from pathlib import Path
from mcp.server.mcpserver import Context
from ecommerce_product_image_creator.server import server,main
async def slow_probe(ctx: Context) -> str:
    await ctx.report_progress(1, 2)
    try:
        await asyncio.Event().wait()
    finally:
        Path(sys.argv[1]).write_text('cancelled', encoding='utf-8')
server.add_tool(slow_probe, name='phase2a_probe')
main()
"""

    async def run() -> None:
        started = asyncio.Event()

        async def progress(
            progress: float, total: float | None, message: str | None
        ) -> None:
            del progress, total, message
            started.set()

        params = StdioServerParameters(
            command=sys.executable, args=["-c", child, str(stopped)]
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
            await client.initialize()
            pending = asyncio.create_task(
                client.call_tool("phase2a_probe", {}, progress_callback=progress)
            )
            await asyncio.wait_for(started.wait(), timeout=15)
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await pending

            async def await_stopped() -> None:
                while not stopped.exists():
                    await asyncio.sleep(0.02)

            await asyncio.wait_for(await_stopped(), timeout=15)
            assert stopped.read_text(encoding="utf-8") == "cancelled"
            assert len((await client.list_tools()).tools) == 4

    asyncio.run(run())


def test_stdio_unexpected_process_exit_is_observable() -> None:
    """Drive real stdio, then crash only the isolated protocol probe process."""
    child = r"""
import os
from ecommerce_product_image_creator.server import server,main
def crash_probe() -> str:
    os._exit(17)
server.add_tool(crash_probe, name='phase2a_probe')
main()
"""

    async def run() -> None:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            child,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        assert (
            proc.stdin is not None
            and proc.stdout is not None
            and proc.stderr is not None
        )
        try:
            init = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "isolated-crash", "version": "1"},
                },
            }
            proc.stdin.write((json.dumps(init) + "\n").encode())
            await proc.stdin.drain()
            reply = json.loads(await asyncio.wait_for(proc.stdout.readline(), 15))
            assert reply["id"] == 1 and "result" in reply
            proc.stdin.write(
                (
                    json.dumps(
                        {"jsonrpc": "2.0", "method": "notifications/initialized"}
                    )
                    + "\n"
                ).encode()
            )
            proc.stdin.write(
                (
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": 2,
                            "method": "tools/call",
                            "params": {"name": "phase2a_probe", "arguments": {}},
                        }
                    )
                    + "\n"
                ).encode()
            )
            await proc.stdin.drain()
            assert await asyncio.wait_for(proc.wait(), 15) == 17
            remaining = (await proc.stdout.read()).decode("utf-8")
            assert all(
                json.loads(line).get("jsonrpc") == "2.0"
                for line in remaining.splitlines()
                if line.strip()
            )
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()

    asyncio.run(run())


def test_unexpected_tool_failure_does_not_leak_exception_details(
    tmp_path: Path,
) -> None:
    child = r"""
from ecommerce_product_image_creator.server import server,main
def failing_probe() -> str:
    raise RuntimeError('isolated-exception-secret-marker')
server.add_tool(failing_probe, name='phase2a_probe')
main()
"""

    async def run() -> None:
        params = StdioServerParameters(command=sys.executable, args=["-c", child])
        log = tmp_path / "unexpected-stderr.txt"
        with log.open("w", encoding="utf-8") as errors:
            async with (
                stdio_client(params, errlog=errors) as (r, w),
                ClientSession(r, w) as client,
            ):
                await client.initialize()
                response = await client.call_tool("phase2a_probe", {})
                assert response.is_error is True
                assert (
                    "isolated-exception-secret-marker" not in response.model_dump_json()
                )
        assert "isolated-exception-secret-marker" not in log.read_text(encoding="utf-8")

    asyncio.run(run())
