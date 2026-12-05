# 使用说明 — v0.1.0

[English](usage.md) · [产品首页](../README.zh.md)

## 启动器与命令

管理命令与 Hook 使用同一个启动器。完整命令为：

```bash
bash <repo>/scripts/launcher.sh --client CLIENT <repo>/scripts/manage_rules.py <命令>
```

路径包含空格时需要加引号。`CLIENT` 是占位符，在 Claude Code 中替换为 `claude`，在 Codex 中替换为 `codex`。`--client` 放在 Python 脚本路径之前，不是 `manage_rules.py` 的选项。没有替换的 `CLIENT` 会被拒绝。

启动器依次尝试 `python3`、`python`、`py -3`，只接受能够运行的 Python 3.8 及以上版本。脚本还需要 Bash，Windows 使用 Git Bash。直接调用脚本时，如果没有通过参数或 `RULE_ANCHOR_CLIENT` 指定客户端，默认使用 Claude。

没有可用的 Python 时，管理命令报告错误并以非零状态退出，两种 Hook 都以 0 退出。Claude Code 会收到一段诊断上下文；Codex 只输出到 stderr，因为此时无法读取配置、检查输出预算。Codex 脚本启动失败时同样保留 stderr 并退出 0，避免缺少 Python 的退出码阻断当前请求。Bash 缺失时，启动器本身无法运行。

## 安装与 Hook 审阅

Claude Code 和 Codex 的命令行与 VS Code 扩展均受支持。DeepSeek Harness 暂不支持。

Windows 上，启动客户端的进程必须能在 PATH 中找到 `bash`。Git for Windows 的默认安装只把 `Git\cmd` 加入 PATH，其中没有 `bash.exe`；需要把 Git 安装目录下的 `bin` 目录加入 PATH，或从 Git Bash 启动客户端。

### Claude Code

以下命令中的绝对路径指向解压后的发布包或 repo 根目录：

```bash
claude plugin marketplace add "/absolute/path/to/rule-anchor"
claude plugin install rule-anchor@rule-anchor
```

插件在新会话中加载。`/rule-anchor:manage-rules init` 用于初始化，`/hooks` 列出 UserPromptSubmit Hook。临时加载使用 `claude --plugin-dir "/absolute/path/to/rule-anchor"`，不需要先安装插件。

Claude Code 的 VS Code 面板中，`/plugins` 打开 Manage plugins。Marketplaces 接受 repo 的绝对路径，添加后通过 Search plugins 查找并安装 RuleAnchor。如果新添加的 Marketplace 没有立刻出现在插件列表里，关闭后重新打开 Manage plugins 即可看到。新会话的命令菜单会列出 `/rule-anchor:manage-rules`、`/rule-anchor:capture-deviation` 和 `/rule-anchor:review-rules`。

### Codex CLI

Codex CLI 使用以下命令：

```bash
codex plugin marketplace add "/absolute/path/to/rule-anchor"
codex plugin add rule-anchor@rule-anchor
```

新会话的 `/hooks` 列出 RuleAnchor 的 UserPromptSubmit 项。按 Enter 打开条目，即可查看命令、引用的脚本和上下文限制；按 `t` 标记为可信。Hook 获得信任后方可运行；命令或引用内容变化后，需要重新审阅。

`$rule-anchor:manage-rules init` 用于初始化。下一轮消息之后，`$rule-anchor:manage-rules status` 检查结果，`$rule-anchor:review-rules` 发起规则审查。Capture 由 Agent 在完成当前任务后提出建议，规则写入仍需用户确认。Skill 是否会被模型调用，取决于模型的判断。

Claude Code 默认读取 `~/.claude/rule-anchor`，Codex 默认读取 `~/.codex/rule-anchor`。两个目录分别保存规则、配置、历史、提案、会话记录和锁文件，开关与预算也分别生效。`RULE_ANCHOR_HOME` 优先于默认目录；两个客户端设置同一路径时，方可共用该目录。同一客户端的 Hook 与管理脚本需要指向同一个目录。VS Code 扩展进程与终端进程可能使用不同的客户端配置目录。

