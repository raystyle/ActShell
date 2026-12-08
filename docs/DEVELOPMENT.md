# 开发与测试

面向 splashshell 的贡献者与适配器开发者。安装部署见 [README.md](../README.md)。

## 构建

| 平台 | 命令 |
|---|---|
| Windows x64 | `dotnet publish -c Release -r win-x64 -o ./dist`(裸命令缺 MSVC 时用 `.\Build.ps1`,自动补 vswhere) |
| Linux x64 | `dotnet publish -c Release -r linux-x64 -o ./dist` |
| macOS arm64 | `dotnet publish -c Release -r osx-arm64 -o ./dist` |

产物为 NativeAOT 单文件二进制,零运行时依赖。csproj 设 `PublishAot=true`。

## 测试

三层测试,全部一条命令、无需 MCP 客户端:

### 1. 单元测试

```bash
dist/splashshell --test
```

基线:Windows 85/85(含适配器加载、OSC 解析、路由矩阵、文件工具等)。

### 2. 适配器契约测试

```bash
dist/splashshell --adapter-tests [--only <name>]
dist/splashshell --probe-adapters    # 轻量探针,只跑 probe.eval
dist/splashshell --list-adapters     # 打印注册表状态
```

对真实解释器跑各适配器 YAML 声明的 `tests:` 块。**Unix 上 headless 可跑**(8c061ae):测试 worker 无头直启,不需要终端模拟器 / X / GUI / 桌面会话——CI 和纯 SSH 机器直接跑。这是 Unix PTY bug 曾躲过的环境,现在有测试门把守。

FAIL 时原因行打印在 FAIL 之上(launch 失败 / pipe 超时 / busy / 输出不匹配),`--only <name>` 过滤单适配器。

### 3. CodeAct 冒烟矩阵

[smoke/](../smoke/) 目录:每运行时一个外部覆盖 YAML(`SPLASHSHELL_PRELOAD` 预载 + smoke 断言),验证"适配器 + 真实第三方库"的端到端链路。

```bash
SPLASHSHELL_ADAPTERS_DIR=~/smoke-remote dist/splashshell --adapter-tests --only python
```

**新机器本地化清单**(从 `smoke/*.yaml` 拷出后按机器改):

1. **python**:venv 解释器绝对路径注入 `executable_candidates` 首位(推荐 `uv venv ~/.ai-venv --python 3.12`;Unix 系统 python 受 PEP 668 管制,mac 系统 python 是 Xcode 3.9.6 + libedit,PTY 交互异常,都别直接用);Unix 上两处 `line_ending: "\r"` 改 `"\n"`。
2. **node / bun**:`NODE_PATH` 改本机全局 node_modules(node `npm root -g`;bun `~/.bun/install/global/node_modules`)——`require` 不解析全局目录,NODE_PATH 是全局包预载的关键。
3. **pwsh**:`$env:TEMP` 断言改括号包裹的 `[System.IO.Path]::GetTempPath()`(Unix 干净环境无 TEMP;参数位裸方法调用是 PowerShell 语法错);`cmd /c exit 7` 类原生退出测试按 `$IsWindows` 分支(`sh -c "exit 7"` 兜底);`Get-Item C:\...` 类 Windows 盘符路径用 `/does-not-exist` 类 POSIX 路径替代。
4. **jshell**:CLASSPATH 指向 ysoserial-core.jar(构建步骤见 [smoke/README.md](../smoke/README.md))。

**已验证基线**(2026-12-08,origin master @ c64d8e0):

| 机器 | 环境 | 结果 |
|---|---|---|
| Windows 11 | 桌面 | unit 85/85;python 8、node 7、bun 8、pwsh 10、jshell 8 全绿 |
| lan-ubuntu | 桌面 + SSH headless | 33/33 headless |
| lan-linux | 纯 SSH 无 GUI | 33/33 headless |
| lan-mac | Terminal.app + launchctl asuser headless | 40/40 headless(python 8 + node 7 + bun 8 + pwsh 17) |

