"""Stateless Team image tools. The calling Agent owns history, review and retries."""

import base64
import json
import os
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote
from uuid import uuid4

from mcp import types
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from pydantic import Field, ValidationError

from . import config, download_safety, provider, team_transport
from .image_files import FileSafetyError, ResourceBudget, read_reference

Preview = Annotated[
    bool,
    Field(
        strict=True,
        description="默认 true 只做免费本地校验并展示最终提示词，不上传、不保存。false 提交一次可能收费的请求，须先确认。",
    ),
]
Prompt = Annotated[
    str,
    Field(
        min_length=1,
        description="本阶段的绘图要求，可用中文。说明需保留的形态、材质、图案和文字。服务自动附加单张六视图布局。Mock 可用新说明。",
    ),
]
Model = Annotated[
    Literal["gpt-image-2.5-sunburst", "gpt-image-2.5-flare"],
    Field(description="仅选一个网关模型，默认 Sunburst。不会自动切换或重试。"),
]
SUNBURST: Literal["gpt-image-2.5-sunburst"] = "gpt-image-2.5-sunburst"
LAYOUT = (
    "Output ONE six-view composite of the same product. Label the top left of each view: "
    "F front, L left, R right, B rear, T top, Q upper-right 45-degree orthographic. "
    "Keep structure, proportions and materials consistent across all six views."
)


def _error(code: str, message: str, **fields: Any) -> types.CallToolResult:
    return types.CallToolResult(
        is_error=True,
        structured_content={"code": code, "message": message, **fields},
        content=[types.TextContent(type="text", text=f"{code}: {message}")],
    )


class _Server(MCPServer):
    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        context: Context[Any, Any] | None = None,
    ) -> types.CallToolResult | types.InputRequiredResult:
        try:
            return await super().call_tool(name, arguments, context)
        except ToolError as error:
            if isinstance(error.__cause__, ValidationError):
                fields = sorted(
                    {str(e["loc"][0]) for e in error.__cause__.errors() if e["loc"]}
                )
                return _error(
                    "INVALID_ARGUMENTS",
                    f"请检查 {', '.join(fields)} 的类型、取值和数量。未发出请求。",
                    sent_this_call=False,
                )
            if isinstance(error, UnexpectedToolError):
                raise UnexpectedToolError(
                    "Tool failed. Outcome unknown; check the original receipt. Do not resubmit."
                ) from None
            raise


server = _Server(
    "ecommerce-product-image-creator",
    version=version("ecommerce-product-image-creator-mcp"),
)


def _budget() -> ResourceBudget:
    try:
        return ResourceBudget(
            int(os.getenv("PRODUCT_IMAGE_MAX_INPUT_BYTES", "10000000")),
            int(os.getenv("PRODUCT_IMAGE_MAX_PIXELS", "10000000")),
            int(os.getenv("PRODUCT_IMAGE_MAX_DECODED_BYTES", "50000000")),
        )
    except ValueError:
        raise ToolError("请检查图片字节、像素和解码预算，均须为正整数。") from None


def _local_path(raw: str) -> Path:
    path = Path(raw)
    if (
        not path.is_absolute()
        or path.drive.startswith("\\")
        or ".." in path.parts
        or ":" in raw[len(path.drive) :]
        or "\x00" in raw
        or any(Path(part).is_reserved() for part in path.parts[1:])
    ):
        raise ToolError(
            "请用本机绝对路径，例如 D:/photos/item.png。不能使用网址、设备路径或网络共享。"
        )
    return path


def _image_request(
    stage: str, images: list[str], prompt: Prompt, model: Model
) -> provider.ImageRequest:
    if not prompt.strip():
        raise ToolError("prompt 必须包含本次绘图要求。")
    budget = _budget()
    parts = []
    for index, raw in enumerate(images):
        field = (
            f"photos[{index}]"
            if stage == "form"
            else ("form_image" if index == 0 else f"artwork[{index - 1}]")
        )
        try:
            path = _local_path(raw)
        except ToolError as error:
            raise ToolError(f"{field} {error}") from None
        mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}.get(
            path.suffix.lower()
        )
        if not mime:
            raise ToolError(f"{field} 请使用 .png、.jpg 或 .jpeg 文件。")
        try:
            item = read_reference(path, mime, budget)
        except FileSafetyError as error:
            raise ToolError(
                f"{field} 请检查文件、读取权限和实际格式。{error}"
            ) from None
        parts.append(item)
    layout = LAYOUT
    if stage == "mock":
        layout += " Preserve the first image's geometry and layout. Apply the remaining designs consistently."
    return provider.ImageRequest(
        stage, model, prompt.strip() + "\n" + layout, tuple(parts)
    )


