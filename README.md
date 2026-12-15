# 电商商品六视角图片 MCP Server

用商品照片生成一张六视图形态图（Form），或用现成的 Form 原图和包装设计生成一张六视图效果图（Mock）。支持 Sunburst 和 Flare。

## 当前工作区 · 轻量 Team 版（未发布）

| 想做什么 | 工具 | 必填参数 |
| --- | --- | --- |
| 生成商品形态图 | `generate_form` | `photos`（1–6 张商品照片的绝对路径数组）、`prompt` |
| 生成包装效果图 | `generate_mock` | `form_image`（一张 Form 原图绝对路径）、`artwork`（1–2 张设计图的绝对路径数组）、`prompt` |
| 查状态或取原图 | `get_product_image_task` | `upstream_task_id`（网关回执） |

任意本机目录的 PNG/JPEG 都可以按绝对路径传入，无需搬运到项目目录。Mock 可单独使用，不要求审核记录。两个生成工具默认只在本地检查参数和素材。核对上传权限和费用后，显式传 `preview_only=false` 即可发起一次生成。无需预先建任务。

Agent 保存上游 ID、图片和项目历史。**重复提交可能重复收费**。有回执时查原任务，结果不明时先核账。查询只查一次，传 `download=true` 可取原图，另传 `output_dir` 可保存到指定目录。详见[成员手册](MANUAL.md)和[工具契约](specs/001-product-image-generation/contracts/mcp-tools.md)。

## 已发布版本 v0.2.0

下列验收记录仅适用于旧版。安装 v0.2.0 的成员请使用[对应版本的手册](https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp/blob/v0.2.0/MANUAL.md)。旧版任务库和图片请原地保留，新接口不读取该数据库。

当前发布版本为 [v0.2.0](https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp/releases/tag/v0.2.0)，对应提交 `3680d29b60f0af21146173f8e8c4e8c42c2ccbe5`。

[Windows 发布候选验收](https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp/actions/runs/49209755780)通过 1107 项免费测试。[主分支 CI](https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp/actions/runs/49210566122) 确认合并后的文件树与候选一致，复用了验收结果。[发布 CD](https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp/actions/runs/49210705748) 从标签验证了锁定运行依赖安装和 MCP 工具发现。本次发布未重新执行真实供应商或 Host 验收。

- 运行环境：Windows，Python 3.12.14，uv 0.12.9；依赖由 `uv.lock` 固定。
- 本地 stdio Host：Codex CLI、Claude Desktop、DeepSeek Harness Desktop（desktop Profile）；各自显示方式不同，见手册。
