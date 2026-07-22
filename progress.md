# 自动编码进度

- 设计文档：`spec.md`
- 验收基线：`.codex/skills/autocode-from-spec/references/stage-verification.md`
- 当前阶段：阶段 2
- 整体状态：进行中
- 更新时间：2026-07-23 01:37 +08:00

## 阶段总览

| 阶段 | 实现状态 | 自动验证 | 真实演示 | 阶段结论 |
|---|---|---|---|---|
| 1. ReAct | 已实现 | 已通过 | 贪吃蛇自动演示 150 步后正常退出 | 已完成 |
| 2. LangGraph | 未开始 | 未运行 | 未运行 | 未开始 |
| 3. MultiAgent | 未开始 | 未运行 | 未运行 | 未开始 |
| 4. Context Engineering | 未开始 | 未运行 | 未运行 | 未开始 |
| 5. Harness Engineering | 未开始 | 未运行 | 未运行 | 未开始 |
| 6. Claw TUI | 未开始 | 未运行 | 未运行 | 未开始 |

## 阶段 1：ReAct 基础功能

### 设计目标

让真实 LLM 通过 ReAct 循环在隔离工作区创建文件、执行命令，并根据工具结果给出最终回答。

### 验收清单

- [x] 工作区路径逃逸防护和默认 workspace 创建。
- [x] FileRead、FileWrite、FileEdit、Grep、Bash 五个工具可用。
- [x] 模型工厂、工具绑定、ReAct 循环、最大循环次数和 CLI 已实现。
- [x] 自动测试通过：`uv run pytest -q --basetemp=.pytest-tmp-final`，9 项通过。
- [x] CLI 和锁文件检查通过：`uv run nonoclaw --help`、`uv lock --check`。
- [x] DeepSeek 最小实机链路通过：创建/读取 `hello.py`，执行输出 `STAGE1_OK`，退出码 0。
- [x] 按 spec 运行贪吃蛇演示：`uv run nonoclaw "帮我创建一个简易的贪吃蛇游戏代码，并执行出来给我看" -w ./workspace`。
- [x] 确认游戏产物位于 `./workspace`、执行成功、最终回答包含文件与命令结果。

### 验证证据

- 测试结果：`7 passed in 2.23s`。
- 最小实机工作区：`.nonoclaw/workspaces/stage1-deepseek-smoke/hello.py`。
- 最小实机输出：`STAGE1_OK`，退出码 0。
- 贪吃蛇首次产物：`workspace/snake_game.py`，`uv run python -m py_compile workspace/snake_game.py` 通过。
- 贪吃蛇首次演示失败：DeepSeek 使用 `python3/which/ls` 等 Linux 命令，在 Windows 返回 9009，并耗尽 10 次循环。
- 贪吃蛇第二次演示：平台命令已修复；自动模式实际运行 20 秒并返回退出码 0，随后模型又启动交互模式，命令超时并耗尽循环，CLI 正确返回退出码 1。
- 第二次演示结束后未残留贪吃蛇进程，`uv run python -m py_compile workspace/snake_game.py` 仍通过。
- 贪吃蛇第三次演示：模型正确使用 `python snake_game.py --demo`，未启动交互模式；但 Windows 子进程使用 GBK，emoji 输出崩溃并浪费修复循环，后续 Pygame 初始化修复尚未重试即耗尽 10 次循环，CLI 返回 1。
- 第三次演示结束后未残留贪吃蛇进程，`uv run python -m py_compile workspace/snake_game.py` 通过。
- Bash 子进程 UTF-8 回归测试通过，完整测试结果为 `9 passed in 2.43s`。
- 贪吃蛇第四次演示退出码 0：DeepSeek 创建 `workspace/snake_game.py`，执行 `python snake_game.py auto`，输出“自动演示模式启动！将在150步后自动退出...”，随后给出文件和运行命令总结。
- 独立检查：`uv run python -m py_compile workspace/snake_game.py`、`uv run nonoclaw --help`、`uv lock --check` 全部通过，结束后无 NonoClaw Python 进程残留。

### 下一步

阶段 1 已完成。进入阶段 2，先实现并测试图状态、Todo、验证结果和消息合并。

## 阶段 2：LangGraph 规划、执行、验证

### 设计目标

实现 `Planner -> Actor -> Verifier` 图，支持结构化计划、验收标准、失败重试和最终结论。

### 验收清单

- [ ] 图状态、Todo、验证结果和消息合并已实现并测试。
- [ ] planner、actor、verifier、final 节点和条件路由已实现并测试。
- [ ] 只读验证、失败重试和 `max_attempts` 上限已验证。
- [ ] Fake Model 完整图集成测试通过。
- [ ] Game of Life TDD 真实演示通过。

## 阶段 3：MultiAgent 专家协作

### 设计目标

由 Planner 调度 searchAgent 和 codeAgent，通过 Handoff 完成搜索、实现和验证。

### 验收清单

- [ ] WebSearch、两个专家 Agent、Supervisor 工具和状态结构已实现。
- [ ] 工具权限边界、Handoff、来源去重和 TODO 更新测试通过。
- [ ] 真实 Tavily 搜索成功。
- [ ] 阿米娅 HTML 演示通过，文件含至少两个有效来源链接。

