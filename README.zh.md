# RuleAnchor

[English](README.md) · v0.1.0 · MIT

RuleAnchor 是一个约束 AI Agent 行为的插件。用户将规则集保存在本地，插件在每次提交 prompt 时将其重新加入当前上下文。插件同时支持 Claude Code 和 Codex，两者共用管理脚本，规则默认分别保存。

用户通常在 `CLAUDE.md`、`AGENTS.md` 或 system prompt 中写明协作要求。这些要求保留在上下文里。随着对话变长，早期内容与当前任务相隔的轮次越来越多，模型不一定继续按这些要求执行，往往体现为行为漂移，用户需要反复纠正。

RuleAnchor 只保存需要每轮重申的要求，例如用词习惯、修改代码前的检查要求、操作前需要确认的范围等。插件在每轮 prompt 中将这些规则重新提供给模型，使其在处理当前任务时再次读取。

## 快速开始

要求 Python 3.8 或更高版本、Bash（Windows 使用 Git Bash），Claude Code 和 Codex 的 CLI 或 IDE extension 均可用。DeepSeek Harness 由于架构不同，本插件暂不支持。

Windows 上，启动客户端的进程必须能在 PATH 中找到 `bash`。Git for Windows 的默认安装只把 `Git\cmd` 加入 PATH，其中没有 `bash.exe`；需要把 Git 安装目录下的 `bin` 目录加入 PATH，或从 Git Bash 启动客户端。

Python 标准库即可运行插件。可选的 `tiktoken` 仅使用本机已有且通过校验的词表缓存；缓存不可用时采用离线估算。

下载并解压 repo 后，将解压后的 repo 根目录添加为本地 marketplace，再安装插件：

```bash
claude plugin marketplace add "/absolute/path/to/rule-anchor"
claude plugin install rule-anchor@rule-anchor
```

重启 Claude Code 后，在新会话中初始化：

```text
/rule-anchor:manage-rules init
```

Codex 使用同一份 repo：

```bash
codex plugin marketplace add "/absolute/path/to/rule-anchor"
codex plugin add rule-anchor@rule-anchor
```

在新 Codex CLI 会话中，`/hooks` 会列出 `UserPromptSubmit`。选中条目后按 Enter 打开审阅界面，按 `t` 将其标记为 Trusted。初始化与状态查询使用：

```text
$rule-anchor:manage-rules init
$rule-anchor:manage-rules status
```

