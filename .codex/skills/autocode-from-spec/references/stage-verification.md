# 六阶段目标与验证基线

本文从仓库根目录 `spec.md` 提炼。`spec.md` 是最终需求来源；两者冲突时先按 `spec.md` 更新本文。

## 目录

- [阶段一：ReAct 基础功能](#阶段一react-基础功能)
- [阶段二：LangGraph 规划、执行、验证](#阶段二langgraph-规划执行验证)
- [阶段三：MultiAgent 专家协作](#阶段三multiagent-专家协作)
- [阶段四：Context Engineering](#阶段四context-engineering)
- [阶段五：Harness Engineering](#阶段五harness-engineering)
- [阶段六：Claw TUI 与多轮会话](#阶段六claw-tui-与多轮会话)

## 通用完成规则

- 每阶段都必须同时通过实现检查、自动验证和真实演示。
- 自动测试中的 Fake Model、Mock API 不能代替真实 LLM 或真实搜索验证。
- 所有命令必须记录实际退出码、关键输出和产物路径。
- GUI/TUI 或长时服务应受控启动、确认可用并受控停止，不能以进程一直运行作为通过依据。
- 只有证据写入 `progress.md` 后，阶段才能标记为“已完成”。

## 阶段一：ReAct 基础功能

### 设计目标

用最小 ReAct 循环让 Agent 理解任务、在隔离工作区创建/修改文件、执行命令，并在模型不再调用工具时给出最终回答。

### 实现范围

- `RuntimeState` 与工作区路径安全检查。
- `FileReadTool`、`FileWriteTool`、`FileEditTool`、`GrepTool`、`BashTool`。
- `ChatOpenAI` 模型工厂、工具绑定、ReAct 消息循环和 Typer CLI。
- `max_loops` 和 Shell 超时，避免无限执行。

### 自动验证

- 文件路径逃逸被拒绝；编辑文本必须唯一匹配。
- grep 返回文件、行号和文本；Bash 在 workspace 内运行并支持超时。
- 模型配置正确注入；Fake Model 能产生完整 `tool_call -> tool_result -> final_answer` 事件链。
- 运行：`uv run pytest -q tests/test_tools.py tests/test_provider.py tests/test_agent.py tests/test_cli.py --basetemp=.pytest-tmp`。
- 运行：`uv run nonoclaw --help`、`uv lock --check`。

### 真实演示

`uv run nonoclaw "帮我创建一个简易的贪吃蛇游戏代码，并执行出来给我看" -w ./workspace`

通过标准：真实 LLM 至少调用文件写入和 Bash 工具；游戏文件位于 `./workspace`；测试或演示命令成功；最终回答说明文件和命令结果；没有工作区外写入。

## 阶段二：LangGraph 规划、执行、验证

### 设计目标

把盲目的 ReAct 循环升级为 `Planner -> Actor -> Verifier`，让任务有结构化计划、验收标准、失败重试和最终结论。

### 实现范围

- `NonoGraphState`、`TodoItem`、`VerificationResult` 和消息合并。
- planner、actor、verifier、final 节点与条件路由。
- 结构化计划、只读验证工具、`attempts/max_attempts` 重试上限。
- CLI 展示各节点和 `--max-attempts`。

### 自动验证

- 状态合并、JSON 解析容错、计划生成和失败后修订。
- verifier 只能使用只读工具，并实际执行验证命令。
- `passed`、失败重试和达到最大次数三个路由分支均有测试。
- 使用 Fake Model 运行完整图，验证节点顺序和最终状态。
- 运行阶段二聚焦测试后，再运行 `uv run pytest -q --basetemp=.pytest-tmp`。

### 真实演示

`uv run nonoclaw "帮我实现一个 Conway's Game of Life，要求 TDD：先写测试，再写实现，最后跑 demo" --max-attempts 3`

通过标准：输出结构化计划；先生成测试再实现；pytest 成功；demo 成功；verifier 给出明确通过证据；失败时能重新规划且不超过 3 次。

## 阶段三：MultiAgent 专家协作

### 设计目标

由 Planner 作为 Supervisor，通过 Handoff 调度只负责搜索的 searchAgent 和只负责实现的 codeAgent。

### 实现范围

- `WebSearchTool`、`run_search_agent`、`run_code_agent`。
- `TodoWriteTool`、`TodoUpdateTool`、`CallSearchAgentTool`、`CallCodeAgentTool`。
- `SourceItem`、`AgentHandoff`、研究笔记和来源去重。
- Planner 不直接搜索或修改文件，Verifier 检查真实工作区和来源。

### 自动验证

- 缺少 `TAVILY_API_KEY` 时返回结构化错误。
- searchAgent 只绑定搜索工具，codeAgent 只绑定实现工具和 TODO 工具。
- Handoff 顺序、状态回写、来源去重和 TODO 更新有测试。
- Fake Model 下完整验证 `planner -> searchAgent -> planner -> codeAgent -> verifier`。
- 运行阶段三聚焦测试和完整 pytest。

### 真实演示

`uv run nonoclaw "查阅明日方舟阿米娅的资料，编写一个HTML介绍页面，至少包含2个来源链接"`

通过标准：真实 Tavily 搜索成功；发生搜索和编码两类 Handoff；生成 HTML；至少两个有效来源链接；Verifier 从文件中确认内容和引用。

## 阶段四：Context Engineering

### 设计目标

通过分层 Memory、Notepad 和上下文压缩，让长程任务在消息增长后仍能保留计划、重要文件、研究来源和下一步。

### 实现范围

- Rules、Working Memory、History Summary 三层记忆。
- `NOTEPAD.md`、`HISTORY_SUMMARY.md` 持久化。
- token 估算、context monitor、compressor 和压缩路由。
- `RemoveMessage` 替换旧消息，并记录压缩事件。

### 自动验证

- 长字段截断、Handoff 保留最近 6 条、压缩事件保留最近 3 条。
- token 估算异常时使用规则回退。
- 低阈值可稳定触发 compressor；压缩后消息显著减少且关键信息保留。
- LLM 压缩失败时 fallback 仍可继续；历史摘要实际写入磁盘。
- 运行阶段四聚焦测试和完整 pytest。

### 真实演示

设置 `NONO_CONTEXT_TOKEN_LIMIT=50000` 后运行：
`uv run nonoclaw "帮我搭建一个Flask后台管理系统，包含用户认证、REST API、数据库模型、前端模板"`

通过标准：真实任务触发 context monitor 和至少一次压缩；生成 `NOTEPAD.md`、`HISTORY_SUMMARY.md`；压缩后 Planner 能继续未完成任务；Verifier 最终检查产物。

## 阶段五：Harness Engineering

### 设计目标

增加高风险命令审批、Checkpoint 恢复和 Trace 追踪，使 Agent 安全、可恢复、可观察。

### 实现范围

- 风险命令分类与 `inline/auto/deny` 三种审批模式。
- `light/strict/off` Checkpoint、workspace Git 快照和恢复命令。
- Trace 事件、统计、`trace.json`、`events.jsonl`、`timeline.md`。
- 中断、节点更新、失败工具和审批事件触发检查点。

### 自动验证

- 风险正则覆盖 pip/uv/npm/curl/wget/长时服务，安全命令不误拦截。
- 三种审批模式及批准/拒绝分支有测试。
- 三种 Checkpoint 模式、保存、恢复和中断状态有测试。
- Trace 统计及三个输出文件内容有测试。
- 运行阶段五聚焦测试和完整 pytest。

### 真实演示

运行需要安装依赖的 Flask 任务，启用 `--approval-mode inline --checkpoint-mode light --trace-mode on`；中断后使用 `--resume` 恢复。

通过标准：风险命令出现真实审批；拒绝时不执行、批准时继续；中断产生恢复文件；恢复后继续任务；Trace 三个文件存在且统计与事件一致。

## 阶段六：Claw TUI 与多轮会话

### 设计目标

用 Intent Router 区分聊天和工作流，通过 Session 保持多轮上下文，并用 Textual TUI 可视化计划、工具、Handoff、审批和最终结果。

### 实现范围

- intent router、chat responder 和入口图。
- `session.json`、`SESSION_SUMMARY.md`、上下文长度限制和多轮事件流。
- Textual 主界面、Plan 面板、事件流、输入框、审批弹窗和 Logo。
- TUI 后台线程与 UI 消息桥接。

### 自动验证

- 路由 JSON、0.55 阈值、异常和低置信度回退到 workflow。
- Session 创建、追加、持久化、最近 10 轮和最大长度有测试。
- ApprovalGate 线程同步和批准/拒绝有测试。
- 使用 Textual Pilot 测试输入、事件渲染、Plan 更新和弹窗交互。
- 运行阶段六聚焦测试和完整 pytest。

### 真实演示

启动 `uv run nonoclaw`，依次输入“你好”、“帮我写一个 Flask 应用”、“加一个用户登录功能”，并触发一次需要审批的命令。

通过标准：问候走 chat；编码任务走 workflow；第三轮能使用前一轮 workspace 和会话摘要；计划、工具、Handoff、Checkpoint 和审批在 TUI 中可见；退出后 Session 文件可再次加载。
