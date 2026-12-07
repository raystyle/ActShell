# SplashShell — 面向 AI 协同驾驶的 REPL 共享 MCP

<div align="center">
  <img src="https://github.com/user-attachments/assets/1343f694-1c05-4899-9faa-d2b1138aa3ba" alt="social-image" width="640" />
</div>

**一个真正保持会话存活的 REPL 共享 MCP 服务器。** Shell、Python、Node、语言调试器——凡是你会开一个 REPL 窗口的东西,splashshell 都能让它在工具调用之间持续存活。`Import-Module Az` 只加载一次,之后 AI 每条后续 cmdlet 都在毫秒级完成;`pdb` 只进一次,AI 就能设断点、查状态、修代码而不必重启进程。每条命令都在一个真实的终端窗口里发生——就是你自己在敲键盘的那个窗口。

> [!NOTE]
> **raystyle fork**,基于 [yotsuda/SplashShell](https://github.com/yotsuda/SplashShell),版本线 `0.15.1-ray.1`。新增 **bun 适配器**与 node/python/bun 的 **REPL 历史持久化**。仅以源码构建的二进制分发——见下方[安装与部署](#安装与部署):构建 exe,直接注册为 stdio MCP 服务器。

## 安装与部署

无运行时前置依赖——splashshell 是自包含 NativeAOT 单文件 exe(约 15–17 MB),零 .NET / node / npm 依赖。构建后,把**二进制路径**注册为 MCP 服务器;它直接通过 stdio 说 MCP 协议——链路中没有 node 启动器,没有包管理器。

### 1. 构建

```bash
git clone https://github.com/raystyle/SplashShell.git
cd SplashShell
dotnet publish -c Release -r win-x64 -o ./dist
```

Windows 上裸 `dotnet publish` 若报找不到 MSVC link.exe,改用 `.\Build.ps1`——它自动把 vswhere 补进 PATH。

### 2. 项目内加载测试

仓库根目录自带 [.mcp.json](.mcp.json),`command` 用相对路径指向 `dist/splashshell.exe`:在本仓库里起 Claude Code 会话即自动加载(首次使用会请求批准项目级 MCP)。`dist/` 不入库,新 clone 必须先跑第 1 步构建,否则 MCP 服务器起不来。

### 3. 部署到稳定路径并注册客户端

测试满意后,把 exe 拷到仓库外的稳定目录(仓库重建/清理不影响运行中的接入),客户端注册指向该绝对路径:

```powershell
mkdir "$env:LOCALAPPDATA\Programs\splashshell-fork" -Force
Copy-Item .\dist\splashshell.exe "$env:LOCALAPPDATA\Programs\splashshell-fork\"
```

**Claude Code**(user 作用域;JSON 里反斜杠要转义):

```bash
claude mcp add-json splash -s user '{"command":"C:\\Users\\you\\AppData\\Local\\Programs\\splashshell-fork\\splashshell.exe"}'
```

<details>
<summary>Claude Desktop</summary>

加入 `%APPDATA%\Claude\claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "splash": {
      "command": "C:\\Users\\you\\AppData\\Local\\Programs\\splashshell-fork\\splashshell.exe"
    }
  }
}
```

</details>

<details>
<summary>OpenCode</summary>

```bash
opencode mcp add splash -- C:\Users\you\AppData\Local\Programs\splashshell-fork\splashshell.exe
```

这会把 splashshell 写进全局配置 `~/.config/opencode/opencode.jsonc`(Windows 上是 `%USERPROFILE%\.config\opencode\opencode.jsonc`)。只想在单个项目里用时,把同样的条目写进该项目的 `opencode.json`:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "splash": {
      "type": "local",
      "command": ["C:\\Users\\you\\AppData\\Local\\Programs\\splashshell-fork\\splashshell.exe"],
      "timeout": 180000
    }
  }
}
```

OpenCode 会在 60 秒后放弃工具调用,除非条目里设了 `timeout`(毫秒;实测于 OpenCode 1.19.6)。`execute_command` 的 `timeout_seconds` 上限是 170,所以像上面那样加 `"timeout": 180000`;`opencode mcp add` 不会自动写入。不设的话,超过 60 秒的命令会被 OpenCode 在 60 秒处掐断。

</details>

### 4. 重建与升级注意

- `Build.ps1` 发布前会先杀掉运行中的 splashshell.exe(MCP proxy 与 worker 控制台都是),进行中的 MCP 会话随之断开——重启客户端会话即重连。
- 控制台 worker 独立存活,proxy 重启后按孤儿管道重新认领(re-claim),REPL 里的变量、已加载模块不丢。
- 升级稳定路径部署:构建 → 停旧进程 → 拷贝 `dist\splashshell.exe` 覆盖目标;运行中的 exe 被锁,直接覆盖会失败。

## 为什么选 splashshell?

splashshell 给 AI 一个**有状态、且看得见**的 REPL 会话——同一个窗口,你能跟着读,也能亲手往里敲。这个组合解锁了其他 MCP 服务器做不到的工作流:AI 永远看不到的机密、完整的 PowerShell 模块生态、真正的调试器会话。

### 敏感操作保持敏感

当命令需要口令、MFA 验证码或其他机密时——`Read-Host -AsSecureString`、`gpg --sign`、`ssh-add`、`sudo`、云 CLI 的 MFA 提示——你直接在可见窗口里输入。按键进的是正在运行的程序,而不是 AI 能看到的终端输出流。AI 编排整个流程("跑发布构建,用我的密钥签名,然后推 tag"),但机密本身它永远看不到。

stdin 管道式的 MCP shell 做不到这一点——那种模式下 AI 必须以某种方式提供机密。涉及代码签名密钥、硬件令牌 PIN、两步验证码的交互式构建管线,在 splashshell 上自然成立——人只在真正需要人的那一秒介入,其余全部由 AI 处理。

### PowerShell 成为 AI 的一等环境

会话持久化对所有 shell 都有帮助,但对 **PowerShell 是质变**。大多数 MCP shell 服务器每条命令起一个新子 shell——这让真正的 PowerShell 工作流无法落地:

- **[PowerShell Gallery](https://www.powershellgallery.com/) 上 10,000+ 个模块。** Az (Azure)、AWS.Tools、Microsoft.Graph (Entra ID / M365)、ExchangeOnlineManagement、PnP.PowerShell、SqlServer、ActiveDirectory——外加 PATH 里所有 CLI(git、docker、kubectl、terraform、gh、az、aws、gcloud)和完整的 .NET 类型访问。
- **30–70 秒的冷导入,只付一次。** `Import-Module Az.Compute, Az.Storage, Az.Network` 首次调用可能超过一分钟。每命令一子 shell 的 MCP 服务器*每条命令*都要重付这个成本,AI 干脆放弃 Azure 工作流。在 splashshell 上,AI 导入一次,之后每条 cmdlet 毫秒级返回。
- **活的 .NET 对象图。** PowerShell 管道里流的是富对象,不是文本。`$vms = Get-AzVM -Status` 之后,AI 可以对这个活对象做任意后续操作——过滤、分组、下钻嵌套属性——不再回打 Azure。一次性 MCP 服务器里,命令一返回对象就没了。
- **复杂工作的交互式搭建。** 设一个变量、检查它、改造它、喂给下一条 cmdlet。一次一条命令搭出多步工作流,之前每一步的结果都还在作用域里。

```powershell
# 命令 1 —— 冷导入,整个会话只付一次
Import-Module Az.Compute, Az.Storage, Az.Network

