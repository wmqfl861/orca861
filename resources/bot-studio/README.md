# Orca861 桌面版 · Bots 与工作流

Orca 主窗口的 **创建 Bot** 和 **工作流** 两个入口使用本机数据，沿用主窗口的明暗主题。新建、配置 Bot 或预览工作流都可以离线完成。首次对话时，所选 Agent 的原生 CLI 会读取这个 Bot 的账号和模型配置。

## 第一次使用

1. 从主窗口左侧打开 **创建 Bot**，即可看到创建表单。选 Codex、Claude Code、ZCode 或 OpenCode，填写名称、岗位和 Agent 指令。岗位可自由填写，同一 Agent 可以创建多个 Bot。检测到 CLI 时，选 **创建并对话** 可直接进入会话，选 **仅创建** 可继续配置。未检测到 CLI 时仍可创建。
2. 为每个 Bot 单独设置工作区权限，并在 **配置与资源** 里维护 Skill、MCP、插件和附加指令。点击 Bot 本身即可打开它的原生交互终端。例如，两个 Codex Bot 可以分别负责产品访谈和文案撰写，使用各自的角色、会话和账号。
3. 本机需安装对应 CLI 并使 Orca 能通过 `PATH` 找到它。打开一个新 Bot 时，跟随原生 CLI 登录、信任工作区或选择模型的提示。也可使用下文的登录助手。
4. 切到 **工作流**，填写自然语言描述或选择 **顺序交接**、**两轮讨论**、**循环评审** 模板。模板会填入已有 Bot，可编辑后再点 **生成工作流**。比如，已有「设计师」「开发者」「审稿人」时，可以这样编排。

   > 先让设计师和审稿人讨论 2 轮；然后让开发者编写实施方案；最后让开发者和审稿人循环修改，最多 3 轮，直到审核通过。

5. 在流程图确认参与者、先后顺序、循环上限和结束条件，输入这次运行的任务，然后 **创建运行**。可以单步执行、自动继续或停止。点击任何 Bot 节点，即可进入其原生对话，返回工作流时仍可查看运行记录。

工作区变窄时，点 **我的 Bot** 右侧的展开按钮切换成员。流程图和运行面板会自动上下排列。

使用“插入成员”会写入 `@Bot名称`。名称含“讨论”“然后”等词时，保留 `@` 即可按完整名称引用。在循环条件里写“直到输出 `[[APPROVED]]`”时，最后一位 Bot 需在回复末行单独给出 `[[APPROVED]]` 才会结束循环。

## 配置原生身份

用文本编辑器配置各 Bot 的 `private/runtime.env.json` 时，可保存为 UTF-8 或带 BOM 的 UTF-8。

先在本机安装你要使用的 CLI 并确保在 `PATH` 中。`python -m studio.login --list` 列出 Bot；`python -m studio.login <Bot-ID>` 在该 Bot 的私有 HOME、配置和工作目录启动原生登录或配置入口。在 Windows 上 `python` 也可以写成 `py -3`。如果服务使用了 `--data 自定义目录`，登录助手须传入相同 `--data`。Windows 适配器可用原生 `.exe`，也支持已知的官方 npm 包启动布局：解析包内入口，直接用原生程序或 `node.exe` 启动，不执行 `.cmd`/`.bat`。OpenCode v2 使用 `@opencode/cli`；源码 ZCode 的 `@zcode/cli` 不是公共 npm 安装指引。工作台的“已找到 CLI”不表示账号已连通。

| Agent | 原生角色与独立配置 | 桌面对话与工作流 |
| --- | --- | --- |
| Codex | 独立 `CODEX_HOME`，生成原生 custom-agent TOML、`AGENTS.md` 和 Skills | 对话启动 Codex TUI，主线程采用同一角色指令；工作流通过 `codex exec` 调用。按配置选择 `read-only` 或 `workspace-write`。 |
| Claude Code | 独立 `CLAUDE_CONFIG_DIR`，生成原生 agent Markdown | 对话和工作流均显式选择具名 `--agent`，权限使用 `plan` 或 `acceptEdits`。 |
| ZCode | 独立 HOME 和 `ZCODE_DATA_BASE_DIR`，生成原生子角色与 `AGENTS.md` | 直接启动 CLI 原生界面，主线程读取角色指令；工作流使用 `--prompt`。按配置选择 `plan` 或 `edit`。 |
| OpenCode v2 | 独立配置与数据目录，生成具名 `primary` agent | 对话与工作流均通过 `--standalone --agent` 使用这个 Bot 的角色与权限规则。 |

在 UI 编辑角色和补充指令即可更新该 Bot 的指令文件；每个 Bot 的 profile 根目录都有生成的 `AGENTS.md`。原生已生成的角色文件由 Studio 管理。需要显式提供模型环境变量时，可在该 Bot 的 `private/runtime.env.json` 放置对应 provider 的模型设置；POSIX 下此文件须为 `0600`。勿把密钥放在角色、Skill、聊天和工作流描述里。不同 CLI 的认证方式以实际安装版本为准。

### Bot 资源能做什么

