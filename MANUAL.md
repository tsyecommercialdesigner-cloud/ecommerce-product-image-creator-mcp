# 电商商品六视角图片 MCP 成员手册

本手册对应 [v0.2.0](https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp/releases/tag/v0.2.0)，完整提交为 `3680d29b60f0af21146173f8e8c4e8c42c2ccbe5`。该版本支持 Team Mode；实际验证范围与限制见第 9 节。

**首次安装**按第 1–4 节操作。**已经连接**可直接看第 8 节。只想验证安装时停在第 3 节，全程无需网关密钥、Host 对话或图片生成。

## 1. 环境准备

本手册面向 Windows 本地用户。管理员负责配置账户、素材目录、权限和真实请求开关。成员负责核实素材使用权、检查提示词、确认提交与审核效果。共享同一安装的用户可能访问同一批数据，请限制运行账号。

| 项目 | 使用条件 |
| --- | --- |
| 系统和终端 | Windows，PowerShell 7。以下命令使用普通用户权限，除非另有说明可从任意工作目录运行 |
| 安装工具 | Git、uv 0.12.9 已加入 PATH。由 uv 读取 `.python-version` 安装 Python 3.12.14，无需预装系统 Python |
| 网络 | 首次安装需能读取 GitHub 仓库、uv 的 Python 发行包和 Python 包源。离线自检不访问供应商。真实提交、查询和下载另需获准的 HTTPS 出口 |
| 本地运行 | 发行包 `ecommerce-product-image-creator-mcp`，Python 模块 `ecommerce_product_image_creator.server`。MCP Python SDK 2.3.0，本地 stdio 自检协商到协议 `2025-11-25` |
| 客户端 | 任选第 4 节的一款 Host。运行账号需能启动 uv、读取安装和素材目录、读写状态目录，不需要开放监听端口 |

先在 PowerShell 中检查工具，三项应分别显示 PowerShell 7、Git 和 uv 的版本。命令找不到时先安装对应工具并重开终端。

```powershell
$PSVersionTable.PSVersion
git --version
uv --version
```

## 2. 项目安装与初始化

### 2.1 安装固定版本

首次安装前确认 D 盘有空间且目标目录不存在。以下命令会创建安装目录、校验提交、安装锁定的运行依赖并创建数据目录。若改用其他路径，后续命令和所有 Host 配置也要同步调整。

```powershell
$ErrorActionPreference = 'Stop'
$ProjectDir = 'D:\MCP\ecommerce-product-image-creator-mcp'
if (Test-Path -LiteralPath $ProjectDir) { throw '目标目录已存在，请勿覆盖。' }
$ReleaseTag = 'v0.2.0'
$ReleaseCommit = '3680d29b60f0af21146173f8e8c4e8c42c2ccbe5'
New-Item -ItemType Directory -Force -Path 'D:\MCP' | Out-Null
git clone --branch $ReleaseTag --single-branch https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp.git $ProjectDir
if ($LASTEXITCODE -ne 0) { throw 'clone 失败' }
$ActualCommit = git -C $ProjectDir rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $ActualCommit -ne $ReleaseCommit) { throw '检出提交与发布记录不一致' }
Set-Location -LiteralPath $ProjectDir
uv python install
if ($LASTEXITCODE -ne 0) { throw 'Python 安装失败' }
uv sync --locked --no-dev
if ($LASTEXITCODE -ne 0) { throw '锁定依赖安装失败' }
uv run --no-sync python -c "import sys; sys.exit(sys.version_info[:3] != (3,12,14))"
if ($LASTEXITCODE -ne 0) { throw 'Python 版本不符' }
New-Item -ItemType Directory -Force -Path 'runtime-data/inputs','runtime-data/state' | Out-Null
```

成功后应存在 `.venv\Scripts\python.exe`、`runtime-data\inputs` 和 `runtime-data\state`。出错立即停止，按第 10 节排查。已有安装不要重复 clone，更新见第 5 节。两个数据目录必须彼此独立，不能相同或相互包含。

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

Team 模式默认开启，实际生成、远程查询和下载的三个开关默认关闭。以下 Host 示例保持这些开关关闭；要实际使用时，由管理员按需要将它们分别设为 `true` 并重启对应 Host。Team Live 下，Host 自动执行工具也可能产生费用，应先明确任务与模型；服务端不验证真人签名。真实费用以网关账单为准。