## 阶段 4：Context Engineering

### 设计目标

用分层 Memory、Notepad、上下文监控和压缩支持长程任务连续执行。

### 验收清单

- [ ] 三层 Memory、Notepad 和 History Summary 已实现。
- [ ] token 估算、监控、压缩、fallback 和路由测试通过。
- [ ] 低阈值真实任务触发至少一次压缩。
- [ ] 压缩后能继续任务，持久文件和关键上下文均保留。

## 阶段 5：Harness Engineering

### 设计目标

实现人工审批、Checkpoint 恢复和 Trace 追踪，保证执行安全、可恢复、可观察。

### 验收清单

- [ ] 风险分类及 `inline/auto/deny` 三模式测试通过。
- [ ] `light/strict/off` Checkpoint、保存和恢复测试通过。
- [ ] Trace 三个文件及统计测试通过。
- [ ] 真实审批、中断、恢复和 Trace 演示通过。

## 阶段 6：Claw TUI 与多轮会话

### 设计目标

实现聊天/工作流路由、多轮 Session 和可视化 Textual TUI。

### 验收清单

- [ ] Intent Router 阈值、回退和入口图测试通过。
- [ ] Session 持久化、上下文截断和多轮流测试通过。
- [ ] TUI 事件渲染和审批交互的 Pilot 测试通过。
- [ ] 聊天、编码、上下文续接和审批的真实 TUI 演示通过。

## 本次执行

- 目标：完成阶段 1 的贪吃蛇真实 LLM 演示。
- 结果：阶段 1 的实现、自动验证和真实演示均已通过，阶段结论为“已完成”。
- 涉及文件：`.gitignore`、`progress.md`、`src/nonoclaw/core/agent.py`、`src/nonoclaw/cli/app.py`、`src/nonoclaw/tools/bash_tool.py`、`tests/test_agent.py`、`tests/test_cli.py`、`tests/test_tools.py`；运行时产物位于 `workspace/snake_game.py`。
- 验证：聚焦测试 `1 passed`，全量测试 `9 passed in 2.43s`；CLI、锁文件和产物编译检查通过；第四次真实 DeepSeek 演示退出码 0，自动运行 150 步后退出，无残留进程。
- 下一步：进入阶段 2，先实现并测试图状态、Todo、验证结果和消息合并。

## 决策与阻塞

- 阶段完成条件改为“实现完成 + 自动验证通过 + spec 指定真实演示通过 + 证据已记录”。
- Fake Model 和最小 `hello.py` 链路不能替代 spec 指定的阶段演示。
- `.env` 已被 Git 忽略，真实 API 密钥不得写入进度或提交。
- ReAct 循环耗尽现在会生成失败事件，CLI 返回退出码 1，避免错误标记完成。
- 当前无外部阻塞。

## 执行记录

- 2026-07-23 00:44 +08:00 - 已根据 `spec.md` 初始化进度，并开始阶段 1。
- 2026-07-23 00:48 +08:00 - 已实现阶段 1 基础能力，6 项测试通过。
- 2026-07-23 00:49 +08:00 - CLI、字节码编译和锁文件检查通过。
- 2026-07-23 01:02 +08:00 - DeepSeek 已完成最小文件创建和 Bash 执行；发现 Windows GBK 输出问题。
- 2026-07-23 01:03 +08:00 - Unicode 输出修复完成，7 项测试和最小实机重跑通过。
- 2026-07-23 01:13 +08:00 - 进度文档和输出模板改为中文。
- 2026-07-23 01:19 +08:00 - 已按六阶段设计目标重构验证参考、skill 和进度文档；阶段 1 调整为“待补充验收”。
- 2026-07-23 01:21 +08:00 - skill、六阶段验证参考、中文结构和 Git 差异检查全部通过。
- 2026-07-23 01:25 +08:00 - 已开始阶段 1 贪吃蛇真实演示，并将 `./workspace` 设为运行时忽略目录。
- 2026-07-23 01:27 +08:00 - 首次演示生成 `snake_game.py`，但 Linux 命令在 Windows 失败并耗尽循环；阶段 1 保持“进行中”。
- 2026-07-23 01:29 +08:00 - 已增加主机平台上下文和循环耗尽失败退出码；聚焦测试 4 项、全量测试 9 项通过。
- 2026-07-23 01:31 +08:00 - 第二次演示的自动模式成功运行 20 秒，但模型继续启动交互模式并超时；阶段 1 仍保持“进行中”。
- 2026-07-23 01:32 +08:00 - 已增加非交互验证成功后立即停止的 Actor 规则；聚焦测试 4 项、全量测试 9 项通过。
- 2026-07-23 01:34 +08:00 - 第三次演示未再启动交互模式，但 GBK 输出错误和 Pygame 初始化修复耗尽循环；阶段 1 仍保持“进行中”。
- 2026-07-23 01:35 +08:00 - 已固定 Bash 子进程的 `PYTHONIOENCODING=utf-8`；聚焦测试 1 项、全量测试 9 项通过。
- 2026-07-23 01:37 +08:00 - 第四次贪吃蛇真实演示退出码 0，自动运行 150 步后正常退出；独立检查全部通过，阶段 1 标记为“已完成”。
