# 电商商品六视角图片 MCP 成员手册

**当前工作区为轻量 Team 开发版，尚未发布。** 已安装 [v0.2.0](https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp/releases/tag/v0.2.0) 的成员请使用[对应版本手册](https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp/blob/v0.2.0/MANUAL.md)。旧版提交为 `3680d29b60f0af21146173f8e8c4e8c42c2ccbe5`，不含以下三个新接口。

已获得新版源码的成员按第 1–4 节配置。已连接后直接看第 8 节。第 3 节只检查本地协议，完全不需要密钥。

## 1. 环境准备

本手册面向 Windows 本地用户。只连接受信任的 Agent。服务以 Host 的账号读取指定图片，能访问该账号可读的各个本机目录。生成前核对图片使用权、路径、提示词和收费风险。

| 项目 | 使用条件 |
| --- | --- |
| 系统和终端 | Windows，PowerShell 7。以下命令使用普通用户权限，除非另有说明可从任意工作目录运行 |
| 安装工具 | Git、uv 0.12.9 已加入 PATH。由 uv 读取 `.python-version` 安装 Python 3.12.14，无需预装系统 Python |
| 网络 | 首次安装需能读取 GitHub 仓库、uv 的 Python 发行包和 Python 包源。离线自检不访问供应商。真实提交、查询和下载另需获准的 HTTPS 出口 |
| 本地运行 | 发行包 `ecommerce-product-image-creator-mcp`，Python 模块 `ecommerce_product_image_creator.server`。MCP Python SDK 2.3.0，本地 stdio 自检协商到协议 `2025-11-25` |
| 客户端 | 任选第 4 节的一款 Host。运行账号需能启动 uv、读取安装和素材目录、按需写入自选输出目录，不需要开放监听端口 |

先在 PowerShell 中检查工具，三项应分别显示 PowerShell 7、Git 和 uv 的版本。命令找不到时先安装对应工具并重开终端。

```powershell
$PSVersionTable.PSVersion
git --version
uv --version
```

## 2. 项目安装与初始化

### 2.1 安装与初始化

正式安装请按对应 GitHub Release 的标签、提交及随附手册操作。开发版仅供已取得本轮源码的成员验证，不要用旧版标签安装新工具。以下假设已将新版源码独立放在 `D:\MCP\ecommerce-product-image-creator-mcp`。保留原安装、密钥、图片和数据库。如果目录不同，请同步更换以下命令和 Host 的项目路径。

```powershell
$ErrorActionPreference = 'Stop'
$ProjectDir = 'D:\MCP\ecommerce-product-image-creator-mcp'
Set-Location -LiteralPath $ProjectDir
if (!(Test-Path -LiteralPath 'uv.lock')) { throw '请检查项目目录' }
uv python install
if ($LASTEXITCODE -ne 0) { throw 'Python 安装失败' }
uv sync --locked --no-dev
if ($LASTEXITCODE -ne 0) { throw '锁定依赖安装失败' }
uv run --no-sync python -c "import sys; sys.exit(sys.version_info[:3] != (3,12,14))"
if ($LASTEXITCODE -ne 0) { throw 'Python 版本不符' }
```

成功后应存在 `.venv\Scripts\python.exe`。无需创建输入目录或状态目录。安装失败请停止并查看第 10 节。

### 设置密钥

在 PowerShell 中复制运行以下命令。首次运行时会从空模板 `.env.example` 创建 `.env`，已有文件会直接用记事本打开，不会被覆盖。命令不会在终端输出密钥。若安装位置不同，请先修改 `$ProjectDir`。

```powershell
$ProjectDir = 'D:\MCP\ecommerce-product-image-creator-mcp'
$EnvPath = Join-Path $ProjectDir '.env'
if (-not (Test-Path -LiteralPath $EnvPath)) {
  [IO.File]::Copy((Join-Path $ProjectDir '.env.example'), $EnvPath, $false)
}
notepad.exe $EnvPath
```

在记事本中填写网关 API 密钥，以 UTF-8 保存。已有同名字段时只更新等号右侧的值，保留其他配置。

```dotenv
ZHENZHEN_GPTIMAGEGEN_API_KEY=在本机填写真实密钥
```

