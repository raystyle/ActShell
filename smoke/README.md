# CodeAct 冒烟测试矩阵

五运行时 × 出名第三方库的**可复跑**冒烟矩阵:每家一个外部覆盖 YAML(预载 env + smoke `tests:`),跑法一条命令。

## 矩阵内容

| 运行时 | 预载库 | 冒烟断言 | 依赖安装 |
|---|---|---|---|
| python | polars, rich | rich 表格渲染、polars lazy group_by/agg/sort | `pip install rich` + polars |
| node | lodash, dayjs | lodash chain+sum、dayjs 日期格式化 | `npm i -g lodash dayjs` |
| bun | zod | zod safeParse 正/负例 | `bun add -g zod` |
| pwsh | Pester | 写盘 .Tests.ps1 → Invoke-Pester → PassedCount | `Install-Module Pester -Scope CurrentUser` |
| jshell | —(纯 YAML:`CLASSPATH` env) | 序列化流 magic `ACED0005` 特征识别、ysoserial 核心 roundtrip、无害 readObject gadget 机制演示 | 最小 ysoserial-core.jar(见下) |

## 复跑

```bash
# 全矩阵(在本仓库根)
SPLASHSHELL_ADAPTERS_DIR=smoke dist/splashshell.exe --adapter-tests --only python
SPLASHSHELL_ADAPTERS_DIR=smoke dist/splashshell.exe --adapter-tests --only node
SPLASHSHELL_ADAPTERS_DIR=smoke dist/splashshell.exe --adapter-tests --only bun
SPLASHSHELL_ADAPTERS_DIR=smoke dist/splashshell.exe --adapter-tests --only pwsh
SPLASHSHELL_ADAPTERS_DIR=smoke dist/splashshell.exe --adapter-tests --only jshell
```

逐台机器:先按上表装库,再复制 `smoke/*.yaml` 到 `~/.splashshell/adapters/`(或用 `SPLASHSHELL_ADAPTERS_DIR` 直指本目录),复跑同命令。

## 跨平台注意(Windows / lan-ubuntu / lan-mac)

- **NODE_PATH 段是 Windows 路径**(`C:/Users/ray/...`):Unix 机器复制后改成本机的全局 node_modules(node: `npm root -g`;bun: `~/.bun/install/global/node_modules`),或删掉 NODE_PATH 行改为在 REPL 的 cwd 附近装 node_modules。
- node/bun 的 `require` 不解析全局目录——NODE_PATH 是让全局包可预载的关键;python(pip 用户区)与 pwsh(PSModulePath)原生支持用户级全局,无此差异。
- bun 预载别名是 `zod as z`(测试引用 `z`);node 的 dayjs 断言匹配 REPL 带引号的回显(`^'2026-12-07'$`)。
- Pester 6 要求从**已保存文件**跑 Describe(splashshell 的多行 AI 命令走 tempfile/编码 scriptblock,属"未保存"上下文)——smoke 断言的形态就是写真实 .Tests.ps1 再 Invoke-Pester,这正是 AI 实际用 Pester 的形态。Unix pwsh 无 `$env:TEMP`,断言里用 `[System.IO.Path]::GetTempPath()` 跨平台取临时目录。
- 基线(2026-12-07,本机 Windows 11):python 8/8、node 7/7、bun 8/8、pwsh 10/10。
- 基线(2026-12-08,lan-ubuntu / lan-linux,SSH 无 GUI):unix 上 `--adapter-tests` 已解禁(8c061ae,测试 worker 走无头直启,不需要终端/X/桌面),python 8/8、node 7/8、bun 8/8、pwsh 10/10(lan-linux);python 在 lan-ubuntu 8/8。
- **Unix pwsh 冒烟断言注意**:worker 是干净环境,`$env:TEMP` 在 Linux/macOS 的 pwsh 里不设——断言一律用 `[System.IO.Path]::GetTempPath()`(须括号包裹,方法调用在参数位必须 `([System.IO.Path]::GetTempPath())` 形);`cmd /c exit 7` 类原生退出测试须分支 `if ($IsWindows) { cmd ... } else { sh -c "exit 7" }`。

