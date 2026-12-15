"""Discover the standalone tools and exercise their free, local-only path."""

import asyncio
import sys
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from PIL import Image


def test_standalone_contract(tmp_path: Path):
    one = tmp_path / "商品.jpg"
    folder = tmp_path / "设计"
    folder.mkdir()
    two = folder / "label.png"
    Image.new("RGB", (8, 8), "red").save(one)
    Image.new("RGB", (8, 8), "blue").save(two)
    bad = tmp_path / "broken.png"
    bad.write_bytes(b"not png")

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "ecommerce_product_image_creator.server"],
            env={
                "PRODUCT_IMAGE_INPUT_ROOT": "NONEXISTENT",
                "PRODUCT_IMAGE_STATE_DIR": str(tmp_path / "missing"),
            },
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
            await client.initialize()
            schemas = {
                t.name: t.input_schema for t in (await client.list_tools()).tools
            }
            assert set(schemas) == {
                "generate_form",
                "generate_mock",
                "get_product_image_task",
            }
            for spec in schemas.values():
                assert all(prop["description"] for prop in spec["properties"].values())
            assert schemas["generate_form"]["required"] == ["photos", "prompt"]
            assert schemas["generate_form"]["properties"]["photos"]["maxItems"] == 6
            assert schemas["generate_mock"]["required"] == [
                "form_image",
                "artwork",
                "prompt",
            ]
            assert schemas["generate_mock"]["properties"]["artwork"]["maxItems"] == 2
            assert (
                schemas["generate_mock"]["properties"]["preview_only"]["default"]
                is True
            )
            form = {"photos": [str(one), str(two)], "prompt": "保留原形"}
            mock = {"form_image": str(one), "artwork": [str(two)], "prompt": "换标签"}
            for tool, args in [("generate_form", form), ("generate_mock", mock)]:
                result = await client.call_tool(tool, args)
                assert not result.is_error and result.structured_content
                info = result.structured_content
                assert info["sent_this_call"] is False and info["image_count"] == 2
                assert (
                    args["prompt"] in info["final_prompt"]
                    and "six-view" in info["final_prompt"]
                )
                disabled = await client.call_tool(tool, {**args, "preview_only": False})
                assert disabled.is_error and disabled.structured_content
                assert disabled.structured_content["code"] == "GENERATION_DISABLED"
            for photos in [
                [],
                [str(one)] * 7,
                ["private-marker.png"],
                ["https://private-marker.invalid/image.png"],
                [r"\\private-marker\test\image.jpg"],
                [str(bad)],
            ]:
                invalid = await client.call_tool(
                    "generate_form", {**form, "photos": photos}
                )
                assert (
                    invalid.is_error
                    and "private-marker" not in invalid.model_dump_json()
                )
            for change in [
                {"artwork": []},
                {"artwork": [str(two)] * 3},
                {"preview_only": "false"},
                {"model": "invalid"},
                {"prompt": " "},
            ]:
                assert (
                    await client.call_tool("generate_mock", {**mock, **change})
                ).is_error
            assert (
                await client.call_tool(
                    "get_product_image_task", {"upstream_task_id": "abc"}
                )
            ).is_error
            assert not (tmp_path / "missing").exists()
            assert not list(tmp_path.rglob("*.sqlite"))

    asyncio.run(run())