密钥依次从项目根目录的 `.env`、进程环境、Windows 当前用户环境读取。只有文件或字段缺失时才回退，空值、重复字段或格式错误会导致读取失败。若使用环境变量，请从 `.env` 删除整行密钥配置。

仅允许运行服务的用户和必要的管理员读写 `.env`。请勿将真实密钥写入模板、Host 配置、聊天、日志或 Git。

密钥不能包含空白或控制字符。解析器将未加引号的 `#` 视为注释起点；包含该字符时用成对引号包住整个值。仅在项目根目录填写后端密钥，Host 自身登录另行处理。配置后在文件属性的「安全」选项卡核对访问账号，完全退出并重新打开 Host。这里只检查权限时可运行：

```powershell
icacls.exe 'D:\MCP\ecommerce-product-image-creator-mcp\.env'
```

输出应为文件权限，不包含密钥值。若无关用户也可读取，先请管理员收紧权限。只做本地准备时可以跳过创建 `.env`，不要留下空密钥。

### 真实请求开关与费用

第 4 节的三个 Host 示例默认关闭生成、查询和下载。实际使用时由管理员按下表将所需开关设为 `true`，配置密钥并重启 Host。服务未设置这些开关时，三者默认关闭。仅启用 Team 模式，移除旧配置的 `PRODUCT_IMAGE_INPUT_ROOT` 和 `PRODUCT_IMAGE_STATE_DIR`，无需设置 `TEAM_MODE`。旧配置如含 `TEAM_MODE=false`，服务拒绝联网，请先核对真实请求权限再移除此项。

| 操作 | 所需开关 | 可能发生的请求 |
| --- | --- | --- |
| 免费预检 | 无 | 只读本地图片，不调用网关 |
| 生成 | `ENABLE_REAL_GENERATION=true` | 每次指定 `preview_only=false` 最多一次生成 POST，可能收费 |
| 查进度 | `ENABLE_TEAM_QUERY=true` | 一次状态 GET，可单独启用 |
| 查进度并取图 | 查询开关及 `ENABLE_TEAM_DOWNLOAD=true` | 原任务成功后最多再下载一次，域名须在 `TEAM_DOWNLOAD_HOSTS` 中 |

网关固定为 `https://ai.t8star.org/v1/images/edits?async=true`，分组 `reverse`。不要将用户提供的网址设为网关或下载来源。下载域名可由管理员用逗号分隔。Host 自动放行也可能产生费用，实际账单以服务提供方为准。

## 3. 本地可用性测试

安装后、配置 Host 前，在 PowerShell 7 整段运行。脚本只检查依赖、初始化本地子进程并列出工具，不提交任务。不要单独复制 Python 部分到对话窗口。

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'D:\MCP\ecommerce-product-image-creator-mcp'
uv sync --locked --no-dev --check
if ($LASTEXITCODE -ne 0) { throw '依赖不匹配，请先检查安装' }
@'
import asyncio, sys
from importlib.metadata import version
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

async def check():
    expected = {"generate_form", "generate_mock", "get_product_image_task"}
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "ecommerce_product_image_creator.server"],
        env={k: "false" for k in ("ENABLE_REAL_GENERATION", "ENABLE_TEAM_QUERY",
                                  "ENABLE_TEAM_DOWNLOAD")})
    async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
        hello = await client.initialize()
        print("SDK", version("mcp"), "protocol", hello.protocol_version)
        names = {t.name for t in (await client.list_tools()).tools}
        print(sorted(names))
        if names != expected or version("mcp") != "2.3.0":
            raise RuntimeError("Unexpected tools or SDK")
        print("PASS")