### 验收要点

- 新控制台首次 `execute_command` 被 first-use 保护拒绝(报告 live cwd 后要求重发)——设计行为,重发即执行。
- worker 日志按控制台 PID 落盘(`%TEMP%/splashshell-worker-{PID}.log`,Unix 等价临时目录),含原始 PTY 字节(RAW 行)——排查任何适配器问题先读它。
- macOS 诊断三件套:`sample <pid>` 看栈、`lsof -p <pid>` 看 fd 拓扑(master/slave 配对、ctty)、`ps -o tty=` 为 `??` 即无 controlling terminal 的直接信号。

## 调试

### Worker 日志

每个 worker 按会话写日志,捕获 AI 命令期间的原始 PTY 字节、适配器层事件(OSC 标记、正则提示符匹配、续行转义)及每次 `send_input` 调用。文件名 PID 与控制台显示名编号一致(`#41456 Peony` → `splashshell-worker-41456.log`)。

### CLI 模式

- `splashshell --list-adapters`——注册表状态(来源、解析路径、加载问题)
- `splashshell --adapter-tests [--only <name>]`——契约测试
- `splashshell --probe-adapters`——轻量探针
- `splashshell --adapters-dir <path>`——测试自定义适配器目录,不必改环境变量

### Unix 平台坑位速查(全部踩过)

| 坑 | 症状 | 对策 |
|---|---|---|
| POSIX_SPAWN 常量平台私有 | spawn attr 报 EINVAL/errno 0 | Linux 0x04/0x08/0x80;mac 0x04/0x08/0x400 + CLOEXEC_DEFAULT 0x4000;O_CLOEXEC Linux 0x80000 / mac 0x01000000 |
| posix_spawn file_actions open 不授予 ctty(mac) | child 持 slave 但 `ps` TTY `??`,BufferWidth 0,PSReadLine 首渲染崩 | mac 走 fork+setsid+TIOCSCTTY+dup2+execv 路径 |
| Unix readline 吞 sys.ps1 里的 ESC | 提示符裸漏 `]633;P;Cwd=` | OSC 走 out-of-band stdout 写,prompt 字符串只留可见文本 |
| execve 不搜 PATH | fork 路径裸名启动失败 exit 127 | fork 前 C# 侧按 envp 的 PATH 解析绝对路径 |
| 无 TERM 环境 | .NET 报 BufferWidth 0 | 启动器 export TERM;pwsh init 模板在 Import-Module PSReadLine 前设 TERM |
| 多线程 .NET fork SIGSEGV | e417c19 的原始问题 | fork/exec 之间只走 async-signal-safe 调用;信号面用 posix_spawnattr 或 fork 前屏蔽 |
| Wayland 桌面 SSH 开窗 | `Can't open display` | `DISPLAY=:0` + `XAUTHORITY`(mutter-Xwaylandauth);gnome-terminal 干净(vte 吞未知 OSC),裸 xterm 会把 OSC 载荷当正文 |
| macOS SSH 开窗 | AppleEvent -1712 | 硬边界;可见控制台走桌面会话,headless 测试不受影响 |

## 发布

fork 发布走 [fork-release.yml](../.github/workflows/fork-release.yml):推 `ray-v*` tag → CI 编译三平台 NativeAOT → 每平台先过 unit 测试 → 校验 tag 与 csproj `<Version>` 一致 → 抽 CHANGELOG 对应段做 release notes → GitHub Release 挂三个二进制。不发 npm、不签名(上游的 Azure 证书与 npm token 均不引用);上游风格的 `v*` tag 不会触发本管线。

发版步骤:

1. 更新 `splashshell.csproj` `<Version>`(如 `0.15.1-ray.2`)与 `CHANGELOG.md` 对应 `## [0.15.1-ray.2]` 段
2. commit + push
3. `git tag ray-v0.15.1-ray.2 && git push origin ray-v0.15.1-ray.2`
4. CI 跑完,Release 挂在 GitHub Releases 页
