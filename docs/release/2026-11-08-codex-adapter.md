# Codex 原生适配与多客户端 RC 验收

本次验收于 2026-11-08 在 Linux / WSL Ubuntu 执行，项目版本为 0.1.0。正式配置通过了 Claude Code CLI、Codex CLI 及两个 VS Code extension 内置后端的本机 API fixture 测试。两个 extension 的完整面板交互，以及真实模型的规则遵从效果，仍未验证。

发布判断为 **READY WITH CAVEATS**，范围限于下表中的 CLI 和已测试后端。交付物为本地 RC 源码包。[兼容性矩阵](../COMPATIBILITY.md)记录平台状态，[原始测试报告](2026-11-08-client-compatibility.md)记录适配前的结果。本次没有执行 Git 提交、推送、切换分支、打标签或发布。

## 适配方式

两个客户端读取同一份 `rules.txt`，规则解析、预算计算、编号分配、Proposal、Revision、Snapshot 和 Rollback 均由现有核心脚本完成。三个 Skill 和中英文模板也共用一份。用户数据默认保存在 `~/.claude/rule-anchor`，也可由 `RULE_ANCHOR_HOME` 指定。安装和卸载保留该目录，`PLUGIN_DATA` 未用于保存规则副本。

Claude Code 由 `.claude-plugin/plugin.json` 和 `hooks/hooks.json` 加载 Hook。Codex 使用官方支持的 `.codex-plugin/plugin.json`，其中指定 `hooks/codex.json`。两份配置都将完整调用写入 `command`，并为路径保留引号，随后执行同一个 `launcher.sh` 和 `inject.py`。Claude Code 使用 `CLAUDE_PLUGIN_ROOT`，Codex 使用 `PLUGIN_ROOT`，每个客户端各注册一个 `UserPromptSubmit` Hook。

脚本从 stdin JSON 读取 `session_id`，输出包含 `hookSpecificOutput` 的 JSON，事件名为 `UserPromptSubmit`，规则文本放在 `additionalContext`。状态记录增加 `client`，管理命令据此显示客户端及会话。记录只包含状态信息，不保存原始 Prompt 或规则正文。空规则和停用状态均不输出规则上下文。

Codex 加载 Skill 时没有替换示例中的 `CLAUDE_PLUGIN_ROOT`。三个 Skill 因此增加路径说明：根据实际加载的 `SKILL.md` 所在目录向上两级取得插件根目录，再替换示例中的占位符。后续 shell 调用无需依赖 Hook 环境变量，规则确认流程沿用原有要求。

### Portable manifest 的实测差异