- **角色与 Skill**：可在 UI 建立、修改和移除资源；角色指令和附加 instruction 文件片段会合并。Skill 可输入 `SKILL.md` 内容。用预置文件或资源时请看该 Bot 的 profile 路径。
- **MCP**：接受远程 HTTPS 或本机 HTTP 地址，例如 `{"url":"http://127.0.0.1:8765/mcp"}`。本版资源编辑器不接受 stdio 启动命令、带密钥的 URL 或任意环境脚本。
- **插件**：Codex / Claude Code 使用 `{"ref":"plugin-id@marketplace"}` 启用该私有环境中已安装的插件；ZCode / OpenCode 使用 `{"ref":"local-id"}`，把已审核插件包放到该 Bot 的 `plugins/local-id/`。保存引用不会下载或安装互联网代码。
- **工作区**：同一 Agent 下的不同 Bot 有不同的 home、配置、工作目录和聊天记录。它们默认通过文本发言和阶段产出交接；不会自动共享 Git 工作树、同步文件或把 Bot A 的工作区复制给 Bot B。需要代码输入时请将相应文件放进要执行任务的 Bot 工作区。Profile 隔离用于分开配置和数据，不是系统账户或容器级隔离。工具、插件和 MCP 服务本身仍依赖其原生权限。

## 工作流与私聊的行为

**编排和编辑。** 可用本地规则解析自然语言，或让已配置的 Bot 生成草案。选择 **手动编排** 可从空白流程逐项添加阶段和成员。打开已有流程后点 **编辑流程**，可以改名称、成员顺序、阶段指令、轮数和评审通过条件。保存后，新运行使用新版本，已经启动的运行继续使用自己的流程快照。

**讨论与人工复核。** 后一位成员读取前面成员的公开发言。循环的最后一位成员负责评审，以单独一行的结束标记表示通过，默认是 `[[PASS]]`。达到轮数上限后，运行面板会显示最后一条回复和通过条件。你可以填写复核意见、通过此阶段或结束运行。通过后，后续阶段等待你选择单步或连续执行。复核意见写入记录，并提供给后续成员。

**原生对话。** Bot 列表和流程图按 Bot ID 打开同一终端。切换标签、查看另一个 Bot 后，再次点击原 Bot 会回到它正在运行的会话。对话使用该 Bot 的 `workspace/direct-chat` 子目录，工作流调用在上一级 `workspace` 执行。需要原生直接对话操作的文件可放入 `direct-chat`。同一类型的两个 Bot 各有自己的 profile 和会话目录。

**继续对话。** 原生 CLI 负责会话历史。重新打开 Orca 或在 Agent 正常退出后继续对话时，Codex 使用 `resume --last`，其余三种 CLI 使用 `--continue`。首次启动直接新建会话。如果上次停在登录页，或本机 CLI 没有可续接的历史，退出后的“新建对话”可开始新会话。旧版网页工作台的私聊记录继续保存在旧 SQLite 中，桌面端的原生终端使用 Agent 自己的历史。

**定向指示。** 原生私聊与工作流中的公开发言分别记录。要让某个 Bot 在本次运行中采用一条要求，在工作流运行面板选择接收 Bot 并发送指示。这条指示随该 Bot 的下一次工作流调用提供，系统不会把整段原生私聊广播给其他成员。

**自动执行与持久化。** 自动继续由本地服务推进，在主窗口切换到对话或其他页面时可以继续。计划、任务、发言、待处理指示和运行进度存入本地 SQLite。退出桌面端会关闭本地服务。异常中断时，未完成的调用不会自动重放。停止操作不能撤回 Agent 已完成的文件修改。

**失败与中断。** 选择 **重试当前步骤** 会再次调用同一成员一次。此前成功的步骤及运行记录会保留。执行期间服务退出后，需要手动重试。若上一轮可能已写入文件，可先核对该成员的工作区。

**查看结果。** 运行列表先加载摘要。选中一次运行才读取其完整记录，记录按阶段折叠，完成面板可以复制最后一条 Bot 回复。

## Windows 源码开发

桌面端在主窗口侧栏提供 **Bots** 和 **工作流**。应用会启动 Python 本地服务管理 Bot 与工作流，并通过 Orca 的终端组件连接所选 CLI。Windows 发布构建的打包脚本位于 `config/scripts/desktop-distribution/bot-studio-windows/`。构建时嵌入 Python；从源码运行时可以用 `ORCA_BOT_STUDIO_PYTHON` 指定 Python 3.11 或更新版本的解释器。

默认数据位于用户主目录的 `.orca861/bot-studio/`。该目录可能包含原生登录凭据、独立工作区与历史记录，应仅保存在用户本机。`launch.py --open` 是兼容旧数据的浏览器管理入口；主窗口中的原生 Agent 对话需使用桌面端。

## 原生能力查证与复测

- [Codex：原生子代理](https://developers.openai.com/codex/subagents/)
- [Claude Code：自定义子代理](https://code.claude.com/docs/en/sub-agents)
- [ZCode：原生子代理](https://zcode.z.ai/en/docs/subagents) / [官方 CLI 快速入门](https://github.com/zai-org/ZCode/blob/main/apps/zcode-cli/docs/usage/01-quickstart.md)
- [OpenCode：Agents](https://opencode.ai/docs/agents/) / [CLI 命令](https://opencode.ai/docs/cli/commands/)

测试命令：`python -m unittest discover -s tests -v`。测试使用临时数据和受控回复，不要求外部模型费用。运行与能力验证的具体覆盖与边界见 `VERIFICATION.md`。
