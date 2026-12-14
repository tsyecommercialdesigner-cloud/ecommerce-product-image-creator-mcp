# 电商商品六视角图片 MCP Server

通过本地 MCP Server 准备商品 Form 和 Mock 任务，使用 Sunburst 或 Flare 生成单张六视角组合图，并查询、保存结果。Form 以商品形态为基础；Mock 在已审核 Form 上结合包装设计素材。请使用有权上传的图片，并人工核对结构和图案。

负责人已验收两种模型的 Form 和 Mock 真实结果。该验证采用特定网关、单次输入组合和人工操作；不代表所有输入数量、网关或使用环境均已验证。Team 模式下真实生成默认关闭，启用后提交可能产生费用；超时或结果未知时不要重新生成。

当前发布版本为 [v0.1.0](https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp/releases/tag/v0.1.0)，对应提交 `994a45f5a8ff5d8cc421315492e42e4a55379750`。请按 [成员手册](MANUAL.md) 安装该固定版本；[Windows CI](https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp/actions/runs/43372471051) 和 [发布安装检查](https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp/actions/runs/43373460155) 分别记录其验证范围。

- 运行环境：Windows，Python 3.12.14，uv 0.12.9；依赖由 `uv.lock` 固定。
- 本地 stdio Host：Codex CLI、Claude Desktop、DeepSeek Harness Desktop（desktop Profile）；各自显示方式不同，见手册。
- 工具：`prepare_product_image`、`submit_product_image`、`get_product_image_task`、`get_product_image_file`、`review_form`、`confirm_mock_inputs`。
- Team 模式可记录成员的 Form 审核和 Mock 素材变更；实际 Host 联调和新入口的真实业务测试仍待验证。Strict 模式不启用这两个入口。

## 首次准备商品图（本地免费）

当前源码支持只用商品照片准备和生成 Form。将有权使用的三张照片放在 Server 的 `PRODUCT_IMAGE_INPUT_ROOT` 下的 `products` 目录，调用 `prepare_product_image`。只有一张照片时，保留对应的一项即可。

```json
{
  "stage": "form",
  "instructions": "保留瓶身轮廓和喷头结构",
  "prompt": "白底商品六视角组合图，标记 F/L/R/B/T/Q，保持各视角结构一致。",
  "references": [
    {"ref_id":"front","category":"form","path":"products/front-3q.png","mime":"image/png"},
    {"ref_id":"side","category":"form","path":"products/side.png","mime":"image/png"},
    {"ref_id":"back","category":"form","path":"products/back.png","mime":"image/png"}
  ]
}
```

首次省略 `task_id`。Form 需要 1–6 张形态图，可提前登记最多 2 张设计图，绘图时只发送形态图。准备成功后保存返回的任务 ID，确认费用后另行提交。Form 交付并审核接受后，才可用 1–2 张包装设计图准备 Mock，首次补交无需确认素材变更。

已发布的 v0.1.0 仍需在 Form 阶段一并登记设计图，并使用输入目录内的本机绝对路径。

需求及任务状态见 [功能规范](specs/001-product-image-generation/spec.md)、[任务](specs/001-product-image-generation/tasks.md) 和 [工具契约](specs/001-product-image-generation/contracts/mcp-tools.md)。现有任务复选框仍是正式状态依据；真实图片验收不等于所有历史 Host、安全或 CI 验收项均已完成。