# 命令 2 —— 毫秒级;结果捕获进变量
$vms = Get-AzVM -Status

# 命令 3 —— 毫秒级;同一会话,$vms 仍在作用域
$vms | Where-Object PowerState -eq "VM running" |
    Group-Object Location | Sort-Object Count -Descending

# 命令 4 —— 毫秒级;够到新服务,还是同一会话
Get-AzStorageAccount | Where-Object { -not $_.EnableHttpsTrafficOnly }
```

splashshell 上的 PowerShell,就是 **"AI 能回答一次性问题"** 和 **"AI 能做真正的基础设施工作"** 的差别。bash 和 cmd 也完整支持,但 pwsh 才是 splashshell 最闪亮的地方。

### 双向全透明

splashshell 打开一个**真实的、可见的终端窗口**。每条 AI 命令运行时你都看得见——同样的字符、同样的输出、同样的提示符——而且你随时可以亲手往同一个窗口里敲。当一条命令卡在交互提示上、停在 watch 模式里、或者就是需要个 Ctrl+C,AI 能读到屏幕当前内容,并把按键(回车、y/n、方向键、Ctrl+C)发回正在运行的命令——无需人肉介入就能诊断并响应。

## 工具

### Shell 工具

| 工具 | 说明 |
|------|-------------|
| `list_shells` | 枚举本 splashshell 构建接受为 `shell` 参数的全部适配器——shell、REPL、调试器。每项报告名称、别名、描述、家族(`shell` / `repl` / `debugger`)、来源(内嵌 vs `~/.splashshell/adapters` 外部 YAML),以及 `start_console` 实际会启动的解析后可执行文件绝对路径(或 `not found in PATH` 说明)。还会暴露启动时的加载问题(解析错误、名称冲突、覆盖),静默注册失败的适配器 YAML 在运行时可见。在 `start_console` 之前用它确认实际可用项,或排查某个 shell 名不被识别的原因。 |
| `start_console` | 打开一个可见终端窗口。任选适配器——shell(bash、pwsh、zsh、cmd)、REPL(python、node、bun、racket、ccl、abcl、sbcl、bb、fsi、jshell、groovysh、lua、deno、sqlite3)或调试器(perldb、jdb、pdb)。可选 `cwd`、`banner`、`reason` 参数。除非提供 `reason`,否则复用同适配器的既有待机控制台。 |
| `execute_command` | 运行一条管线。可用 `shell` 指定目标 shell 类型——找到该 shell 的既有控制台,或自动起一个。超时干净返回,输出缓存给 `wait_for_completion`;超时响应带 `partialOutput` 快照,AI 可立即诊断卡住的命令。 |
| `wait_for_completion` | 阻塞到繁忙控制台完成并取回缓存输出(命令超时后使用)。 |
| `peek_console` | 只读快照:控制台当前显示什么。Windows 上直接读控制台屏幕缓冲(与可见终端逐字一致);Linux/macOS 用内置 VT 终端解释器兜底。可按显示名、PID 或适配器名(仅一台运行该适配器时)指定控制台,省略则窥视活动控制台。报告忙/闲状态、运行中命令与已耗时。 |
| `send_input` | 向**繁忙**控制台的 PTY 输入发送原始按键。`\r` 是回车、`\x03` 是 Ctrl+C、`\x1b[A` 是方向键上,以此类推。控制台空闲时拒绝(改用 `execute_command`)。必须显式指定控制台——出于安全不做隐式路由。每次调用最多 256 字符。 |

状态行包含控制台名、shell 家族、退出码、耗时和当前目录:

```
✓ #12345 Sapphire (bash) | Status: Completed | Pipeline: ls /tmp | Duration: 0.6s | Location: /tmp
```

### 文件工具

Claude Code 兼容的文件原语(`read_file`、`write_file`、`edit_file`、`search_files`、`find_files`),MCP 客户端没有自带时可用。

## 适配器

splashshell 内置 **21 个适配器**——4 个 shell、14 个语言 REPL、3 个调试器——全部以 YAML 声明式定义,由共享的 worker 运行时驱动。用 `start_console shell=<name>` 启动任意一个,同样的 OSC 633 命令生命周期跟踪、会话持久化、超时缓存、自动路由原样生效。

**Shell(4)**——pwsh / powershell、bash、zsh、cmd

**REPL(14)**
- **通用语言**:Python、Node.js、Bun(TypeScript)、Deno(TypeScript)、Lua
- **Lisp**:Racket、CCL / ABCL / SBCL(Common Lisp)、Babashka(`bb`,Clojure)
- **JVM**:jshell(Java)、groovysh(Apache Groovy)
- **其他**:F# Interactive(fsi)、SQLite3

**node、python、bun** 的 REPL 适配器会把命令历史分别持久化到 `~/.node_repl_history`、`~/.python_history`、`~/.bun_repl_history`,方向键上翻跨会话存活——PTY 注入的 AI 命令也在内,而原生 readline 路径从不记录这些。

**调试器(3)**——pdb(Python)、perldb(Perl `perl -d`)、jdb(Java)——通过统一的 `commands.debugger` 词汇表驱动(step_in / step_over / step_out / continue / print / dump / backtrace / source_list / locals / breakpoint_set / ...),AI agent 用同一套操作名驱动任何调试器,不管底层语法是 `s`、`step` 还是别的。

适配器框架见 [adapters/SCHEMA.md](adapters/SCHEMA.md)。自定义适配器可放进 `~/.splashshell/adapters/*.yaml`,但 schema 仍在向 v1 冻结迭代,目前更稳的做法是把新增上游化。

### 用户自定义适配器目录

外部适配器目录默认是 `~/.splashshell/adapters/`(Windows 上 `%USERPROFILE%\.splashshell\adapters`),同名 YAML 覆盖内嵌适配器,无需重新构建。可整体改指到别的目录,两选一:

- 环境变量 `SPLASHSHELL_ADAPTERS_DIR`(proxy 启动前设置;proxy 会把解析到的目录显式传给 worker 控制台,两边始终一致)
- CLI 参数 `--adapters-dir <path>`(单次运行,适合测试:`splashshell --list-adapters --adapters-dir <path>`)

优先级:`--adapters-dir` > `SPLASHSHELL_ADAPTERS_DIR` > 默认目录。

**REPL 预加载示例**——外部覆盖 YAML 里给 `process.env` 加一条 `SPLASHSHELL_PRELOAD`,集成脚本会在首个提示符前把列出的模块导入会话命名空间(逗号分隔,`module [as alias]` 形式;**只接受模块名,不是任意代码**;点分子模块绑定子模块本身,`scipy.stats as st` 绑的是 `scipy.stats`):

```yaml
process:
  inherit_environment: true
  env:
    SPLASHSHELL_PRELOAD: "polars as pl, pandas as pd"
```

四家运行时同机制:**python**(`importlib.import_module` 进 REPL 命名空间)、**node / bun**(`require()` 绑到 REPL context,bun 的 require 还会转译 TS 包)、**pwsh**(`Import-Module` 进会话——Az.* 模块组预载后,首条 AI cmdlet 不再付 30–70 秒冷导入)。**jshell** 无集成脚本,预载走纯 YAML:`process.env` 设 `CLASSPATH` 指向依赖 jar 目录,必要时覆盖 `command_template` 加 `-classpath`。

预载失败(模块未装)只打一条 stderr 提示,REPL 照常启动。改预载列表 = 改这一行 YAML,不碰集成脚本、不重编译。若 `SPLASHSHELL_ADAPTERS_DIR` 指向的目录不存在,启动时打一行 WARNING 提示,然后只用内嵌适配器。

## 多 shell 行为

每台控制台各自跟踪自己的 cwd。活动控制台忙时,AI 自动路由到同 shell 家族的兄弟控制台——起在源控制台的 cwd 上——下一条命令立刻执行。终端里手动 `cd` 会被检测到,AI 在错误的位置跑错误命令之前会先收到警告。

### 可靠性特性

- **控制台回收**:控制台活得比父 MCP 进程长——AI 客户端重启不丢已加载的模块和变量
- **cwd 漂移检测**:终端里手动 `cd` 会触发确认警告,AI 不会默默在错误目录干活
- **子 agent 隔离**:并行的 AI agent 各有各的控制台,零交叉污染
- **PowerShell 多行**:heredoc、`foreach`、`try`/`catch`、嵌套 scriptblock 全部通过 tempfile 点源执行

<details>
<summary>完整路由矩阵</summary>

| 场景 | 行为 |
|---|---|
| 新 shell 的首次 execute | 自动起控制台;带警告,让你先确认 cwd 再重发 |
| 活动控制台匹配请求的 shell | 立即执行 |
| 活动控制台忙,请求同一 shell | 自动在**源控制台的 cwd** 上起兄弟控制台,立即执行 |
| 切换到同 shell 待机台 | 先单独跑一条 `cd`(带针对期望目录的显式失败检查),命令落在源 cwd,再原样执行 AI 的管线 |
| 切换到不同 shell | 警告确认 cwd(跨 shell 路径翻译未实现) |
| 用户在活动控制台手动 `cd` | 警告,AI 下一条命令前先核对新 cwd |

</details>

## 工作原理

splashshell 以 stdio MCP 服务器运行。AI 调用 `start_console` 时,splashshell 以 `--console` 模式把自己再启动一份作为 ConPTY worker,在真实的 Windows 控制台窗口里托管实际的 shell(cmd.exe、pwsh.exe、bash.exe)。父进程通过命名管道流式传输 stdin/stdout,注入 [OSC 633 shell integration](https://code.visualstudio.com/docs/terminal/shell-integration) 脚本(VS Code 同款协议)来发出显式的命令生命周期标记,再解析这些标记来切分命令输出、跟踪 cwd、捕获退出码——不用输出静默启发式,不用提示符字符串猜测。

<details>
<summary>架构图</summary>

```mermaid
graph TB
    Client["MCP 客户端<br/>(Claude Code 等)"]

    subgraph Proxy["splashshell proxy (stdio MCP 服务器)"]
        CM["Console Manager<br/>(cwd 跟踪、回收、<br/>缓存排空、切换)"]
        Tools["list_shells<br/>start_console<br/>execute_command<br/>wait_for_completion<br/>peek_console / send_input<br/>read_file / write_file / edit_file<br/>search_files / find_files"]
    end

    subgraph Consoles["可见控制台窗口(每个跑一个 splashshell --console)"]
        subgraph C1["#9876 Sapphire (bash)"]
            PTY1["ConPTY + bash<br/>(+ OSC 633)"]
        end
        subgraph C2["#5432 Cobalt (pwsh)"]
            PTY2["ConPTY + pwsh<br/>(+ OSC 633)"]
        end
        subgraph C3["#1234 Topaz (cmd)"]
            PTY3["ConPTY + cmd.exe<br/>(+ OSC 633 via PROMPT)"]
        end
    end

    User["用户"] -- "键盘" --> C1
    User -- "键盘" --> C2
    User -- "键盘" --> C3
    Client -- "stdio" --> Proxy
    CM -- "命名管道" --> C1
    CM -- "命名管道" --> C2
    CM -- "命名管道" --> C3
    CM -. "忙时自动切换" .-> C1
    CM -. "shell 路由" .-> C2
```

</details>

## 从源码构建

```bash
git clone https://github.com/raystyle/SplashShell.git
cd SplashShell
dotnet publish -c Release -r win-x64 -o ./dist
```

csproj 设了 `PublishAot=true`,发布产物是 NativeAOT 单文件 exe,无 .NET 运行时依赖。产物为 `./dist/splashshell.exe`(约 15 MB)——把 MCP 配置指向它的绝对路径,见[安装与部署](#安装与部署)。

> [!NOTE]
> 这是 [yotsuda/SplashShell](https://github.com/yotsuda/SplashShell) 的 **raystyle fork**。fork 版本带 `-ray.N` 后缀,仅以**源码构建二进制**分发——跑 `dotnet publish`(或 `Build.ps1`,它会处理 NativeAOT 链接在 Windows 上需要的 vswhere PATH 问题),把 MCP 配置指向产出的 `splashshell.exe`。上游另发布 npm 包(`splashshell` + `@ytsuda/splashshell-{win32-x64,linux-x64,darwin-arm64}`);本 fork 一个都不发,也不推 `v*` tag,`npm/` 和 `.github/workflows/release.yml` 保持上游原样以维持 merge 干净。fork 独有改动记在 [CHANGELOG.md](CHANGELOG.md) 的 `-ray.N` 条目下。

## 平台支持

**Windows** 是主目标(ConPTY + 命名管道,完整测试)。

**Linux / macOS** 通过同一套适配器框架可用:forkpty(`posix_spawn` + `POSIX_SPAWN_SETSID`)开 PTY,可见终端窗口在 Linux 上经 `$TERMINAL`(依次尝试 `gnome-terminal` / `konsole` / `xfce4-terminal` / `mate-terminal` / `alacritty` / `kitty` / `foot` / `xterm`)打开,macOS 用 `Terminal.app`。对 bash、pwsh、python 的 `start_console` 与 `execute_command` 往返干净;shell integration(OSC 633)三者全部生效。交互式渲染的遗留缺口见下方已知限制。

## 调试

每个 splashshell worker 进程按会话写日志:Windows 上是 `%TEMP%\splashshell-worker-{PID}.log`(Unix 上是等价临时目录)。它捕获 AI 命令期间的原始 PTY 字节、适配器层事件(OSC 标记、正则提示符匹配、续行转义)以及每次 `send_input` 调用——足以复原 shell 看到了什么、splashshell 做了什么响应。文件名里的 PID 与控制台显示名中的编号一致(如 `#41456 Peony` → `splashshell-worker-41456.log`),哪台控制台行为异常可直接读它的日志。

适配器开发另有两个无需 MCP 客户端的 CLI 模式:`splashshell --list-adapters` 打印注册表状态,`splashshell --adapter-tests` 对真实解释器跑各适配器声明的契约测试。

## 已知限制

- **cmd.exe 退出码恒为 0**——cmd 的 `PROMPT` 显示时无法展开 `%ERRORLEVEL%`,AI 命令显示为 `Finished (exit code unavailable)`。需要退出码的工作请用 `pwsh` 或 `bash`。
- **pwsh 会话内不要 `Remove-Module PSReadLine -Force`**——PSReadLine 的后台读线程在模块卸载后仍存活并抢占控制台输入,下一条 AI 命令会挂死。不可恢复。
- **Linux / macOS:AI 命令后的交互式渲染可能漂移。** Unix 上 splashshell 与托管 shell 之间没有进程内虚拟终端模拟器——转发是字节级的。DSR 光标位置应答由适配器已知提示符形状伪造,精度足以让 shell 接受键入输入、AI 命令正确捕获输出(bash / pwsh / python 矩阵通过),但不足以在大输出之后保持 PSReadLine 的历史回翻或 bash readline 的提示符重绘与物理光标完全对齐。完整 VT 模拟器层在后续计划中。

## 迁移

若用过上游 npm 包,从这里迁过来:上游项目 v0.1.0–v0.5.0 以 `splashshell` 之名上 npm,v0.7.0 改名 `@ytsuda/splash`,v0.8.0–v0.14.1 叫 `@ytsuda/ripple`,v0.15.0 改回 `splashshell`。本 fork 一个都不用——按[安装与部署](#安装与部署)构建二进制并把 MCP 配置指向它(清理旧包:`npm rm -g splashshell` / `@ytsuda/ripple` / `@ytsuda/splash`)。自定义适配器从 `~/.ripple/adapters` 挪到 `~/.splashshell/adapters`;改名期构建的旧控制台与新版互不可见。

## 许可证

MIT。发布说明见 [CHANGELOG.md](CHANGELOG.md)。