asyncio.run(asyncio.wait_for(check(), timeout=30))
'@ | uv run --no-sync python -
if ($LASTEXITCODE -ne 0) { throw 'MCP 本地检查失败' }
```

预期 uv 检查退出码为 0，打印 `SDK 2.3.0 protocol 2025-11-25`、第 7 节的三个工具名及 `PASS`。Python 检查超时为 30 秒，失败返回非零并抛出错误。此时不要打开真实请求，先看第 10 节。通过只证明本地协议与工具发现正常，不能验证 Host 的权限、密钥余额或网关可用性。

## 4. Host 本地 stdio 配置

> **以下示例默认关闭真实请求。** 复制配置和启动服务不会自动生成图片。请先完成第 2 节的密钥配置，并确认可接受 Host 调用生成工具产生的费用。只想免费检查安装时，运行第 3 节即可。

只选当前使用的 Host。先备份自己的配置，将目标服务合并到对应作用域，保留其他服务和认证信息。同名服务只更新一次。保存后完全退出并重启 Host，在新会话启用该服务，核对三个工具，再按第 8 节只做免费预检。Host 找不到 uv 时，用 `(Get-Command uv.exe).Source` 获取绝对路径，替换 command，JSON 中使用正斜杠。开关与预算在环境变量中均写为字符串。

### Codex CLI

将以下内容合并进现有 `config.toml`（同名表存在时先核对）：

```toml
[mcp_servers.ecommerce-product-image-creator]
command = 'uv'
args = ['--directory', 'D:/MCP/ecommerce-product-image-creator-mcp', 'run', '--no-sync', 'python', '-m', 'ecommerce_product_image_creator.server']

[mcp_servers.ecommerce-product-image-creator.env]
PRODUCT_IMAGE_MAX_INPUT_BYTES = '10000000'
PRODUCT_IMAGE_MAX_PIXELS = '10000000'
PRODUCT_IMAGE_MAX_DECODED_BYTES = '50000000'
ENABLE_REAL_GENERATION = 'false'
ENABLE_TEAM_QUERY = 'false'
ENABLE_TEAM_DOWNLOAD = 'false'
TEAM_GATEWAY_URL = 'https://ai.t8star.org/v1/images/edits?async=true'
TEAM_DOWNLOAD_HOSTS = 'files.anyroutes.cn'
```

也可以通过 **Codex CLI 注册**。与手工 TOML 二选一，仅在当前用户没有同名条目时执行。以下按本机 CLI 0.173.0 的帮助核对，先检查 `codex mcp list`，不要覆盖已有服务。PowerShell 7 使用单引号保留参数字面值，不需要设置密钥变量。

```powershell
codex mcp add ecommerce-product-image-creator `
  --env 'PRODUCT_IMAGE_MAX_INPUT_BYTES=10000000' `
  --env 'PRODUCT_IMAGE_MAX_PIXELS=10000000' `
  --env 'PRODUCT_IMAGE_MAX_DECODED_BYTES=50000000' `
  --env 'ENABLE_REAL_GENERATION=false' `
  --env 'ENABLE_TEAM_QUERY=false' `
  --env 'ENABLE_TEAM_DOWNLOAD=false' `
  --env 'TEAM_GATEWAY_URL=https://ai.t8star.org/v1/images/edits?async=true' `
  --env 'TEAM_DOWNLOAD_HOSTS=files.anyroutes.cn' `
  -- uv --directory 'D:/MCP/ecommerce-product-image-creator-mcp' run --no-sync python -m ecommerce_product_image_creator.server
if ($LASTEXITCODE -ne 0) { throw '注册失败，检查 CLI 版本和同名配置' }
codex mcp get ecommerce-product-image-creator
if ($LASTEXITCODE -ne 0) { throw '未找到服务' }
```

应显示 stdio、uv 及对应启动参数。重新打开 Codex，在 `/mcp` 检查工具是否可用。注册成功不保证能连接。Windows 本机路径和可执行文件是本手册前提，未验证 Bash、Zsh 或 WSL 的路径转换与进程环境，不提供这些 Shell 的注册命令。

### Claude Desktop

适用于使用 `mcpServers` 的 Claude Desktop 本地配置（历史实测 Claude-3p）。在开发者设置中编辑本地 MCP 配置。以下展示完整结构；若已有 `mcpServers`，仅合并它里面的服务项，避免嵌套两层。