已实测的网关端点为 `https://ai.t8star.org/v1/images/edits?async=true`，分组 `reverse`，模型 `gpt-image-2.5-sunburst` 和 `gpt-image-2.5-flare`。仅在管理员信任并确认网关、下载域名及费用条件时启用。`TEAM_MODE=false` 选择 Strict 模式；Strict 的独立授权交接不属于当前团队自助流程。

| 要完成的操作 | ENABLE_REAL_GENERATION | ENABLE_TEAM_QUERY | ENABLE_TEAM_DOWNLOAD |
| --- | --- | --- | --- |
| 本地准备、查看已有结果 | false | false | false |
| 允许真实提交 | true | false | false |
| 允许提交和显式远程查询 | true | true | false |
| 允许提交、显式查询并下载 | true | true | true |

以上均以 `TEAM_MODE=true` 为前提。**v0.2.0 没有只开远程查询、同时禁用生成的 Team 配置。** 刷新还要求 `TEAM_GATEWAY_URL` 与第 4 节配置示例中的固定端点完全一致。下载只接受受控结果中符合 `TEAM_DOWNLOAD_HOSTS` 的域名（多个用逗号分隔）。无法接受生成权限时，保持开关关闭，仅查本地。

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
    expected = {"prepare_product_image", "submit_product_image",
                "get_product_image_task", "get_product_image_file",
                "review_form", "confirm_mock_inputs"}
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

预期 uv 检查退出码为 0，打印 `SDK 2.3.0 protocol 2025-11-25`、第 7 节的六个工具名及 `PASS`。Python 检查超时为 30 秒，失败返回非零并抛出错误。此时不要打开真实请求，先看第 10 节。通过只证明本地协议与工具发现正常，不能验证 Host 的权限、密钥余额或网关可用性。

## 4. Host 本地 stdio 配置

只选当前使用的 Host。先备份自己的配置，将目标服务合并到对应作用域，保留其他服务和认证信息。同名服务只更新一次。保存后完全退出并重启 Host，在新会话启用该服务，核对六个工具，再按第 8 节只做准备。Host 找不到 uv 时，用 `(Get-Command uv.exe).Source` 获取绝对路径，替换 command，JSON 中使用正斜杠。开关与预算在环境变量中均写为字符串。

### Codex CLI

将以下内容合并进现有 `config.toml`（同名表存在时先核对）：

```toml
[mcp_servers.ecommerce-product-image-creator]
command = 'uv'
args = ['--directory', 'D:/MCP/ecommerce-product-image-creator-mcp', 'run', '--no-sync', 'python', '-m', 'ecommerce_product_image_creator.server']

[mcp_servers.ecommerce-product-image-creator.env]
PRODUCT_IMAGE_INPUT_ROOT = 'D:/MCP/ecommerce-product-image-creator-mcp/runtime-data/inputs'
PRODUCT_IMAGE_STATE_DIR = 'D:/MCP/ecommerce-product-image-creator-mcp/runtime-data/state'
PRODUCT_IMAGE_MAX_INPUT_BYTES = '10000000'
PRODUCT_IMAGE_MAX_PIXELS = '10000000'
PRODUCT_IMAGE_MAX_DECODED_BYTES = '50000000'
TEAM_MODE = 'true'
ENABLE_REAL_GENERATION = 'false'
ENABLE_TEAM_QUERY = 'false'
ENABLE_TEAM_DOWNLOAD = 'false'
TEAM_GATEWAY_URL = 'https://ai.t8star.org/v1/images/edits?async=true'
TEAM_DOWNLOAD_HOSTS = 'files.anyroutes.cn'
```

也可以通过 **Codex CLI 注册**。与手工 TOML 二选一，仅在当前用户没有同名条目时执行。以下按本机 CLI 0.173.0 的帮助核对，先检查 `codex mcp list`，不要覆盖已有服务。PowerShell 7 使用单引号保留参数字面值，不需要设置密钥变量。