Codex 的 VS Code 扩展通过右上角设置打开 Plugins。Add 的 Source 接受 repo 的绝对路径，本地来源的 Git ref 和 Sparse paths 留空。添加后的 Marketplace 出现在 Personal 中。Install 安装 RuleAnchor，并显示三个 Skill 开关。输入框旁的船锚图标打开 Review hooks，勾选 RuleAnchor 的 UserPromptSubmit 项，点击 Allow selected 后 Hook 获得信任。

### 更新、停用与卸载

Claude Code 先更新 marketplace，再更新插件：

```bash
claude plugin marketplace update rule-anchor
claude plugin update rule-anchor@rule-anchor
```

停用、恢复和卸载分别使用 `claude plugin disable`、`claude plugin enable` 和 `claude plugin uninstall`，插件标识都是 `rule-anchor@rule-anchor`。

Codex 使用本地 marketplace 时，源目录替换为目标版本后，再次执行 `codex plugin add rule-anchor@rule-anchor` 会刷新安装副本。`codex plugin marketplace upgrade` 只用于刷新 Git marketplace，本地源不需要执行。更新需在新会话中加载，变更过的 Hook 需要重新审阅。卸载命令如下：

```bash
codex plugin remove rule-anchor@rule-anchor
```

管理命令 `off` 暂停当前客户端的注入，`on` 恢复。两个客户端共用 `RULE_ANCHOR_HOME` 时，该目录中的开关同时影响二者。安装、更新和卸载均保留外部目录中的规则、配置和历史。规则和配置的修改从下一轮生效；安装或 Hook 变更需要重新加载客户端。停止注入后，已经进入会话的规则文本可能留在历史上下文中。

## 初始化与数据

`init --empty --lang zh` 创建空规则，普通 `init` 也从空白开始。`init --template starter --lang zh` 明确选择中文模板；已有规则文件时拒绝覆盖。首次调用管理 Skill 时，用户先选择空白、Starter 或自定义文件，插件不会代为选择模板。自定义文件可以通过导入命令加入。

Claude Code 默认使用 `~/.claude/rule-anchor`，Codex 默认使用 `~/.codex/rule-anchor`。`RULE_ANCHOR_HOME` 可以覆盖任一默认目录；`CODEX_HOME` 不改变 Codex 的 RuleAnchor 默认目录。同一客户端的 Hook 和管理脚本需要读取同一个目录。

已有的规则保留在原处。更新不会将 Claude 的规则迁移到 Codex，也不会自动复制过去。Codex 目录尚未初始化时，需要选择空白规则、模板，或者导入指定文件。模板是共用的示例，不会自动取代另一个客户端的规则。每个目录中的文件如下：

| 文件 | 内容 |
| --- | --- |
| `rules.txt` | 规则正文，使用 UTF-8，每行一条，接受 BOM。 |
| `config.json` | 启停、语言、预算、历史保留数、已使用编号和可选价格。 |
| `history/` | 管理写入前的完整规则快照。 |
| `proposals/` | 每次生成的提案及生成时的规则版本。 |
| `sessions/` | 每个会话的最近一次 Hook 记录，文件名由会话 ID 计算。 |
| `last_inject.json` | 本目录中所有会话的最近一次记录。 |
| `.write.lock` | 管理脚本的锁文件，管理命令运行期间需要保留。 |

默认配置为 `enabled=true`、`lang=en`、`max_tokens=2500`、`max_chars=10000`、`history_limit=50`（最大 200）、`next_id=1`。模型和价格默认为空。预算可以调整，`max_chars` 可以高于 10,000。价格单位为美元每百万输入 Token。管理脚本维护 `next_id`，手工降低该值可能使旧编号再次分配。

配置损坏时，Hook 报告问题，并对非法字段使用默认值；管理脚本拒绝写入。默认配置启用注入，因此损坏的配置可能让注入重新启用。这种情况下，直接禁用插件方可可靠停止。