```json
{
  "mcpServers": {
    "ecommerce-product-image-creator": {
      "command": "uv",
      "args": [
        "--directory",
        "D:/MCP/ecommerce-product-image-creator-mcp",
        "run",
        "--no-sync",
        "python",
        "-m",
        "ecommerce_product_image_creator.server"
      ],
      "env": {
        "PRODUCT_IMAGE_MAX_INPUT_BYTES": "10000000",
        "PRODUCT_IMAGE_MAX_PIXELS": "10000000",
        "PRODUCT_IMAGE_MAX_DECODED_BYTES": "50000000",
        "ENABLE_REAL_GENERATION": "false",
        "ENABLE_TEAM_QUERY": "false",
        "ENABLE_TEAM_DOWNLOAD": "false",
        "TEAM_GATEWAY_URL": "https://ai.t8star.org/v1/images/edits?async=true",
        "TEAM_DOWNLOAD_HOSTS": "files.anyroutes.cn"
      }
    }
  }
}
```

保存重启后，在开发者设置确认服务显示 Running，再在会话连接器中启用。Claude Code CLI 不在本项目验收范围，不套用 Desktop 配置。

### DeepSeek Harness Desktop

将以下条目合并到 desktop Profile 的 `cordis.patch.yml` 顶层数组，不覆盖其他 Profile 或现有 `insert` 条目：

```yaml
- insert:
    - id: mcp-ecommerce-product-image-creator
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: ecommerce-product-image-creator
        transport: stdio
        command: uv
        args:
          - '--directory'
          - 'D:/MCP/ecommerce-product-image-creator-mcp'
          - 'run'
          - '--no-sync'
          - 'python'
          - '-m'
          - 'ecommerce_product_image_creator.server'
        env:
          PRODUCT_IMAGE_MAX_INPUT_BYTES: '10000000'
          PRODUCT_IMAGE_MAX_PIXELS: '10000000'
          PRODUCT_IMAGE_MAX_DECODED_BYTES: '50000000'
          ENABLE_REAL_GENERATION: 'false'
          ENABLE_TEAM_QUERY: 'false'
          ENABLE_TEAM_DOWNLOAD: 'false'
          TEAM_GATEWAY_URL: 'https://ai.t8star.org/v1/images/edits?async=true'
          TEAM_DOWNLOAD_HOSTS: 'files.anyroutes.cn'
        toolCallTimeoutMs: 630000
        failOnStartupError: true
```

仅使用 Desktop 的 `desktop` Profile。确认已安装的 `@deepseek-ai/dsh-mcp-client` 支持以上字段；没有独立验证的插件版本号。若文件缺失先由 App 初始化。仅有 `[]` 时用上述完整补丁替换空列表；已有其他补丁时在同一顶层列表追加，已有同一实例时就地合并，保留注释、插件与其他标签。保存并重启 App，在 MCP 管理页确认服务已连接，并在新会话中启用。原生 `web`、Multica 的 `multica` 属于其他环境，未验证，不向其复制配置。

**适用范围**：本项目不附通用 `.mcp.json.example`，这三个入口不要求另建该文件。仅在客户端明确使用相同 `mcpServers` 格式时才可参考上面的 JSON。两款 Desktop 使用各自的配置界面，无需 CLI 注册。以下是开发环境的历史观察，未在三款 Host 上逐一复验正式版安装路径及全部三个工具。

| Host 与历史版本 | 发现、调用与确认 | 图片呈现 |
| --- | --- | --- |
| Codex CLI 0.163.0 | Prepare、Get 成功，未授权 Submit 被拒。观察到 Allow、Cancel 和会话放行 | 本次所用终端未显示内嵌图，使用原图路径 |
| Claude Desktop 4.23118.1.0 | 同样走通准备、查询和拒绝路径。观察到探针单次允许、查询 Deny，会话放行未证实 | 工具结果可见预览；原图保存后可用文件卡片和侧边查看器 |
| DSH Desktop 0.2.1-rc.5 | 同样发现并调用，完全权限下直接执行，调整权限后查询也未弹框，未证实逐次确认 | 观察到回复正文显示本地 Markdown 图片 |

上述记录来自旧版，未复验新版 Host 界面。Server 返回图片、模型看懂图片、界面显示图片是三个不同结果。Host 能否读取本机文件取决于工作区权限。

## 5. 启动、备份与版本切换

### 日常启动与排障

Host 会启动子进程，无需另开常驻服务。若要检查入口，在 PowerShell 中运行：

