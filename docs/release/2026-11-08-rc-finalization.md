# v0.1.0 RC 最终工程收尾

本轮于 2026-11-08 在 Linux / WSL Ubuntu 完成验收，范围为补齐 Codex manifest 的作者和 Skills 声明，并修正 Codex VS Code Extension 的兼容性表述。项目版本为 0.1.0。

发布判断为 **READY WITH CAVEATS**。Claude Code CLI 和 Codex CLI 的插件流程已验证；Codex VS Code Extension 已验证内置 backend 的 Hook 注入，完整安装和面板交互尚未测试。官方 IDE extension 当时也没有插件安装入口。

[适配报告](2026-11-08-codex-adapter.md)与[原始兼容性报告](2026-11-08-client-compatibility.md)记录前几次测试，本页记录本轮收尾。四份已有 release 报告在该次收尾中保持原样。

## Manifest 差异与依据

`.codex-plugin/plugin.json` 增加以下字段：

```diff
-  "hooks": "./hooks/codex.json"
+  "hooks": "./hooks/codex.json",
+  "author": {
+    "name": "RuleAnchor contributors"
+  },
+  "skills": "./skills/"
```

[官方 manifest 字段表](https://developers.openai.com/plugins/deploy/submission)要求 Codex 格式的 `author` 为包含 `name` 的对象，email 和 HTTPS URL 可选。包含 Skills 的包可用相对目录字符串或路径数组声明 `skills`。

作者采用 `.claude-plugin/plugin.json` 和 MIT LICENSE 中已有的名称，未添加个人身份、邮箱或网站。`./skills/` 包含 `manage-rules`、`capture-deviation` 和 `review-rules` 三个目录，每个目录均有 `SKILL.md`。

原有 `.codex-plugin` 目录和 `hooks` 值继续使用，根目录未创建 `plugin.json`。此前 portable manifest 能发现 Skills 但无法发现 Hook 的结果保留为历史记录，本轮只验证补齐字段后的兼容 manifest。官方推荐格式与指定客户端的差异见[兼容性文档](../COMPATIBILITY.md#manifest-selection)。公共目录还要求 listing 信息，本轮未申请目录发布。

## 安装入口与兼容性

[官方插件文档](https://learn.chatgpt.com/docs/plugins)列出的入口为 Codex CLI 的 `/plugins` 和桌面应用的 Plugins 页面。该文档明确说明 IDE extension 不支持插件，也没有提供独立的 IDE 插件安装流程。

本地 RuleAnchor 包使用 Codex CLI 0.167.0 完成以下安装：

```bash
codex plugin marketplace add "/absolute/path/to/rule-anchor"
codex plugin add rule-anchor@rule-anchor
```

桌面应用虽是官方提供的入口，本轮没有测试该包在其中的安装。VS Code Extension 所附二进制通过隔离 fixture 运行，所得结果仅对应后端，不包含 IDE 安装或面板操作。

| 客户端 | 本轮结果 | 支持范围 |
| --- | --- | --- |
| Claude Code CLI 2.1.319 | 正式配置回归通过。 | CLI 安装、Hook、规则注入与生命周期已验证。 |
| Claude Code VS Code Extension 2.1.319 | 内置 backend 2.1.319 回归通过。 | 保留后端通过、完整面板未验证的结论。 |
| Codex CLI 0.167.0 | 16 项 fixture 检查通过，16 次本机请求。 | 已验证插件安装、发现三个 Skills、Hook 加载与信任、注入、修改生效、启停和数据保留。 |
| Codex VS Code Extension 26.1021.22027 | 内置 backend 0.164.0-alpha.11.1 的 16 项 fixture 检查通过，16 次本机请求。 | 底层 Hook 注入逻辑兼容；完整插件安装与面板交互未验证，官方当前不提供 IDE 插件安装入口。 |
| DeepSeek Harness | 本轮未执行。 | 暂不支持，沿用已有记录。 |

Codex 测试核对了三个共享 Skills 的名称和数量，每轮只执行一个 UserPromptSubmit Hook。fixture 在独立配置中保存已审阅 Hook 的哈希，并在重启后读取信任状态，真实用户配置保持原样。实际请求包含规则，同一会话的下一轮读取了修改后的文本。off/on、空规则、超预算、异常路径、卸载重装和临时副本的实际版本更新均通过。

全部客户端请求由本机 API fixture 返回合成响应，没有调用付费模型。测试覆盖 Skill 内容加载和文件操作；真实模型的 Capture / Review 判断与规则遵从效果仍未验证。

## 自动化与回归

本轮保留原有 173 项测试，并增加一项 manifest 回归，共 174 项。新增测试在旧 manifest 上因缺少 `author` 失败，补齐字段后通过。`check_release.py` 同时核对作者来源和实际 Skills 目录。Codex fixture 增加发现数量恰好为三的断言，其余断言保留。

| 检查 | 本轮结果 |
| --- | --- |
| Python 3.12.3 完整自动化测试 | 174 项通过。 |
| Python 3.8.20 完整自动化测试 | 174 项通过。 |
| Codex 专属离线测试 | 25 项通过，包含上述新增 manifest 测试。 |
| Mutation check | 原有 11 项语义 mutation 均被检出。 |
| Codex CLI 与扩展 backend | 两个二进制均通过各自的 16 项客户端 fixture 检查。 |
| Claude Code CLI 与扩展 backend | 两个二进制均输出 `CLAUDE_INTEGRATION_COMPLETE`。 |
| Release check | Python 编译、JSON、Bash syntax、版本、manifest、模板、链接与公开文件 allowlist 通过。 |
| Platform / CI | Linux / WSL 已运行；原生 Windows、macOS 和远端 GitHub Actions 未运行。 |

客户端测试和完整套件通过 user systemd 串行运行，内存上限为 2 GiB，禁止 swap。以下为主要命令；扩展后端测试通过脚本的 `--cli` 参数指定实际二进制：

```bash
python3 -m unittest discover -q
python3 -m unittest tests.test_codex -q
python3 scripts/check_mutations.py
python3 scripts/test_codex_integration.py --output /tmp/ruleanchor-codex.json
python3 scripts/test_claude_integration.py
python3 scripts/check_release.py
python3 scripts/build_release.py
```

Claude 回归验证了 marketplace 安装、Hook、实际请求中的规则和下一轮修改。测试还加载 Capture / Review，检查 off/on、20,000 字符配置与宿主预览、版本更新、插件禁用与恢复，以及卸载后的数据保留。

## 修改文件与发布包

| 文件 | 修改内容 |
| --- | --- |
| `.codex-plugin/plugin.json` | 增加现有作者对象和 `./skills/` 声明。 |
| `tests/test_codex.py` | 增加作者来源、字段类型、实际目录及三个 Skills 的回归测试。 |
| `scripts/check_release.py` | 在发布检查中校验新增字段与实际目录。 |
| `scripts/test_codex_integration.py` | 明确断言只发现三个共享 Skills。 |
| `README.md`、`README_zh.md` | 保留章节与叙述结构，只修正 Codex CLI / IDE 范围及最新报告链接。`README.zh.md` 导航文件经检查无误，未修改。 |
| `docs/usage.md`、`docs/usage.zh.md`、`docs/COMPATIBILITY.md` | 区分官方入口、实测 CLI 路径和 backend fixture 结果。 |
| `docs/ARCHITECTURE.md`、`SUPPORT.md` | 同步 Codex IDE 的支持边界。 |
| `CHANGELOG.md`、本报告 | 单独记录本轮收尾，不改写历史测试。 |

本次未改动 `inject.py`、`launcher.sh`、`rulelib.py`、`manage_rules.py`、两份 Hook、三个 Skill 或规则模板。用户数据目录与 `max_chars` 行为也保持原样。

RC ZIP 保存在 `dist/rule-anchor-0.1.0-rc.zip`，同时生成 `.zip.sha256`。包中包含补齐字段后的 Codex manifest、原有 Claude manifest、Hook 和共享 Skills。构建按公开路径清单收集文件，用户配置、私人会话、Python 缓存和 Downloads 原始数据不在归档范围内。

本次没有执行 Git commit、push、reset、checkout、tag、release，也未触发远端 CI。

## 未完成事项与工程冻结

Codex VS Code Extension 的完整安装和面板交互未验证，官方当时也不提供插件安装入口，因此未将其列为已验证支持的 IDE 插件平台。Claude Code Extension 的结论仍为后端通过、面板未验证。

真实模型的 Capture / Review 和长期规则遵从效果未验证。桌面应用、本机以外的平台及远端 CI 均未执行。该次收尾完成后，工程范围冻结，不再加入架构调整或功能扩展。