```powershell
codex mcp add ecommerce-product-image-creator `
  --env 'PRODUCT_IMAGE_INPUT_ROOT=D:/MCP/ecommerce-product-image-creator-mcp/runtime-data/inputs' `
  --env 'PRODUCT_IMAGE_STATE_DIR=D:/MCP/ecommerce-product-image-creator-mcp/runtime-data/state' `
  --env 'PRODUCT_IMAGE_MAX_INPUT_BYTES=10000000' `
  --env 'PRODUCT_IMAGE_MAX_PIXELS=10000000' `
  --env 'PRODUCT_IMAGE_MAX_DECODED_BYTES=50000000' `
  --env 'TEAM_MODE=true' `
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
        "PRODUCT_IMAGE_INPUT_ROOT": "D:/MCP/ecommerce-product-image-creator-mcp/runtime-data/inputs",
        "PRODUCT_IMAGE_STATE_DIR": "D:/MCP/ecommerce-product-image-creator-mcp/runtime-data/state",
        "PRODUCT_IMAGE_MAX_INPUT_BYTES": "10000000",
        "PRODUCT_IMAGE_MAX_PIXELS": "10000000",
        "PRODUCT_IMAGE_MAX_DECODED_BYTES": "50000000",
        "TEAM_MODE": "true",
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
          PRODUCT_IMAGE_INPUT_ROOT: D:/MCP/ecommerce-product-image-creator-mcp/runtime-data/inputs
          PRODUCT_IMAGE_STATE_DIR: D:/MCP/ecommerce-product-image-creator-mcp/runtime-data/state
          PRODUCT_IMAGE_MAX_INPUT_BYTES: '10000000'
          PRODUCT_IMAGE_MAX_PIXELS: '10000000'
          PRODUCT_IMAGE_MAX_DECODED_BYTES: '50000000'
          TEAM_MODE: 'true'
          ENABLE_REAL_GENERATION: 'false'
          ENABLE_TEAM_QUERY: 'false'
          ENABLE_TEAM_DOWNLOAD: 'false'
          TEAM_GATEWAY_URL: 'https://ai.t8star.org/v1/images/edits?async=true'
          TEAM_DOWNLOAD_HOSTS: 'files.anyroutes.cn'
        toolCallTimeoutMs: 630000
        failOnStartupError: true
```

仅使用 Desktop 的 `desktop` Profile。确认已安装的 `@deepseek-ai/dsh-mcp-client` 支持以上字段；没有独立验证的插件版本号。若文件缺失先由 App 初始化。仅有 `[]` 时用上述完整补丁替换空列表；已有其他补丁时在同一顶层列表追加，已有同一实例时就地合并，保留注释、插件与其他标签。保存并重启 App，在 MCP 管理页确认服务已连接，并在新会话中启用。原生 `web`、Multica 的 `multica` 属于其他环境，未验证，不向其复制配置。

**适用范围**：v0.2.0 不附通用 `.mcp.json.example`，这三个入口不要求另建该文件。仅在客户端明确使用相同 `mcpServers` 格式时才可参考上面的 JSON。两款 Desktop 使用各自的配置界面，无需 CLI 注册。以下是开发环境的历史观察，未在三款 Host 上逐一复验正式版安装路径及全部六个工具。

| Host 与历史版本 | 发现、调用与确认 | 图片呈现 |
| --- | --- | --- |
| Codex CLI 0.163.0 | Prepare、Get 成功，未授权 Submit 被拒。观察到 Allow、Cancel 和会话放行 | 本次所用终端未显示内嵌图，使用原图路径 |
| Claude Desktop 4.23118.1.0 | 同样走通准备、查询和拒绝路径。观察到探针单次允许、查询 Deny，会话放行未证实 | 工具结果可见预览；原图保存后可用文件卡片和侧边查看器 |
| DSH Desktop 0.2.1-rc.5 | 同样发现并调用，完全权限下直接执行，调整权限后查询也未弹框，未证实逐次确认 | 观察到回复正文显示本地 Markdown 图片 |

历史拒绝测试发生在隔离环境，不能推断 Team Live 会拦截已启用的生成。Server 返回图片、模型看懂图片、界面显示图片是三个不同结果。Host 能否读取本机文件取决于工作区权限。

## 5. 启动、备份与版本切换

### 日常启动与排障

Host 会启动子进程，无需另开常驻服务。若要检查入口，在 PowerShell 中运行：

```powershell
uv --directory 'D:/MCP/ecommerce-product-image-creator-mcp' run --no-sync python -m ecommerce_product_image_creator.server
```

等待标准输入是正常现象，按 Ctrl+C 结束这次手动检查。此命令未注入 Host 的业务环境变量，只用于检查能否启动。stdio 的标准输出只传协议，排查时看标准错误和 Host 日志；连接检查用第 3 节。切勿把日志重定向进协议流。

### 更新前备份

先结束处理中的任务、记录任务 ID 和当前提交，关闭所有使用这个目录的 Host。备份各自的私有配置。以下命令适用于第 2 节默认布局；自定义输入和状态目录需另行完整备份。备份含明文秘密和商品数据，只在已限制访问的本机目录执行。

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
  if ($Name -eq '.env' -and !(Test-Path -LiteralPath $Source)) { continue }
  Copy-Item -LiteralPath $Source -Destination $Backup -Recurse -Force
}
Write-Output $Backup
```