def _check_remote() -> None:
    if not config.remote_mode_allowed():
        raise ToolError(
            "Strict 模式已移除。请管理员核对费用及开关后删除旧 TEAM_MODE=false 或无效值，再重启。未发出请求。"
        )
    if os.getenv("TEAM_GATEWAY_URL", provider.ENDPOINT) != provider.ENDPOINT:
        raise ToolError(
            "TEAM_GATEWAY_URL 与支持的网关不符，请核对或移除此配置。未发出请求。"
        )


_GENERATE = (
    " 只读已获准使用的本机 PNG/JPEG 绝对路径，允许跨目录。"
    "preview_only=true 仅免费预检，实际生成会重新读取文件。"
    "preview_only=false 将素材与提示词上传一次，可能收费。返回 state=accepted 和 upstream_task_id，费用 cost 可能未知，accepted 不代表出图。"
    "Agent 保存回执，用 get_product_image_task 查询。每次调用都是新请求，结果不明勿重发。"
)


@server.tool(
    description="生成单张商品形态六视图（F/L/R/B/T/Q），无需包装设计。" + _GENERATE
)
def generate_form(
    photos: Annotated[
        list[str],
        Field(
            min_length=1,
            max_length=6,
            description="同一商品的 1–6 张照片，主参考图优先。只传本机绝对路径，不传 URL 或 Base64。",
            examples=[["D:/photos/front.jpg", "E:/素材/side.png"]],
        ),
    ],
    prompt: Prompt,
    preview_only: Preview = True,
    model: Model = SUNBURST,
) -> types.CallToolResult:
    return _generate("form", photos, prompt, model, preview_only)


@server.tool(
    description="生成单张包装 Mock 六视图。直接传 Form 原图和设计图，无需审核记录。保持商品结构和六格布局，背标小字需人工校对。"
    + _GENERATE
)
def generate_mock(
    form_image: Annotated[
        str,
        Field(
            description="Form 六视图原件的本机绝对路径，无需审核或任务记录。不要传任务号或商品单张照片。",
            examples=["D:/results/form.png"],
        ),
    ],
    artwork: Annotated[
        list[str],
        Field(
            min_length=1,
            max_length=2,
            description="1–2 张有权使用的包装或品牌设计图绝对路径，按顺序应用。不要重复传 Form。",
            examples=[["E:/设计/label.png"]],
        ),
    ],
    prompt: Prompt,
    preview_only: Preview = True,
    model: Model = SUNBURST,
) -> types.CallToolResult:
    return _generate("mock", [form_image, *artwork], prompt, model, preview_only)


def _generate(
    stage: str, images: list[str], prompt: str, model: Model, preview_only: bool
) -> types.CallToolResult:
    try:
        request = _image_request(stage, images, prompt, model)
        if preview_only:
            return _result(
                {
                    "state": "preview",
                    "stage": stage,
                    "model": model,
                    "final_prompt": request.prompt,
                    "image_count": len(images),
                    "sent_this_call": False,
                    "generation_enabled": config.generation_enabled(),
                    "cost": "unknown",
                    "note": "预检未收费。确认素材、提示词和费用风险后，原参数仅将 preview_only 改为 false 提交一次。",
                }
            )
        _check_remote()
        if not config.generation_enabled():
            return _error(
                "GENERATION_DISABLED",
                "请管理员核对 ENABLE_REAL_GENERATION 并重启 Host。未发送。",
                sent_this_call=False,
            )
        result = team_transport.submit_once(request)
    except ToolError as error:
        return _error("INVALID_REQUEST", str(error), sent_this_call=False)
    except config.ConfigError:
        return _error(
            "CREDENTIAL_UNAVAILABLE",
            "请检查安装目录 .env 的密钥配置，勿在对话中粘贴密钥。未发送。",
            sent_this_call=False,
        )
    except provider.ProviderError:
        return _error(
            "INVALID_IMAGE_REQUEST",
            "请检查图片格式、模型和张数。未发送。",
            sent_this_call=False,
        )
    if not result.task_id:
        return _error(
            "SUBMISSION_UNKNOWN",
            "未取得确定回执，可能已经收费。请核对网关记录，不要自动重发。",
            state="unknown",
            cost="unknown",
        )
    return _result(
        {
            "state": result.state,
            "upstream_task_id": result.task_id,
            "stage": stage,
            "model": model,
            "cost": "unknown",
        }
    )