## 规则修改、确认与快照

`[R001] 正文` 是带编号的规则，普通文本行也可以注入。`;` 开头的行是注释，`## 标题` 是标题。`list` 展示完整规则，`normalize` 为无编号规则分配新编号。存在重复编号时，管理写入会被拒绝。

手工修改从下一轮生效，不会自动生成快照。手工编辑和管理写入应当分开执行，避免互相覆盖。已经使用过的编号不能手工复用。管理脚本会记录见过的编号，删除或回滚不会使其重新可用；手工加入又删除、且管理脚本从未读取过的编号不会被记录。

`add` 和 `edit R001` 接受正文参数、`-` 标准输入、`--file PATH` 或 `--proposal PATH`。单条规则中的换行会合并为空格。`--file` 只读取源文件，不删除它。相对路径从 RuleAnchor 用户目录解析，其他位置的文件使用绝对路径。

Agent 先运行 `proposal`，使用 Write 工具向返回的路径写入文本，再运行对应的 `preview`。展示要写入的完整文本和 Token 变化后，用户确认，Agent 才执行写入。成功后脚本只删除这份生成的提案。预览和应用都会拒绝缺失或过期的规则版本。提案过期时，Agent 需要重读规则、重新准备提案并取得确认。

Skill 负责说明改动、判断权限变化并取得确认。命令行不读取用户对话，执行写入命令即应用该操作。权限变更需要说明具体操作和风险，规则正文还要包含操作完成后告知用户的条款。首次同意之后，用户还须单独回复 `我确认` 或 `I confirm`。规则文本应作为数据传给脚本，不应拼入 Shell 命令。

`remove R001 R002 --proposal PATH` 在所有指定编号通过校验后才删除这组规则。提案正文可以描述待删除项，命令中的编号必须与用户确认的选择一致。

## 批量、导入与恢复

多个修改或合并可以放入同一份提案的 JSON：

```json
{
  "operations": [
    {"action": "edit", "id": "R001", "text": "报告实际运行的检查。"},
    {"action": "remove", "ids": ["R002"]},
    {"action": "add", "text": "保持用户指定的输出格式。"}
  ]
}
```

`preview batch --proposal PATH` 计算整批结果。用户确认后，`batch --proposal PATH` 先校验所有操作，再一次性替换规则并保存一份写入前快照。新增操作可以用 `after` 指定插入位置。同一批中新增后又删除的规则，其编号也不会再次分配。`batch --file PATH` 可以直接读取用户提供的 JSON。

`preview import --file PATH` 和 `import --file PATH` 按输入的每一行导入规则，跳过注释和标题，并分配新的本机编号。输入中的重复编号和空导入会被拒绝，源文件保留。模板使用相同的导入方式。

`rollback --list` 列出历史，`rollback --to NAME.txt` 恢复指定快照，普通 `rollback` 恢复最近的写入前快照。回滚前也会备份当前规则；已经用过的编号不会被释放，历史按配置数量清理。历史只保存规则，不保存配置；包含重复编号的快照不能恢复。

## 状态与测量边界

`status --json` 中，`full_*` 表示完整规则块，`selected_*` 表示按预算选择后的内容，`injected_*` 表示当前启停设置下下一轮实际输出的量。停用时，下一轮预计注入量和对应成本为零。

默认记录来自当前规则目录中最近一次 Hook 执行，`--session ID` 查询该目录中的指定会话。没有记录时，执行结果未知。每个会话保留一个小文件，直到用户自行删除。记录包含客户端标识、会话 ID、规则版本、文本大小和时间，不包含 Prompt 或规则正文。记录写入失败会输出到 stderr，当前任务继续。

`preview` 不会删除规则和提案。超预算或停用时，输出同时说明完整规则与实际注入内容的变化。同样的文本、计数器和配置得到同样的结果；不同机器可用的分词器不同，结果可能不同。Token 与成本的计算方法见[成本说明](costs.zh.md)。