核对备份中的版本、输入、数据库及已保存图片。若缺文件、存在目录链接或备份权限过宽，先停止并联系管理员。不要将备份放进 Git。

### 更新及回滚

1. 只采用目标 Release 公布的标签和完整提交。确认发布说明允许复用原数据；没有兼容结论时，先用另一目录和空数据按目标版本手册安装测试，不把旧库交给新版本。
2. 若目标为 v0.2.0 且已确认兼容，在完成备份的旧安装上执行下列 PowerShell。其他版本按对应手册调整标签及 SHA。命令要求工作树干净，保留未跟踪的私有运行数据。

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'D:\MCP\ecommerce-product-image-creator-mcp'
$Changes = git status --porcelain
if ($LASTEXITCODE -ne 0 -or $Changes) { throw '有本地修改或仓库异常，停止更新' }
$Origin = git remote get-url origin
if ($LASTEXITCODE -ne 0 -or $Origin -ne 'https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp.git') { throw '请核对安装来源' }
git fetch origin tag v0.2.0
if ($LASTEXITCODE -ne 0) { throw '获取标签失败' }
$Target = git rev-parse 'v0.2.0^{commit}'
if ($LASTEXITCODE -ne 0 -or $Target -ne '3680d29b60f0af21146173f8e8c4e8c42c2ccbe5') { throw '版本不符' }
git switch --detach $Target
if ($LASTEXITCODE -ne 0) { throw '切换失败' }
uv python install
if ($LASTEXITCODE -ne 0) { throw 'Python 安装失败' }
uv sync --locked --no-dev
if ($LASTEXITCODE -ne 0) { throw '锁定安装失败' }
```

3. 重新执行第 3 节，关闭真实开关，重启 Host，使用已有任务 ID 做本地查询并核对原图。失败时保持服务停止，保留失败现场。
4. 回滚时先停止 Host，确认工作树干净、备份可信且旧版本可安全读取原数据。若需要恢复数据，先按下一步处理，切勿让旧程序直接写入新版数据库。以下命令在备份时的 PowerShell 会话运行，使用当时的 `$Backup`。仅适用于同样使用 uv 锁定安装的旧版。

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'D:\MCP\ecommerce-product-image-creator-mcp'
$Old = Get-Content -LiteralPath (Join-Path $Backup 'commit.txt')
if ($Old -notmatch '^[0-9a-f]{40}$') { throw '原提交记录无效' }
$Changes = git status --porcelain
if ($LASTEXITCODE -ne 0 -or $Changes) { throw '请先处理工作区变更' }
git switch --detach $Old
if ($LASTEXITCODE -ne 0) { throw '回滚失败' }
$Actual = git rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $Actual -ne $Old) { throw '回滚版本不符' }
uv python install
if ($LASTEXITCODE -ne 0) { throw '旧版 Python 安装失败' }
uv sync --locked --no-dev
if ($LASTEXITCODE -ne 0) { throw '旧版依赖恢复失败' }
```

5. 如数据已变更，先另存新数据。仅按已验证的恢复方案，在原路径恢复与旧版本成套的 `runtime-data`、私有配置和 Host 设置，不能把两版数据库混合或覆盖新任务。跨版本迁移和降级未验证，请交维护者处理。复核历史任务及图片可读后再开放使用。

## 6. 文件与数据位置