```powershell
uv --directory 'D:/MCP/ecommerce-product-image-creator-mcp' run --no-sync python -m ecommerce_product_image_creator.server
```

等待标准输入是正常现象，按 Ctrl+C 结束这次手动检查。此命令未注入 Host 的业务环境变量，只用于检查能否启动。stdio 的标准输出只传协议，排查时看标准错误和 Host 日志；连接检查用第 3 节。切勿把日志重定向进协议流。

### 更新前备份

先结束处理中的任务、保存上游任务 ID 和当前提交，关闭所有使用这个目录的 Host。备份各自的私有配置。以下命令适用于第 2 节默认布局；项目目录外的图片、Agent 回执和旧版自定义数据目录请另行备份。备份含明文秘密和商品数据，只在已限制访问的本机目录执行。

```powershell
$ErrorActionPreference = 'Stop'
$ProjectDir = 'D:\MCP\ecommerce-product-image-creator-mcp'
$Backup = Join-Path 'D:\MCP' ('creator-backup-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $Backup | Out-Null
$Old = git -C $ProjectDir rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw '无法确定旧版本' }
Set-Content -LiteralPath (Join-Path $Backup 'commit.txt') -Value $Old
foreach ($Name in 'runtime-data', '.env') {
  $Source = Join-Path $ProjectDir $Name
  if (!(Test-Path -LiteralPath $Source)) { continue }
  Copy-Item -LiteralPath $Source -Destination $Backup -Recurse -Force
}
Write-Output $Backup
```

核对备份中的版本、私有配置和已有的旧版运行数据。若缺文件、存在目录链接或备份权限过宽，先停止并联系管理员。

### 更新及回滚

正式版本只按目标 Release 公布的标签和完整提交安装到独立目录。保留旧安装，先按目标手册完成安装和本地自检，再切换 Host 的启动目录并重启。核对工具名称和免费预检后再使用生成。升级失败时先停服务，恢复备份的 Host 配置和原启动目录，按原版本手册检查。不要让旧程序覆盖新图片。

## 6. 文件与数据位置

| 位置 | 用途 |
| --- | --- |
| 项目根 `.env` | 私有密钥，更新时保留 |
| 项目根 `.venv` | uv 锁定运行依赖 |
| 任意本机素材目录 | 传绝对路径，保留原件，不能传网址、设备路径、网络共享或目录链接 |
| Agent 的项目记录 | 保存模型、素材、提示词、上游任务 ID 和成图位置。服务不做共享去重，不记录审核或任务历史 |
| 自选 `output_dir` | 已存在且可写的本机目录。服务用随机新文件名保存原图，不覆盖既有文件 |

旧版 `runtime-data` 和 `tasks.sqlite` 请原地保留。新版不读写旧库。旧版的本地任务号不能用来查网关，需用原上游 ID。已有 Form 图片可直接用于 Mock。

## 7. MCP 工具与资源清单

仅提供以下三个工具，无需 MCP 资源、签名、操作 ID 或审核记录。所有路径都是运行服务的电脑上的完整路径。JSON 示例使用正斜杠。

| 工具 | 必填参数 | 可选参数 |
| --- | --- | --- |
| `generate_form` | `photos: string[]` 同一商品的 1–6 张照片，主图在前。另传 `prompt: string` | `model`、`preview_only` |
| `generate_mock` | `form_image: string` 一张 Form 原图，`artwork: string[]` 1–2 张包装或品牌设计图，`prompt: string` | `model`、`preview_only` |
| `get_product_image_task` | `upstream_task_id: string` 网关回执 ID | `download: boolean` 默认 false，`output_dir: string` 仅下载时可用 |

`prompt` 是本次完整业务要求，不能只含空格。服务会附加单张 F/L/R/B/T/Q 六视图布局。模型可选 `gpt-image-2.5-sunburst`（默认）或 `gpt-image-2.5-flare`。布尔参数传 JSON 的 `true` 或 `false`，不加引号。

两个生成工具的 `preview_only` 默认为 `true`。预检返回 `state=preview`、`image_count`、`final_prompt` 和生成开关状态，不出图，不冻结文件。实际生成使用当时磁盘上的图片，返回 `state=accepted` 和 `upstream_task_id` 仅表示网关受理。