## 跨机部署(Unix)实测注记(2026-12-07,lan-ubuntu / lan-mac)

三侧统一的 runtime 标准裁定(harness-plugins 主持,2026-12-07)在 splashshell 部署面的落点:

- **npm 用户级 prefix 采纳**:`~/.npm-global`(`npm config set prefix` + PATH 接线)是 agent 运行基线——无 sudo,`sudo -n` 不可假设;系统 `/usr/lib/node_modules` 只留发行版自带面。Unix 机的 NODE_PATH 指向用户级 prefix 下的 node_modules。
- **macOS AppleEvent 是硬边界,不是 bug**:SSH 会话无 GUI 会话授权,驱动 Terminal.app 开窗报 -1712(AppleEvent 超时)。splashshell 在 mac 上需要可见控制台时,必须在**桌面登录会话**跑(如 herdr 常驻本地终端 + hc 远控),不假设 SSH 开窗。
- **dotnet 用户级 tarball 是官方源基准的例外条款**:官方不发布 SDK 的包管理器源(只有 runtime),`~/.dotnet` tarball 即官方形态。
- **Unix 上 `--adapter-tests` 整体 SKIP**(上游只实现了 Windows worker 路径):Unix 冒烟走 MCP stdio 直连驱动(见本机 smoke-drive 形态),或上游化该 runner 的 Unix 路径。
- **桌面机的 SSH 会话无 DISPLAY**:`$DISPLAY` 空不代表 headless——显式 `DISPLAY=:0`(或 Xvfb)可让终端模拟器在真实/虚拟 X 会话里开窗。
- **PEP 668 管制的系统 python**:python 腿用 `uv venv`(用户级、uv 自管解释器)并在外部覆盖 YAML 的 `executable_candidates` 首位注入 venv 解释器绝对路径——适配器不依赖激活态。

## jshell / ysoserial 防御性测试

jshell 冒烟采用 **frohoff/ysoserial(9.1k★)的核心原语**做防御性反序列化研究:只编译其 `Serializer.java`/`Deserializer.java`(纯 ObjectOutputStream/ObjectInputStream 封装,MIT)为最小 jar,不放 gadget 链依赖、不生成对外部目标的攻击载荷。三个断言全是防御视角:

1. **结构识别**:序列化产物以 `ACED0005` 开头——不受信输入流的首4字节特征,是 Java 反序列化入口检测的基础签名
2. **roundtrip**:核心序列化/反序列化原语在 jshell CLASSPATH 下可用
3. **机制演示**:自制无害 `Serializable` 的 `readObject` 在 `readObject()` 反序列化时被触发(`GADGET-RAN`)——即 ysoserial 全部 gadget 链的底层机制,用自写类安全复现

构建 jar(每台机器一次;代码源:https://github.com/frohoff/ysoserial master):

```bash
git clone --depth 1 https://github.com/frohoff/ysoserial.git /tmp/ysoserial
cd /tmp/ysoserial/src/main/java/ysoserial
javac -d build Serializer.java Deserializer.java
mkdir -p ~/AppData/Local/splashshell-deps/ysoserial   # Unix: ~/.local/share/splashshell-deps/ysoserial
jar cf ~/AppData/Local/splashshell-deps/ysoserial/ysoserial-core.jar -C build .
```

然后按本机路径改 `smoke/jshell.yaml` 的 `CLASSPATH`(jshell 直接读该环境变量,覆盖保持纯 YAML)。

已知坑(矩阵开发中实证):jshell 片段类定义在 jshell 类加载器里,`ObjectInputStream` 默认 `resolveClass` 走 app loader 解析不到——机制演示的 eval 用自定义 `resolveClass` 挂 `G.class.getClassLoader()` 解决;这也是反序列化类加载边界研究的活例子。