| 默认安装目录下的位置 | 用途及保留规则 |
| --- | --- |
| `pyproject.toml`、`uv.lock`、`.python-version` | Git 管理的依赖、锁和解释器版本，勿手工改锁 |
| `src/ecommerce_product_image_creator/server.py` | stdio 入口，配套源码随版本交付 |
| `tests/`、`.github/workflows/`、`specs/`、`docs/` | 测试源码、CI/CD、契约及文档，成员无需运行开发流程 |
| `.env.example` / `.env` | 前者是仓库空模板，后者是本机私有配置 |
| `.venv/` | uv 创建的依赖环境，可用锁重建，勿复制到另一台机器 |
| `runtime-data/inputs/` | 用户提供的照片和设计图，保留原文件及使用许可 |
| `runtime-data/state/` | 本机任务库 `tasks.sqlite`、交付图片及相关状态，整目录保留。原图位置以查询返回为准 |

使用第 2 节 Git 安装，不需要 ZIP、Node.js、独立前端构建或额外下载模型权重。

## 7. MCP 工具与资源清单

v0.2.0 的 SDK 发现结果为六个 Tools，Prompts、Resources、Resource Templates 均为空。下面的自然语言示例供成员发给 Agent，不是注册的 MCP 提示模板。工具名以 Server 返回值为准，Host 可能另加服务名前缀。

### 7.1 参数速查

除特别标注外，字段均为字符串。修订号为整数，取 Server 返回的值。可选字段默认省略（Python 为 `None`），有其他默认值的见下文。不要用空字符串代替缺失的 ID。

| 工具 | 必填参数 | 条件参数与结果 |
| --- | --- | --- |
| `prepare_product_image` | 正常准备传 `stage`、`references`、`instructions`、`prompt` | 新建、Mock 与恢复是不同调用，见下表。返回准备快照，无图片生成 |
| `submit_product_image` | `task_id`、`revision`、`input_digest`、`stage`、`prompt_revision`、`prompt_digest`、`execution_digest`、`operation_id` | Mock 加 `form_revision`、`form_artifact_digest`，Form 省略二者。返回 `attempt_id`、`state`、`upstream_id`、`replayed`、`delivery`、`cost`、`human_action_required` 等 |
| `get_product_image_task` | `task_id` | 可用 `attempt_id` 限定尝试。布尔值 `refresh_remote` 默认 `false`。返回任务、修订、尝试、产物和费用。单图模式另见下文 |
| `get_product_image_file` | `task_id`、`attempt_id`、`stage`、`revision`、`artifact_id` | 仅本地读取。返回登记信息、`digest` 及原图 ImageContent，不能传任意路径 |
| `review_form` | `task_id`、`revision`、`attempt_id`、`artifact_id`、`decision` | 仅 Team，最新 Form 必须成功、已交付且文件校验通过。决定为 `accept` 或 `reject`，返回 `review_id`、`decision`、`mock_permitted`、`usage_scope`、`trust_state` |
| `confirm_mock_inputs` | `task_id`、`artifact_id`、`review_id`、`references` | 仅 Team，针对已接受的 Form 确认设计图变更。返回 `changed` 及 `revision_decision_id`，未变更时 ID 可为空 |

### 7.2 Prepare 输入与返回

| 场景或字段 | 取值与约束 |
| --- | --- |
| 新建 Form | `stage=form`，省略 `task_id`，提供 1–6 张形态图，可另登记 1–2 张设计图。对已有任务修订使用原 ID，素材变化可能需要额外确认 |
| 准备 Mock | `stage=mock`，加原 `task_id`、Form 的 `artifact_id` 和有效 `review_id`。只传 1–2 张设计图，服务读取已审核 Form。变更已有设计时加对应 `revision_decision_id` |
| 恢复准备结果 | 只传 `task_id` 和整数 `recovery_revision`，不传新素材或提示词。读取已保存修订，不新增提交 |
| `instructions` / `prompt` | 业务说明和完整绘图提示词，正常准备时均需提供。提示词明确 F/L/R/B/T/Q 六视角及单图布局 |
| `model` | 默认 `gpt-image-2.5-sunburst`，另可选 `gpt-image-2.5-flare` |
| `endpoint` / `grouping` | 默认 `https://ai.t8star.org/v1/images/edits?async=true` 和 `reverse`，沿用默认值；结果中的分组字段名为 `group` |
| `structure_conflicts` | 可选字符串数组，列明待澄清结构冲突，先核实再提交 |

`references` 为对象数组，每项必填唯一的 `ref_id`、`category`（`form` 或 `artwork`）、`path`、`mime`（`image/png` 或 `image/jpeg`）。可选字符串 `view`、`region`、`version`、`importance`、`purpose` 用来描述视角、区域、版本、重要性和用途。