## 8. 日常使用教程

### 8.1 用商品照片生成形态图

先将示例路径替换为有权使用的文件，告诉 Agent 仅调用 `generate_form` 做本地预检。

```json
{
  "photos": ["D:/商品/正面.jpg", "E:/拍摄/侧面.png"],
  "prompt": "白底，保持灰色旅行收纳袋的比例、织物纹理、拉链和提手位置。",
  "preview_only": true
}
```

### 8.2 直接用已有 Form 生成包装效果图

不必先执行 8.1。让 Agent 调用 `generate_mock`。Form 来源不限，无需审核记录。设计图只放进 `artwork`，即使只有一张也要用数组。

```json
{
  "form_image": "D:/成图/收纳袋六视图.png",
  "artwork": ["E:/设计/品牌图案.png"],
  "prompt": "保留原六格、袋型、材质与拉链。将图案放在正面居中，背面不增加文字。",
  "model": "gpt-image-2.5-flare",
  "preview_only": true
}
```

### 8.3 确认生成一次（可能收费）

核对图片和提示词后，可直接使用下面的指令。已有明确要求时也可直接生成，无需先预检。

> 我确认上一步的素材、提示词、模型和费用风险。仅把原参数的 preview_only 改为 false，调用同一个工具一次。请保存并返回 upstream_task_id，不重复提交、不换模型、不自动查询。

### 8.4 查状态并保存图片

> 仅用刚才的 upstream_task_id 调用 get_product_image_task 一次。若成功，下载原图到已有目录 D:/成图，展示图片并保留实际路径。不要重试或重新生成。

仅查进度时省略 `download` 和 `output_dir`。取图时使用下面的参数，将 ID 换成真实回执。

```json
{
  "upstream_task_id": "example-task-id",
  "download": true,
  "output_dir": "D:/成图"
}
```

`pending` 或 `running` 表示仍在处理。稍后需要时再查原 ID。`succeeded` 表示上游成功，`result_available` 表示是否有唯一结果。下载成功后返回 MCP 图片、`mime`、`size_bytes`、本地 `sha256`，写入成功还返回 `path`。不传目录则由 Agent 保存图片。已保存的图片直接打开即可，重复下载会重新访问网关并生成新文件。

## 9. 使用限制与验证范围

- 接受本机普通 PNG、JPG、JPEG 文件。示例中每张文件最多 10000000 字节、10000000 像素、50000000 解码字节。资源预算适用于输入和下载。文件扩展名须与实际格式相符。
- 视图分别为正、左、右、后、顶、右上 45° 正交。请核对隐藏结构、图案、接缝和文字。背标小字可补清晰特写。审核由团队自行决定。
- 新版以隔离 SDK、模拟网关和本地 TLS 验证。历史出图及第 4 节 Host 记录不代表新版已实机验收。Host 可能另计模型费用或限制图片大小。
- 服务不维护跨调用幂等。**重复生成可能重复收费**。不确定时查网关和账单，禁止盲目重发。

## 10. 常见问题

| 现象 | 操作 |
| --- | --- |
| 仍看到六个工具或需要审核 ID | 检查安装版本和 Host 启动路径，完全重启 Host，重新发现工具 |
| 只返回 preview | 默认免费预检。确认生成及费用后，才传 `preview_only=false` |
| `INVALID_ARGUMENTS` / `INVALID_REQUEST` | 按字段检查数量、路径、文件权限和实际图片格式，检查旧模式设置 |
| `GENERATION_DISABLED` / `CREDENTIAL_UNAVAILABLE` | 核对第 2 节的开关和项目密钥，重启 Host。不要粘贴密钥或完整配置 |
| `unknown` / `failed` | 保存已有任务号和脱敏错误，核对原任务及账单，不自动重新生成 |
| 上游成功但下载或保存失败 | 检查下载域名、网络、图片预算和目录权限。若已返回图片内容，请让 Agent 直接另存。不要重新生成 |
| 依赖或连接失败 | 检查 uv 路径、锁定安装、Host 配置格式和同名旧服务，重新运行第 3 节 |