[官方打包文档](https://developers.openai.com/plugins/build/plugins)推荐根目录 `plugin.json`，由 `extensions.com.openai` 指定 Hook。临时副本加入该 manifest 后能够安装，也能发现三个 Skill，但 `hooks/list` 返回零个 Hook。Codex CLI 0.167.0 和扩展内置后端 0.164.0-alpha.11.1 的结果相同。移除根目录 manifest 后，同一副本通过兼容 manifest 发现并执行了一个 Hook。

其他对照分别移除了 inline Hook 声明、同时提供兼容 manifest、仅提供 portable manifest，以及在根 manifest 中直接声明 Hook，均未使 0.167.0 发现 Hook。因此 RC 采用官方支持的兼容 manifest，根目录不放置 `plugin.json`，OpenAI Hook 也只声明一次。

以下命令重新运行主要 manifest 对照及适配测试：

```bash
python3 scripts/test_codex_integration.py --probe-portable --output /tmp/ruleanchor-codex.json
```

两个后端均得到以下对照输出：

```text
PORTABLE_PROBE {"hooks": 0, "skills": 3}
PASS one native hook discovered and exact reviewed hashes retained
```

第二行来自恢复正式兼容配置后的测试。整个对照只修改临时安装源，仓库版本保持原样。

## 修复的问题与行为变化

| 问题 | 修改后的行为与验证 |
| --- | --- |
| `command: bash` 加独立 `args` 在 Codex 中退出 127。 | 两个客户端都使用完整、带引号的 command；实际安装源及 Codex 配置/缓存目录均包含空格和中文，规则进入了请求。 |
| 错误诊断可以绕过正常规则选择的预算。 | 输出前统一检查完整字符串的字符数和估计 Token 数，包含诊断、标题和说明。超预算时只写 stderr 和可用的状态记录。 |
| 状态写入失败可能触发第二份 JSON。 | 状态记录及 stderr 写入失败不再重新输出上下文；同时模拟两种失败的测试只得到一份 JSON。 |
| Python 在找不到脚本时退出 2，Codex 会把该退出码解释为阻断。 | Codex launcher 保留 stderr 并退出 0；缺少脚本的回归测试已验证。Claude Code 原有执行与缺少 Python 的 fallback 保留。 |
| 最近一次注入记录可能来自任一客户端，原记录没有标明客户端。 | Hook 记录客户端和 session ID，`status` 显示客户端，`--session` 仍查询指定会话。 |
| 共享 Skill 的路径示例依赖 Claude Code 的变量替换。 | 增加从实际 Skill 文件位置解析插件根目录的说明，两个后端均验证 Skill 内容进入请求。 |

本次修改统一了规则和诊断的最终预算检查，规则格式、计数算法、默认预算和数据目录保持原样。`max_chars` 仍接受高于 10,000 的配置。Codex 的 `additionalContextLimit: 0` 使通过 RuleAnchor 检查的内容完整传入，避免再按宿主默认约 2,500 Token 的阈值转成文件预览。4,000 估计 Token 的测试请求包含完整末尾标记。估计结果与模型实际分词可能不同，具体误差及 Claude Code 的独立阈值见[成本文档](../costs.md)。

## 自动化与客户端结果

任务开始时的八个测试文件与备份逐字节一致，149 项原有测试全部保留。新增的 `tests/test_codex.py` 包含 24 项测试，套件总数为 173 项。

| 检查 | 结果 | 范围 |
| --- | --- | --- |
| Python 3.12.3 与 3.8.20 unit / process tests | 两个版本均为 173 项通过。 | 输入输出 JSON、环境变量、路径、共享规则、会话、预算、异常、管理回归。 |
| 语义 mutation checks | 11 项通过。 | 原有 8 项与新增的最终诊断预算、状态失败重复输出、错误插件根目录三项。每项均由语义断言检出。 |
| Codex CLI 0.167.0 | 16 项 fixture 检查通过，16 次本机请求。 | 真实 `exec`、app-server 同一会话多轮、安装、审阅状态、预算和生命周期。 |
| Codex extension 26.1021.22027 | 内置后端 0.164.0-alpha.11.1 同样通过 16 项检查和 16 次本机请求。 | 实际扩展二进制，包含 `exec` 和 app-server；未操作扩展面板。 |
| Claude Code CLI 2.1.319 | 集成脚本通过。 | 正式 marketplace 安装、Hook、下一轮修改、Capture / Review 内容加载、off/on、大上下文预览、更新和卸载。 |
| Claude Code extension 2.1.319 | 内置后端 2.1.319 同一集成脚本通过。 | 后端回归，未操作扩展面板。 |
| Platform tests | Linux / WSL 已执行。 | macOS、Windows 原生进程及 Git Bash 的完整客户端路径未执行。 |
| CI checks | 本地检查通过，远端 Actions 未执行。 | 编译、JSON、Bash syntax、manifest、模板 ID、163 个相对文件/锚点链接和发布包检查。 |

测试通过 user systemd 串行运行，内存上限为 2 GiB，禁止 swap。以下命令记录对应检查，扩展后端的安装路径在示例中以变量表示。

```bash
python3 -m unittest discover -q
# Ran 173 tests ... OK
python3 scripts/check_mutations.py
# PASS MUTATION_CHECKS_COMPLETE (11 semantic mutations)
python3 scripts/test_codex_integration.py --probe-portable
python3 scripts/test_codex_integration.py --probe-portable --cli "$CODEX_EXTENSION_BACKEND"
# PASS CODEX_INTEGRATION_COMPLETE (local API fixture; no real model inference)
python3 scripts/test_claude_integration.py
python3 scripts/test_claude_integration.py --cli "$CLAUDE_EXTENSION_BACKEND"
# PASS CLAUDE_INTEGRATION_COMPLETE (local API fixture; no real model inference)
python3 scripts/check_release.py
python3 scripts/build_release.py
```

Codex 的 16 项检查包含安装、一个 Hook 的发现和信任状态、三个 Skill 的发现、真实 CLI 提交、首次注入与 session 记录，以及同一会话手工修改、off/on 和空规则。其余用例检查完整规则的预算筛选、4,000 估计 Token、极小预算下的错误、非法配置、UTF-8、跨客户端共享、Skill 加载、规则目录被文件占用，以及卸载、重装和临时副本的实际版本更新。每次调用除核对实际请求外，还要求 `turn/completed` 成功且没有 error。

独立的 CLI 交互检查通过 `/hooks` 打开 `UserPromptSubmit`，界面显示一个待审阅 Hook。Enter 打开详情后，可见 `--codex-hook` 和 `Context unlimited`。按 `t` 后状态变为 `Trusted`，配置中的 `trusted_hash` 也经重新读取确认。自动化 fixture 则在临时目录中记录已审阅配置的精确哈希，未修改真实用户的信任配置，也未使用绕过信任的参数。

本机 API fixture 为所有请求返回合成响应，没有调用付费模型。上述结果确认规则传递、Skill 加载和文件操作；模型自主判断、确认措辞及长期遵从效果没有在本次测量。

## 文件与发布包

| 文件 | 本次修改 |
| --- | --- |
| `.codex-plugin/plugin.json`、`hooks/codex.json`、`hooks/hooks.json` | 增加 Codex 配置并使用完整命令。 |
| `scripts/launcher.sh`、`scripts/inject.py`、`scripts/manage_rules.py` | 两个客户端共用 Python 探测方法，并增加最终预算检查、异常处理和客户端状态。 |
| 三个 `skills/*/SKILL.md` | 增加 Codex 路径解析说明，保留共享规则管理与确认流程。 |
| `tests/test_codex.py`、`scripts/test_codex_integration.py` | 增加离线回归和真实 Codex 客户端 fixture。 |
| `scripts/test_claude_integration.py` | 支持显式选择扩展后端，保留原有回归断言。 |
| `scripts/check_mutations.py`、`scripts/check_release.py`、`scripts/build_release.py`、`.github/workflows/ci.yml` | 检查脚本增加三项 mutation 和双客户端配置校验，构建包含 Codex manifest，CI 增加固定版本客户端的本机 fixture job。 |
| `README.md`、`README_zh.md`、`README.zh.md` | 在现有章节增加 Codex 入口和限制。`README_zh.md` 保留为作者中文首页，点号旧文件名提供导航，避免维护两份中文正文。 |
| `docs/usage.md`、`docs/usage.zh.md`、`docs/ARCHITECTURE.md`、`docs/costs.md`、`docs/COMPATIBILITY.md` | 这些文档分别说明安装、共享数据、预算和验证范围。 |
| `CONTRIBUTING.md`、`SUPPORT.md`、`CHANGELOG.md`、本报告 | 这些文件记录检查方法、支持范围和本次交付。 |

RC 源码包为 `dist/rule-anchor-0.1.0-rc.zip`，项目统一版本为 0.1.0。发布脚本依据公开路径清单收集两个 manifest、两份 Hook、共享 Skill、模板和文档。归档排除 `.git`、Python 缓存、Downloads、用户配置、私人会话、环境文件和旧发布包。原始社区数据、已有研究报告和历史兼容性报告在本次适配中均未改动。

## 剩余验证与影响

两个 VS Code 面板中的插件安装、Hook 信任、消息提交、规则确认和更新尚未验证。实际面板是否采用测试所用配置目录，也不能由后端结果确定。

自然语言 Capture / Review 的判断与确认需要真实模型参与。本次没有执行这类行为测试，也没有测量长期会话中的规则遵从变化。

根目录 portable manifest 的 Hook 发现结果与当时官方文档不同，报告保留了相应复现命令。兼容格式已在所列版本通过，后续更换打包格式需要另行验收。当时官方不接受含 Hook 的插件进入公共 Plugins Directory，因此本次交付采用 GitHub 源码包和本地 marketplace；本地安装流程已经验证。

macOS、原生 Windows 和远端 GitHub Actions 未在本次执行。CI 保留原有四个平台/Python 组合，并增加固定客户端版本的本机 fixture 检查。本次未触发远端 CI。