可选 `observations` 数组中的每项需有 `subject` 和 `status`。未知时用 `unknown` 并省略证据；`described` 或 `assumed` 还需 `source`（`operator` 或 `agent`）、与本项一致的 `source_ref_id` 和非空 `description`。不接受自行声明的 `verified` 或 `independent`。

以下为本地 Prepare 参数示例，需先放好实际 PNG：

```json
{
  "stage": "form",
  "references": [
    {
      "ref_id": "front",
      "category": "form",
      "path": "product.png",
      "mime": "image/png"
    }
  ],
  "instructions": "Prepare a travel pouch concept",
  "prompt": "One composite on white. Label each view at top left: F front, L left, R right, B rear, T top, Q upper-right 45-degree orthographic with parallel lines parallel."
}
```

成功后保存 `task_id`、`revision`、`stage`、`input_digest`、`prompt_revision`、`prompt_digest`、`execution_digest`。核对 `model`、`output=six-view-composite`、`stage_references`、`references_summary` 和 `pending`。授权或费用显示 `unverified` / `unknown` 时不可当作已获真人批准或免费。Mock 提交所需的 `form_revision` 取自 Mock 准备结果，`form_artifact_digest` 取已审核 Form 原件的 `digest`，不要用预览图摘要。

### 7.3 查询与错误

普通查询看 `task_status`、`current_revision`、`current_stage`、`attempts`，在对应尝试内查看 `delivery_status`、`artifacts` 和 `generation_cost`。仅指定任务时，远程刷新针对最近的操作；有多次尝试时显式指定原 `attempt_id`。如返回 `team_reconciliation`，先排查开关或交付异常，不能单凭工具正常返回判断已刷新。

要查单图，在任务 ID 外同时传 `attempt_id`、`stage`、`revision`、`artifact_id`，禁止同时远程刷新。只填修订号不会返回修订详情，请用 Prepare 恢复。交付且文件校验通过时可附缩放预览。核对 `delivery_status=delivered` 和 `file.state=verified`，再取原图。工具报错（`isError=true`）时记录工具名、脱敏错误、任务和尝试标识，先查本地，勿把失败响应当成一次新的提交许可。

## 8. 日常使用教程

> 版本提示：从 v0.2.0 起，仅用商品照片即可准备并生成 Form，包装设计图可在准备 Mock 时首次提供。旧版 v0.1.0 仍需在准备 Form 时登记设计图并使用本机绝对路径。

### 8.1 准备照片与 Form

**首次准备常见问题**