在 VS Code 中，Claude Code 通过 `/plugins` 打开 Manage plugins，Codex 通过右上角设置打开 Plugins。两者均可将本地 repo 添加为 Marketplace 并安装。Codex 安装完成后，点击船锚图标打开 Review hooks，其中列出待审阅的 Hook；勾选 RuleAnchor 并点击 Allow selected 后，Hook 方可执行。具体步骤见[使用说明](docs/usage.zh.md#安装与-hook-审阅)。

首次初始化时，用户选择空白规则集、Starter 模板或自定义规则。空白规则集不包含预设偏好；模板仅在明确选择后加入，已有规则不会被覆盖。自定义文件可在初始化后导入，格式见[使用说明](docs/usage.zh.md)。

规则建立后，用户可直接用自然语言要求保存一条规则，例如：

```text
报告代码修改时，附上实际运行的检查命令及结果。
```

管理 Skill 先展示待保存的完整文本和 Token 变化，用户确认后方可写入。下一条消息即读取新规则。查看状态：

```text
/rule-anchor:manage-rules status
```

状态显示完整规则集的大小、下一轮预计注入的条数和大小，以及最近一次 Hook 记录。默认显示所有会话中时间最近的一条；`status --session <id>` 查询指定会话。

## 现有约束方式

几种常见做法各有分工，也各有局限。

- system prompt 由平台或客户端维护，用于存放工具身份、权限和安全要求。通常通过启动参数设置，修改流程较为繁琐，会话中途修改需等到压缩或新开会话后才生效，因此不适合保存经常调整的协作习惯。

- `CLAUDE.md` 和 `AGENTS.md` 可保存于用户级或项目级，用于记录项目背景、代码约定和长期要求。它们在会话开始或压缩后读取，此后不会每轮读取，长对话中对行为的约束容易减弱。

- memory 插件或类似实现保存开发进度、历史决定和待办事项，需要时查询。模型不会主动读取，因此不适合承担每轮约束。

RuleAnchor 只处理需要在每轮重申的部分，即用户设定的规则集。插件将其重新加入当前上下文。RuleAnchor 不替代上述方式，更好的体系应当是此四种约束方式协同工作。

## 每次提交 prompt 时重新读取规则

用户提交 prompt 时，Claude Code 和 Codex 触发 `UserPromptSubmit`。RuleAnchor 读取 `rules.txt` 和 `config.json`，计算字符数和估计 Token 数，再按文件顺序选择能够完整放入预算的规则。

选中的内容通过 `additionalContext` 加入本轮请求。每次提交 prompt 都会重新读取文件，因此手工编辑和管理命令的修改均从下一轮生效。

规则总量超过任一预算时，脚本仅保留能够完整放入的规则，并列出未注入的编号。磁盘上的规则保持不变。两项预算的计算方式见[成本说明](docs/costs.zh.md)。

## 插件的三个组成部分

插件将执行与分析分开：Hook 和管理脚本负责读取、计量和保存，三个 Skill 分别负责执行管理命令、捕捉偏好改变和审查规则。

### 规则注入与管理

Hook 每轮读取规则并生成注入内容。`manage-rules` 将用户已经确定的要求转换为管理命令，包括初始化、状态查询、启用、停用、查看、新增、修改、删除、导入和恢复历史版本。

模型发起的写入统一经过管理脚本。脚本检查编号和修改条件，并在保存前生成快照；快照失败时停止写入。直接编辑 `rules.txt` 同样有效，下一轮会读取新内容，但编辑器保存不会生成快照。

### Capture Deviation：模型主动捕捉偏好改变
`capture-deviation` 捕捉对话中出现的长期要求。模型在以下情况可以提出建议：

- 用户明确提出此后需要持续遵守的要求。
- 同一类行为在可见对话中被反复纠正。
- 现有规则已得到遵守，用户仍表达不满，说明规则可能没有准确反映其偏好。

一次性任务要求、项目进度和技术决定不属于需要长期保留的规则。表述模糊、无法确定具体行为的意见不足以支持提案。

模型先读取现有规则，判断新要求属于已覆盖、可合并、存在冲突还是确实缺失，并优先修改已有条目。每轮最多提出一项建议，置于当前任务完成后的回复末尾，列出原文、修改方式、依据和 Token 变化；用户确认后方可保存。

### Review Rules：检查现有规则

`review-rules` 由用户主动发起。模型先说明能够读取的对话范围，再检查规则是否遗漏、过时、矛盾、重复、表述模糊或冗长，以及是否将项目信息或临时要求写成了长期规则。

检查还包括规则集自身的措辞。例如，规则要求使用正式书面语，正文却包含口语表达，说明规则自身没有遵守其所提出的要求，审查时应当指出。

每项建议均附规则原文和依据。脚本计算修改前后的 Token 数；用户选择并确认后，管理脚本方可写入。

## 规则文件

Claude Code 默认使用 `~/.claude/rule-anchor/`，Codex 默认使用 `~/.codex/rule-anchor/`。两者的 `rules.txt` 保存规则，`config.json` 保存开关、语言和预算，`history/` 保存写入前的快照，提案和会话记录也分别保存。两个客户端的修改、启用、停用和回滚默认互不影响。如需两个客户端共用同一份规则，将两者的 `RULE_ANCHOR_HOME` 设置为同一路径。

规则采用 UTF-8 纯文本，每行一条。分号开头的注释不会注入，`##` 标题保留，`[R001]` 编号仅用于管理；未编号的规则同样可用，`normalize` 可为其分配编号。手工编辑在下一轮生效，不产生快照。

```text
; 分号开头的内容是注释，不会注入。
## 协作
[R001] 报告代码修改时，附上实际运行的检查命令及结果。
[R002] 修改前先检查现有实现，避免重复建立已有功能。
```

管理脚本在每次写入前保存快照，可恢复任意快照。`--file` 读取并保留用户文件；内部提案在生成时记录规则版本，写入成功后由脚本删除。[使用说明](docs/usage.zh.md)列出了命令格式、批量修改、导入和恢复。

## 成本与字符数限制

每轮注入都会增加输入 Token。默认预算为 10,000 个字符和 2,500 个估计 Token，包含规则正文、标题和说明。超过预算时，按文件顺序保留完整规则；预算过小、连提示也无法容纳时，本轮不输出上下文，并记录原因。规则文件本身不变。

Token 数来自本地 `tiktoken` 或离线估算，并非服务商的精确计数，仅供参考。`status` 和 `preview` 显示数量与计数方式。缓存、历史上下文和输出量都会影响账单；计算方法和价格见[成本说明](docs/costs.zh.md)。

## 适用范围与限制

RuleAnchor 依靠文字指令约束模型，实际操作权限仍由客户端的 permission mode、sandbox 和系统设置决定。

减少确认、放宽文件或网络访问这类规则，由用户决定。这类规则需要先说明允许的操作和风险，用户单独确认后方可保存；具体范围见[高风险操作定义](HIGH_RISK.zh.md)。

Hook 仅向主会话注入。子代理具有独立上下文，不会自动获得主会话的规则。停用后，后续请求不再追加规则；此前注入的内容可能保留在历史上下文中，直到压缩或会话结束。

规则与 `CLAUDE.md`、`AGENTS.md` 相互矛盾时，RuleAnchor 不提供额外的强制优先级，由模型自行取舍。建议同一条要求只写在一处，以减少更新时的遗漏。

Capture 是否提出建议由模型判断，可能漏掉长期要求，也可能提出不合适的建议。Review 仅能使用当前可读取的对话。Capture 和 Review 均要求确认后方可保存修改。RuleAnchor 不检查或重写模型的最终回答。

Claude Code 和 Codex 的 CLI 与 VS Code 扩展均受支持。DeepSeek Harness 的 Hook 机制与此不兼容，暂不支持。

## 更新与卸载

更新会保留规则、配置和历史。安装、更新和修改 Hook 后需开启新会话；规则和配置的修改在下一轮生效。

```bash
claude plugin marketplace update rule-anchor
claude plugin update rule-anchor@rule-anchor
claude plugin disable rule-anchor@rule-anchor
claude plugin enable rule-anchor@rule-anchor
claude plugin uninstall rule-anchor@rule-anchor
```

`off` 暂停注入但保留管理功能，`on` 恢复。卸载不会删除插件目录之外的规则、配置、提案、会话记录和快照；这些数据也不会跨设备同步。Codex 使用 `codex plugin add` 和 `codex plugin remove`；`/hooks` 可单独关闭 Hook。其余客户端步骤见[使用说明](docs/usage.zh.md)。

## 相关文档

[使用说明](docs/usage.zh.md)列出初始化、规则管理、批量导入、预览和历史恢复命令。

[成本说明](docs/costs.zh.md)给出 Token 估算、预算、缓存和费用的计算过程。

[规则模板](templates/README.zh.md)包含 Starter、代码协作和写作沟通三个可选规则包。

[高风险操作定义](HIGH_RISK.zh.md)规定了权限变更提案需要说明的操作范围及确认要求。

[安全政策](SECURITY.zh.md)、[问题反馈](SUPPORT.zh.md)和[变更记录](CHANGELOG.zh.md)分别列出数据去向、报告问题与版本维护的要求。

## 许可

RuleAnchor 使用 [MIT License](LICENSE)。
