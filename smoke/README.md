# CodeAct 冒烟测试矩阵

五运行时 × 出名第三方库的**可复跑**冒烟矩阵:每家一个外部覆盖 YAML(预载 env + smoke `tests:`),跑法一条命令。

## 矩阵内容

| 运行时 | 预载库 | 冒烟断言 | 依赖安装 |
|---|---|---|---|
| python | polars, rich | rich 表格渲染、polars lazy group_by/agg/sort | `pip install rich` + polars |
| node | lodash, dayjs | lodash chain+sum、dayjs 日期格式化 | `npm i -g lodash dayjs` |
| bun | zod | zod safeParse 正/负例 | `bun add -g zod` |
| pwsh | Pester | 写盘 .Tests.ps1 → Invoke-Pester → PassedCount | `Install-Module Pester -Scope CurrentUser` |
| jshell | —(纯 YAML:CLASSPATH) | —(无契约冒烟,本机未装依赖 jar) | 手动放 jar + 自定义覆盖 |

## 复跑

```bash
# 全矩阵(在本仓库根)
SPLASHSHELL_ADAPTERS_DIR=smoke dist/splashshell.exe --adapter-tests --only python
SPLASHSHELL_ADAPTERS_DIR=smoke dist/splashshell.exe --adapter-tests --only node
SPLASHSHELL_ADAPTERS_DIR=smoke dist/splashshell.exe --adapter-tests --only bun
SPLASHSHELL_ADAPTERS_DIR=smoke dist/splashshell.exe --adapter-tests --only pwsh
```

逐台机器:先按上表装库,再复制 `smoke/*.yaml` 到 `~/.splashshell/adapters/`(或用 `SPLASHSHELL_ADAPTERS_DIR` 直指本目录),复跑同命令。

## 跨平台注意(Windows / lan-ubuntu / lan-mac)

- **NODE_PATH 段是 Windows 路径**(`C:/Users/ray/...`):Unix 机器复制后改成本机的全局 node_modules(node: `npm root -g`;bun: `~/.bun/install/global/node_modules`),或删掉 NODE_PATH 行改为在 REPL 的 cwd 附近装 node_modules。
- node/bun 的 `require` 不解析全局目录——NODE_PATH 是让全局包可预载的关键;python(pip 用户区)与 pwsh(PSModulePath)原生支持用户级全局,无此差异。
- bun 预载别名是 `zod as z`(测试引用 `z`);node 的 dayjs 断言匹配 REPL 带引号的回显(`^'2026-12-07'$`)。
- Pester 6 要求从**已保存文件**跑 Describe(splashshell 的多行 AI 命令走 tempfile/编码 scriptblock,属"未保存"上下文)——smoke 断言的形态就是写真实 .Tests.ps1 再 Invoke-Pester,这正是 AI 实际用 Pester 的形态。
- 基线(2026-12-07,本机 Windows 11):python 8/8、node 7/7、bun 8/8、pwsh 10/10。