- 只有商品照片时，`packaging_versions.status=not_provided` 是正常结果，无需添加占位图。Prepare 只创建本地草稿，未成功时不要提交生成。
- 新建 Form 省略 `task_id`，使用 Server 返回的 ID 查询。Form 指形态阶段，无需先在 Claude 创建工件。
- 每张图都需要唯一的 `ref_id`、`category`（`form` 或 `artwork`）、`path` 和与内容一致的 `mime`（`image/png` 或 `image/jpeg`）。见 [完整参数示例](README.md#首次准备商品图本地免费)。
- Claude 的 `/sessions/…/mnt/…` 是沙箱路径。请将文件放入 Windows Server 配置的 `PRODUCT_IMAGE_INPUT_ROOT`，并提供该目录内的 Windows 绝对路径。v0.2.0 也支持相对该目录的路径。仅将目录附加到 Claude 不会改变 Server 输入目录。

以下每段都是独立的对话示例。先选中本服务，逐段执行，等上一步成功再继续。若跨会话，先提供已保存的任务 ID，其他身份均由 Agent 从查询或恢复结果读取。示例文件名需与实际文件一致。

例如，将商品照片保存为 `runtime-data/inputs/product.png` 后，可向已连接 v0.2.0 的 Agent 发送：

```text
只使用 ecommerce-product-image-creator。先不生成：用
D:/MCP/ecommerce-product-image-creator-mcp/runtime-data/inputs/product.png 作为 form，
准备 Sunburst Form：一张白底六视角组合图，保持商品形状。每格左上角标记
F 正视、L 左侧、R 右侧、B 后视、T 俯视、Q 右上 45° 正交，平行线保持平行。
展示准备结果、模型、费用是否已知和输入摘要，等待我确认，先不要调用 Submit。
```

三张照片的例子：

> 只用 ecommerce-product-image-creator。用输入目录的 front.jpg、left.jpg、top.jpg，分别以 front、left、top 为 ref_id，类别 form，MIME image/jpeg。准备 Flare Form，模型 gpt-image-2.5-flare。白底单张六格图，每格左上角标 F 正面、L 左侧、R 右侧、B 背面、T 俯视、Q 右上 45° 正交，平行线保持平行。保留商品比例和材质，在回复中标明推测部分。列出任务 ID、所选素材、提示词和费用风险，先不要提交。

### 8.2 明确提交一次（可能收费）

先核对素材、模型、费用和视角。每次新操作由调用方生成唯一 `operation_id`（例如 UUID），记录并保留；不要为同一次提交换 ID。

> 我已确认本次 Form 的素材、提示词、模型和费用风险。请使用刚才 Prepare 返回的同一修订和摘要，生成并记录一个唯一 operation_id，只调用一次 submit_product_image。返回任务 ID、尝试 ID 和状态。不要重试、切换模型、查询或下载。

### 8.3 查询、下载与查看

> 仅用 get_product_image_task 查询刚才的任务，refresh_remote=false。列出当前修订、尝试 ID、上游状态、交付状态和已知费用，不提交生成。

> 对刚才确认的原任务和尝试，仅执行一次 get_product_image_task，refresh_remote=true。若成功且已启用下载，交付原图并返回 Artifact ID 和本地路径。仍在处理就停止，不轮询、不重新生成。

> 从刚才已交付的结果读取任务、尝试、阶段、修订号及 Artifact ID，调用 get_product_image_file 获取原图，展示文件卡片或图片，保留原始路径。不要刷新远端。

### 8.4 审核 Form

检查六个视角的方向、比例、材质、拉链等细节。没有照片支撑的结构只可作概念推演。以下两条**二选一**，未决定时不要记录审核。

> 我接受刚才这张 Form 作为内部概念原型，允许用于 Mock。用该图的任务、修订、尝试和 Artifact ID 调用 review_form，decision=accept。返回 review_id 和 mock_permitted，先不要准备 Mock。

> 我拒绝刚才的 Form。请用同一张图的身份调用 review_form，decision=reject，不进入 Mock。

### 8.5 准备 Mock 与更换设计

将有权使用的设计图放入输入目录，例如 `label.png`。首次补交或沿用原设计时：

> 使用刚才已接受的 Form、原 task_id、artifact_id 和 review_id，调用 prepare_product_image 准备 Sunburst Mock。references 只传 label.png，ref_id 为 label，类别 artwork，MIME image/png。保持同一商品结构和 F L R B T Q 六格布局，只改变包装与图案。展示准备结果，不提交。

更换已登记设计时，先由成员确认变更：

> 我确认将设计替换为 label-v2.png。仅调用 confirm_mock_inputs，使用已审核 Form 的任务、产物和审核 ID，以及新设计图，ref_id 为 label-v2，类别 artwork，MIME image/png。返回 changed 和 revision_decision_id，先不生成。

> 请用刚确认的同一组 references、Form 与审核身份重新准备 Mock。若 changed 为 true，带上刚返回的 revision_decision_id。保留原六视角与形态，更新外观图案。仅展示本次快照。

### 8.6 提交 Mock、查看历史与处理失败

> 我已核对这次 Mock 的输入与费用风险。使用最新 Mock 快照、来源 Form 修订号和原图摘要，记录新的唯一 operation_id，仅提交一次 Mock。返回尝试 ID，不重试或自动切换模型。

复用第 8.3 节查看结果，人工核对各面图案、接缝、文字和方向。Form 通过不会自动批准 Mock。查询旧任务时将下面的占位值改为实际返回值：

> 仅本地查询任务〈任务 ID〉。列出历史修订和尝试，再用 prepare_product_image 只传 task_id 和 recovery_revision=〈修订号〉恢复准备记录。若结果不明，列出需要人工核对的事项，不要 Submit。

## 9. 使用限制与验证范围

- 素材路径必须位于输入根目录内，使用普通文件，不传 URL、链接、越界路径或其他 Host 的沙箱路径。提交会把所选资料及提示词发送到网关，先确认使用权和保密范围。审核仅记录本地声明，不能证明商品真实结构。
- 第 4 节示例分别把单文件字节、像素、解码字节预算设为 10,000,000、10,000,000、50,000,000。它们是本机保护值，不代表供应商限制。先缩小副本再准备，保留原件。
- Team 生成及查询 HTTPS 连接超时参数为 30 秒，下载连接及读取分别为 5 秒、总预算 30 秒。DSH 示例工具调用超时为 630000 毫秒。均非生成完成时间承诺。关闭窗口或取消等待不能撤销已发送的请求。
- 同一任务由一人操作，刷新串行执行。不要后台轮询。保留操作 ID、尝试 ID 及原始历史。若 `accepted`、`running` 或仍待处理，稍后明确刷新原尝试。若 `unknown`、`submission_uncertain`、超时或缺少上游 ID，停止并核对原任务与网关账单，无法确定时联系维护者。不要更换操作 ID 试探。
- 上游 `succeeded` 不保证本地已保存。只有 `delivered` 且文件校验正常才能使用。若确需重新制作，先确认前次结果及费用，再准备新修订或新任务，重新确认一次提交。

首次测试只验证了每个模型 Form 1 张、Mock 2 张输入；更多输入数量、供应商账单及多实例并发下载未充分验证。不得把本地 SHA-256 说成供应商独立摘要。遇到下载或查询失败，不重新提交生成；记录任务 ID 并联系维护者。

v0.2.0 的 [Windows 发布候选验收](https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp/actions/runs/49209755780) 通过 1107 项免费测试。[主分支 CI](https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp/actions/runs/49210566122) 核对合并后的文件树与候选一致，复用了该结果。[发布 CD](https://github.com/tsyecommercialdesigner-cloud/ecommerce-product-image-creator-mcp/actions/runs/49210705748) 从标签验证了锁定运行依赖安装与 MCP 工具发现。此前真实双模型 Form／Mock 验收及 Host 测试的范围以对应记录为准；发布过程没有重新执行真实供应商或 Host 验收。Host 模型交互本身也可能收费，与图片网关费用分开。

## 10. 常见问题

| 现象 | 处理方法 |
| --- | --- |
| GitHub 无权限、仓库不存在或找不到标签 | 核对第 2 节仓库、登录权限、标签和完整 SHA。版本不符立即停止，不改用浮动分支 |
| Git、uv 或 Python 不可用 | 重新打开 PowerShell 7，检查 PATH 和 `uv python list --only-installed`。在正确项目目录运行 `uv python install` |
| 包源、代理或 TLS 报错 | 检查网络、系统时间、受信证书及组织代理。不要关闭证书校验。缺少构建工具时先核对 Python 版本和可用的 Windows 包 |
| 锁不一致、模块或入口缺失 | 核对 HEAD、源码和锁文件是否成套，在安装根目录执行 `uv sync --locked --no-dev` 并重跑第 3 节。不要删锁或临时升级 SDK |
| 服务无法启动、工具缺少或协议解析失败 | 完全重启 Host，检查 uv 路径、同名旧服务、Profile、缩进和协议兼容性。先比较第 3 节结果，移除会向 stdout 输出启动横幅的包装脚本 |
| 密钥错误或网关拒绝 | 核实安装根目录、重复字段、空值、读取权限和网关账号权限。检查开关和额度。不要粘贴密钥、完整私有配置或签名 URL 求助 |
| 准备失败、未找到任务 | 新任务不传 ID。核对文件、路径、MIME、素材数量和运行账号。旧任务须使用原状态目录，新建空库无法恢复历史 |
| 提交被拒或修订过期 | 核对开关、最新快照和审核对象。遇到 `STALE_TASK_REVISION` 恢复最新修订重新核对；`FORM_SOURCE_MISMATCH` 时核对来源 Form 和原件摘要，不伪造批准 |
| 刷新后没有图片 | 检查 `team_refresh_disabled`、`team_reconciliation_incomplete` 和第 2 节开关。查原任务，确认上游成功、域名受信、状态目录可写及磁盘空间充足 |
| `download_failed`、`save_failed` 或 `missing_or_corrupt` | 保留任务记录、文件和备份，联系维护者对账。不要为修复本地交付而重新生成 |
| 更新冲突或回滚后历史不可见 | 停止写入，核对原提交、原账号、数据路径和成套备份。不要强制覆盖或混用数据库 |