def _result(info: dict[str, Any]) -> types.CallToolResult:
    return types.CallToolResult(
        structured_content=info,
        content=[
            types.TextContent(type="text", text=json.dumps(info, ensure_ascii=False))
        ],
    )


@server.tool(
    description="联网操作。凭生成工具返回的上游 ID 查一次原任务，返回 state（pending/running/succeeded/failed/unknown）、cost 和 result_available。成功且 download=true 时再取一次原图，返回 MCP ImageContent 和本地校验摘要。无后台轮询，不会生成。Agent 自行保存回执与图片，已保存请直接使用本地文件。"
)
def get_product_image_task(
    upstream_task_id: Annotated[
        str,
        Field(
            pattern=r"^[A-Za-z0-9_-]{1,128}$",
            description="generate_form 或 generate_mock 返回的网关 upstream_task_id，重启后仍可用。不能传本地任务号、URL 或文件路径。",
        ),
    ],
    download: Annotated[
        bool,
        Field(
            strict=True,
            description="默认 false 只查状态。true 时若成功且只有一张结果图，下载并返回原图。查询和下载费用以网关为准。",
        ),
    ] = False,
    output_dir: Annotated[
        str | None,
        Field(
            description="可选，仅 download=true 时传入。已有的本机输出目录绝对路径。自动生成新文件名，不覆盖原件。省略只返回图片内容，不写盘。"
        ),
    ] = None,
) -> types.CallToolResult:
    _check_remote()
    if os.getenv("ENABLE_TEAM_QUERY", "").lower() != "true":
        raise ToolError("ENABLE_TEAM_QUERY 未开启，未查询。")
    if download and os.getenv("ENABLE_TEAM_DOWNLOAD", "").lower() != "true":
        raise ToolError("ENABLE_TEAM_DOWNLOAD 未开启，未查询或下载。")
    folder = _local_path(output_dir) if output_dir is not None else None
    if folder is not None and (
        not download
        or any(
            p.is_symlink() or p.is_junction()
            for p in (*reversed(folder.parents), folder)
        )
        or not folder.is_dir()
    ):
        raise ToolError("请先创建本机输出目录并指定 download=true，或省略 output_dir。")
    try:
        raw = team_transport.query_once(upstream_task_id)
        result = provider.parse_query(200, json.loads(raw), upstream_task_id)
    except config.ConfigError:
        raise ToolError("请检查安装目录 .env 的密钥配置，勿发送密钥。") from None
    except (ValueError, RecursionError):
        result = provider.transport_unknown()
    info: dict[str, Any] = {
        "upstream_task_id": upstream_task_id,
        "state": result.state,
        "cost": result.cost if result.cost is not None else "unknown",
        "result_available": result.result_available,
    }
    if result.state in {"unknown", "failed"}:
        return _error(
            "QUERY_UNKNOWN" if result.state == "unknown" else "GENERATION_FAILED",
            "请凭原任务 ID 核对网关记录，勿自动重发生成。",
            **info,
        )
    if not download or result.state != "succeeded":
        return _result(info)
    if not result.result_available:
        return _error(
            "RESULT_UNAVAILABLE",
            "原任务已成功，但没有唯一可下载结果。请核对网关，勿重生成。",
            **info,
        )
    budget = _budget()
    limits = download_safety.DownloadLimits(
        budget.max_file_bytes, min(65536, budget.max_file_bytes), 5, 5, 30, 16384, 5, 32
    )
    try:
        data, mime, digest = download_safety.fetch_image(
            result.image_urls[0], limits, budget
        )
    except (OSError, ValueError):
        return _error(
            "DOWNLOAD_FAILED",
            "原任务已成功。请核对 TEAM_DOWNLOAD_HOSTS、网络及图片预算。不要重新生成。",
            **info,
        )
    info.update(mime=mime, sha256=digest, size_bytes=len(data))
    path = None
    if folder is not None:
        path = folder / (uuid4().hex + (".png" if mime == "image/png" else ".jpg"))
        try:
            with path.open("xb") as output:
                output.write(data)
            info["path"] = str(path)
        except OSError:
            info["save_error"] = (
                "原图已下载但写入失败，请从返回的图片保存并检查目录权限及磁盘空间。"
            )
    reply = _result(info)
    reply.content.append(
        types.ImageContent(
            type="image", mime_type=mime, data=base64.b64encode(data).decode("ascii")
        )
    )
    if path is not None and "path" in info:
        reply.content.append(
            types.TextContent(
                type="text", text=f"![商品图]({quote(path.as_posix(), safe='/:')})"
            )
        )
    if "save_error" in info:
        reply.is_error = True
    return reply


def main() -> None:
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
