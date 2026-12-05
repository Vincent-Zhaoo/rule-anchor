# 每个 harness 独立保存规则

本轮于 2026-11-08 在 Linux / WSL Ubuntu 验证。RuleAnchor 版本保持 0.1.0，默认规则目录由两个客户端共用改为各自保存。代码、规则格式、模板和管理操作仍使用同一套实现。

## 默认目录与已有数据

| 调用环境 | 默认规则目录 |
| --- | --- |
| Claude Code | `~/.claude/rule-anchor` 保持原样。 |
| Codex | `~/.codex/rule-anchor` 保存独立规则。 |
| 没有选择客户端的旧管理调用 | 未设置 `RULE_ANCHOR_CLIENT` 时继续使用 Claude Code 目录。 |
| 显式设置 `RULE_ANCHOR_HOME` | 该路径优先于上述默认目录。 |

每个目录都有自己的 `rules.txt`、`config.json`、`history/`、`proposals/`、会话记录和写锁。规则修改、启停、预算、编号和回滚默认互不影响。两个客户端明确使用相同 `RULE_ANCHOR_HOME` 时，仍可主动共用这些文件。

这是一次默认行为变化。现有 Claude Code 文件留在原处，不移动，也不复制。此前 Codex 使用共享默认目录时保存的内容仍在 Claude 目录；更新后，未设置 override 的 Codex 需要明确初始化或导入规则。已有 Codex 规则文件同样保留，初始化不会覆盖。`CODEX_HOME` 和 `PLUGIN_DATA` 不决定 RuleAnchor 的默认规则目录。

## Hook 与管理调用

`rulelib.home()` 统一选择目录。它先读取 `RULE_ANCHOR_HOME`，没有 override 时再根据 `RULE_ANCHOR_CLIENT` 选择 Claude 或 Codex。未选择客户端的旧调用保留 Claude 默认值。查找路径本身不会创建目录或复制文件。

两个 Hook 仍使用原有配置和调用方式。`--hook` 设置 Claude 标识，`--codex-hook` 设置 Codex 标识。管理调用新增以下形式，选项位于 Python 脚本路径之前：

```bash
bash "/absolute/path/to/rule-anchor/scripts/launcher.sh" --client claude "/absolute/path/to/rule-anchor/scripts/manage_rules.py" status
bash "/absolute/path/to/rule-anchor/scripts/launcher.sh" --client codex "/absolute/path/to/rule-anchor/scripts/manage_rules.py" status
```

`--client` 是 launcher 的选项，不是 `manage_rules.py` 的选项。非法或缺失的客户端参数会报错并退出，不会改写规则。

三个 Skills 的全部管理示例都显式传入 `--client CLIENT`，由当前 harness 将 `CLIENT` 换为 `claude` 或 `codex`。未替换的占位符会被 launcher 拒绝。这样管理调用使用同一套目录选择逻辑，不依赖 Hook 的环境变量传给后续 shell 工具。

规则解析、预算算法、快照和原子写入流程没有变化。普通修改仍需用户确认，扩大自主权的规则仍遵循原有风险说明和独立确认流程。`max_chars` 仍由用户设置，可以高于 10,000。

## 自动化检查

原有 174 项测试保留，新增 `tests/test_harness.py` 的 18 项测试，总计 192 项。新增用例覆盖默认目录、显式 override、无自动迁移、双向修改、启停和预算、Proposal/Revision、跨目录提案拒绝、Snapshot/Rollback、编号与会话记录。

其中一项读取三个 Skills 的全部 13 个 Bash 管理示例前缀，分别按 Claude 和 Codex 执行 `status --json`，共执行 26 次。每次故意继承相反的客户端标识，再核对实际返回的目录，确认显式参数优先。

在临时副本中恢复旧 `rulelib.py` 和 launcher 后，Codex 默认目录及管理参数两项测试均出现预期的 `AssertionError`。Mutation 检查另外注入三个错误：Codex 读取 Claude 默认目录、管理命令忽略显式客户端、忽略 `RULE_ANCHOR_HOME`。这些错误均被语义断言检出。

| 检查 | 本轮结果 |
| --- | --- |
| Python 3.12.3 完整自动化测试 | 192 项通过。 |
| Python 3.8.20 完整自动化测试 | 192 项通过。 |
| 新增 harness 测试 | 18 项通过。 |
| Codex 原有专属测试 | 25 项通过。 |
| Mutation check | 原有 11 项与新增 3 项均被检出，共 14 项。 |
| Release check | Python 编译、JSON、Bash syntax、manifest、模板、相对链接和公开文件检查通过。 |

所有套件通过 user systemd 串行执行，内存上限为 2 GiB，禁止 swap。主要命令如下：

```bash
python3 -m unittest discover -q
python3 -m unittest tests.test_harness -q
python3 scripts/check_mutations.py
python3 scripts/test_codex_integration.py
python3 scripts/test_claude_integration.py
python3 scripts/check_release.py
python3 scripts/build_release.py
```

## 客户端检查

| 客户端 | 本轮结果 |
| --- | --- |
| Codex CLI 0.167.0 | 20 项 fixture 检查通过，产生 22 次本机请求。 |
| Codex VS Code Extension 26.1021.22027 | 内置 backend 0.164.0-alpha.11.1 通过相同的 20 项检查和 22 次本机请求。 |
| Claude Code CLI 2.1.319 | 完整集成脚本通过，包含四项新增的默认目录检查。 |
| Claude Code VS Code Extension 2.1.319 | 内置 backend 2.1.319 通过同一集成脚本。 |

原有显式 override 的共享场景保留。新增检查撤掉 override，使用临时用户目录，分别验证默认读取、修改后下一轮生效、off/on、快照和回滚，以及卸载重装后数据保留。测试逐文件核对另一客户端和旧 override 目录未变，也检查本方文件没有复制对方规则。

这些测试使用本机 API fixture，没有调用付费模型。VS Code 结果仍限于内置 backend，完整面板未验证；真实模型执行 Capture / Review 和长期规则遵从效果未验证。原生 Windows、macOS 和远端 GitHub Actions 本轮未运行。客户端支持范围见[兼容性文档](../COMPATIBILITY.md)。

## 修改文件与发布包

生产代码只修改 `scripts/rulelib.py` 的目录选择和 `scripts/launcher.sh` 的客户端参数。三个 Skill、双语 README、使用说明、架构、设计、成本、兼容性、Support 和 Changelog 同步新的目录规则。原有标题和章节顺序保留。

新增测试文件和两个客户端 fixture 验证默认隔离；原有测试及显式共享场景保留。`scripts/check_mutations.py` 增加三项检查。两个 manifest、Hook JSON、模板、注入算法和管理写入算法保持不变。历史研究与发布报告保留原记录。

RC 包仍为 `dist/rule-anchor-0.1.0-rc.zip`，同时生成 `.zip.sha256`。版本仍为 0.1.0；已安装旧 RC 的环境通过卸载后重新安装新包、开启新会话加载本轮实现，原有规则与历史保留。本轮没有执行 Git commit、push、reset、checkout、tag、release 或触发远端 CI。
