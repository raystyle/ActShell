# ActShell — 面向 AI 协同驾驶的 REPL 共享 MCP

**一个真正保持会话存活的 REPL 共享 MCP 服务器。** Shell、Python、Node、Bun、调试器——凡是你会开一个 REPL 窗口的东西,actshell 都能让它在 MCP 工具调用之间持续存活,并且在真实的终端窗口里可见、可亲自输入。AI 看不到你输入的机密,你看得见 AI 跑的每条命令。

> [!NOTE]
> **ActShell**(CodeAct + Shell)——源自 [yotsuda/SplashShell](https://github.com/yotsuda/SplashShell) 的 raystyle fork,`0.16.0+`。fork 增强:bun 适配器、node/python/bun REPL 历史持久化、`ACTSHELL_PRELOAD` 四运行时预载、自定义适配器目录(`ACTSHELL_ADAPTERS_DIR` / `--adapters-dir`)、Unix PTY 四连修复(CLOEXEC/信号面/OSC/平台常量)、macOS fork+TIOCSCTTY 授予 ctty、Unix headless 测试解禁。**纯二进制 stdio 分发,不发布 npm 包**。

---

## 各平台 Runtime 矩阵

构建只需 .NET SDK;运行只需构建出的单文件二进制;适配器按需装对应解释器。

| 平台 | 构建工具链 | 产物 | 已验证环境 |
|---|---|---|---|
| **Windows x64** | .NET SDK 9+(Windows 上裸 `dotnet publish` 缺 MSVC 时用 `Build.ps1`,它自动补 vswhere 进 PATH) | `dist/actshell.exe`(~15 MB,NativeAOT 单文件) | Win11,ConPTY + 命名管道,主目标 |
| **Linux x64** | .NET SDK 9+(`~/.dotnet` 用户级即可) | `dist/actshell` | Ubuntu(桌面 + 纯 SSH 无 GUI headless 均验证) |
| **macOS arm64** | .NET SDK 9+(用户级 `~/.dotnet`) | `dist/actshell` | macOS 26,Terminal.app 桌面会话 + launchctl asuser headless 均验证 |

**适配器运行时(按用的适配器装,不装则该适配器显示 `not found in PATH`):**

| 适配器 | 运行时 | 三平台部署建议 |
|---|---|---|
| pwsh | PowerShell 7+ | Windows 装官方 MSI;Linux/mac 用户级 `~/.local/bin/pwsh` |
| bash / zsh / cmd | 系统自带 | Windows bash 用 Git Bash(MSYS2) |
| python | CPython 3.12+ | **Unix 走 uv**:`uv venv ~/.ai-venv --python 3.12` 后把 venv 解释器绝对路径写进适配器 `executable_candidates`(Unix 系统 python 受 PEP 668 管制;mac 系统 python 是 Xcode 3.9.6 + libedit,PTY 交互异常,勿用)。Windows 直接系统安装 |
| node | Node 22+ | Linux 用 NodeSource apt 包(herdr 侧基准);全局包装 lodash 等后需 `NODE_PATH` 指向 `npm root -g`(node 的 require 不解析全局目录) |
| bun | Bun 1.4+ | 官方安装器;全局包在 `~/.bun/install/global/node_modules`,预载同样靠 `NODE_PATH` |
| jshell | JDK 21+ | 三平台一致,`jshell` 在 PATH 即可 |
| pdb / jdb / perldb / 其余 REPL | 对应解释器 | 按需;详见 `list_shells` 输出 |

**Unix 平台注意(mac/Linux 特有行为,全部踩过并修过):**

- **macOS SSH 会话无法开可见终端窗口**(AppleEvent -1712 硬边界)。需要可见控制台时走桌面登录会话(或 `launchctl asuser` 提权到控制台用户);headless 测试路径不受影响。
- **Linux 桌面是 Wayland 时,SSH 里开窗需要 `DISPLAY=:0` + `XAUTHORITY`(mutter-Xwaylandauth 文件)**;终端模拟器用 gnome-terminal(vte 会静默吞掉未知 OSC,干净),裸 xterm 会把 OSC 633 载荷当正文吐出来。
- **Unix 无 GUI 环境跑 `--adapter-tests`**:完全不需要终端/X/桌面(见测试一节)。
- macOS 中文字体:Sarasa Mono SC(2:1 中英等宽)是终端渲染的正解。

---

## 安装与部署

### 1. 构建

```bash
git clone https://github.com/raystyle/ActShell.git
cd ActShell
dotnet publish -c Release -r win-x64 -o ./dist     # Linux: -r linux-x64;macOS: -r osx-arm64
```

产物是 NativeAOT 单文件二进制,零 .NET / node / npm 运行时依赖,直接就是 stdio MCP 服务器——链路里没有 node 启动器、没有包管理器。

### 2. 项目内加载测试

仓库根目录自带 [.mcp.json](.mcp.json),`command` 用相对路径指向 `dist/actshell`(`.exe`):在本仓库里起 Claude Code 会话即自动加载(首次请求批准项目级 MCP)。`dist/` 不入库,新 clone 必须先构建,否则 MCP 服务器起不来。

### 3. 部署到稳定路径并注册客户端

把二进制拷到仓库外的稳定目录(仓库重建不影响运行中的接入):

```bash
# Windows
mkdir "$env:LOCALAPPDATA\Programs\actshell-fork" -Force
Copy-Item .\dist\actshell.exe "$env:LOCALAPPDATA\Programs\actshell-fork\"
# Linux / macOS
mkdir -p ~/.local/bin && cp dist/actshell ~/.local/bin/
```

**Claude Code**(user 作用域;JSON 反斜杠转义):

```bash
claude mcp add-json splash -s user '{"command":"C:\\Users\\you\\AppData\\Local\\Programs\\actshell-fork\\actshell.exe"}'
```

<details>
<summary>Claude Desktop</summary>

`%APPDATA%\Claude\claude_desktop_config.json`:

```json
{ "mcpServers": { "splash": { "command": "C:\\Users\\you\\AppData\\Local\\Programs\\actshell-fork\\actshell.exe" } } }
```

</details>

<details>
<summary>OpenCode</summary>

```bash
opencode mcp add splash -- /绝对/路径/actshell
```

项目内 `opencode.json`:

```json
{ "mcp": { "splash": { "type": "local", "command": ["/绝对/路径/actshell"], "timeout": 180000 } } }
```

OpenCode 默认 60 秒掐断工具调用,必须设 `"timeout": 180000`(`execute_command` 上限 170 秒)。

</details>

### 4. 重建与升级

- `Build.ps1` / 重建会杀掉运行中的 actshell(MCP proxy 与 worker 控制台),进行中的会话断开——重启客户端会话即重连;控制台 worker 独立存活,REPL 状态不丢(孤儿管道 re-claim)。
- 升级稳定路径:构建 → 停旧进程 → 拷贝覆盖(运行中的 exe 被锁,直接覆盖失败)。
- **预编译二进制**:推 `act-v*` tag 触发 CI(fork-release.yml)在 GitHub Releases 挂三平台产物,也可从 [Releases 页](https://github.com/raystyle/ActShell/releases)直接下载。

> 构建、三层测试(单元 / 适配器契约 / CodeAct 冒烟矩阵)、Unix 平台坑位速查、发布流程——见 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)。

---

## 适配器与配置

内置 **21 个适配器**(4 shell + 14 REPL + 3 调试器),全部 YAML 声明式。**node/python/bun** 的历史分别持久化到 `~/.node_repl_history` / `~/.python_history` / `~/.bun_repl_history`(PTY 注入的 AI 命令也在内)。

**REPL 预加载**——外部覆盖 YAML 的 `process.env` 加一条,不改脚本不重编译:

```yaml
process:
  inherit_environment: true
  env:
    ACTSHELL_PRELOAD: "polars as pl, pandas as pd"
```

四家运行时同机制:python(`import_module`)、node/bun(`require()` 绑 REPL context)、pwsh(`Import-Module`,Az.* 预载免 30–70 秒冷导入)。jshell 走纯 YAML(CLASSPATH)。

**预加载规则**:逗号分隔,`module [as alias]` 形式;**只接受模块名,不是任意代码**;点分子模块绑定子模块本身(`scipy.stats as st` 绑 `scipy.stats`);失败(未装)只打 stderr 提示,REPL 照常启动。

**自定义适配器目录**:`~/.actshell/adapters/`(Windows 上 `%USERPROFILE%\.actshell\adapters`),同名 YAML 覆盖内嵌适配器,无需重编译。可整体改指:

- 环境变量 `ACTSHELL_ADAPTERS_DIR`(proxy 会显式传给 worker,两边一致)
- CLI 参数 `--adapters-dir <path>`(单次测试)

优先级:`--adapters-dir` > `ACTSHELL_ADAPTERS_DIR` > 默认。目录缺失打一行 WARNING 后回退内嵌。

**覆盖示例(python + polars 预载)**:`~/.actshell/adapters/python.yaml` 的 `process` 段:

```yaml
process:
  executable_candidates:
    - /home/you/.ai-venv/bin/python    # Unix venv 首位(可选)
  inherit_environment: true
  env:
    ACTSHELL_PRELOAD: "polars as pl"
```

适配器 schema 全量见 [adapters/SCHEMA.md](adapters/SCHEMA.md)。

## 工具面

`list_shells`(枚举适配器+解析路径)、`start_console`(开可见窗口)、`execute_command`(必须指定 `shell`,超时缓存给 `wait_for_completion`)、`peek_console`(读屏快照)、`send_input`(向繁忙控制台发原始按键)+ Claude Code 兼容文件原语。调试器适配器(pdb/perldb/jdb)走统一 `commands.debugger` 词汇表。

## 已知限制

- **cmd.exe 退出码恒 0**(PROMPT 无法展开 ERRORLEVEL)——需要退出码用 pwsh/bash。
- **pwsh 会话内不要 `Remove-Module PSReadLine -Force`**——后台读线程抢输入,下一条 AI 命令挂死。
- **Unix 交互式渲染可能漂移**:无进程内 VT 模拟器,转发是字节级;大输出后 PSReadLine 历史回翻可能与物理光标不完全对齐(输出捕获与命令执行不受影响)。

## 上游关系

上游是 [yotsuda/SplashShell](https://github.com/yotsuda/SplashShell);fork 独有改动记在 [CHANGELOG.md](CHANGELOG.md)(历史 `-ray.N` 条目,`0.16.0` 起 ActShell 条目)。`npm/` 打包与上游 `release.yml`(Azure 签名 + npm 发布)已随改名移除——本仓库只走二进制 + GitHub Release。从上游 npm 包迁移:直接按上文构建部署即可(旧包 `npm rm -g splashshell` 清理);旧 `~/.splashshell/adapters/` 自定义 YAML 移到 `~/.actshell/adapters/`。

## 许可证

MIT。
