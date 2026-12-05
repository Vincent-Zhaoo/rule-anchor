# VS Code Extension 面板验证

本轮于 2026-11-08 在 Linux / WSL Ubuntu 中验证 Claude Code 和 Codex 的实际 VS Code 面板。用户完成安装、Hook 审阅和消息发送，执行记录由本机脚本核对。RuleAnchor 保持 0.1.0，核心脚本、manifest、Hook、Skill 和模板均未修改。

此前的[兼容性报告](2026-11-08-client-compatibility.md)、[最终工程收尾](2026-11-08-rc-finalization.md)和[独立规则目录验收](2026-11-08-harness-rule-directories.md)保留各阶段的测试结果。本页补充面板实测，并修正此前关于 Codex IDE 没有插件安装入口的判断。

## 环境与结果

| 客户端 | 版本 | 面板实测结果 |
| --- | --- | --- |
| Claude Code VS Code Extension | 2.1.319，内置 backend 2.1.319 | 本地 Marketplace 添加、插件安装与启用、三个 Skill 菜单入口、规则注入、同一会话修改后生效、停用和恢复均通过。 |
| Codex VS Code Extension | 26.1021.22027，内置 backend 0.164.0-alpha.11.1 | 本地 Marketplace 添加、插件安装、三个 Skill 开关、Hook 审阅与信任、规则注入、同一会话修改后生效均通过。 |

Claude Code 使用 DeepSeek `deepseek-flash`。本机转发服务核对请求中的测试标记，并转发模型响应。服务仅保存标记数量、HTTP 状态和 Token 用量，未另存原始请求或凭据。6 次模型请求均返回 HTTP 200，输出合计 151 Tokens。测试服务将每次输出限制为 128 Tokens，未转发工具定义，因此本轮结果不包含工具调用流程。

Codex 最初准备了本机 Responses fixture。该 fixture 的独立 backend 请求成功，但辅助会话未能在扩展面板中打开。这条路径没有计入面板发送测试。用户随后明确允许使用当前 Codex 模型额度，实际测试改用普通新会话中的两条消息。会话记录的来源为 `vscode`，originator 为 `codex_vscode`，Provider 为 `openai`。

## Claude Code 面板

面板中的 `/plugins` 打开 Manage plugins。Marketplaces 添加临时本地副本后，用户通过 Search plugins 安装 RuleAnchor，实际选择的安装范围是 For you。首次列表没有立即出现新插件，关闭并重新打开管理界面后完成安装。

最初发送时出现 `Not logged in`，请求未到达测试服务。临时窗口补充外部认证设置并重新加载后，用户完成以下验证：

1. 第一条探针回复规则指定的 A。本机收到的请求包含 A，Hook 记录为成功注入一条规则。
2. 管理脚本将规则改为 B。同一会话的下一条探针回复 B，请求包含新规则，Hook revision 同步变化。
3. 管理脚本停用规则。新会话的请求中 A、B 标记均为 0，Hook 记录为 `disabled`，注入规则数为 0。
4. 管理脚本恢复规则。刚才的会话在下一轮收到 B，Hook 记录恢复为启用并成功注入一条规则。
5. `/rule-anchor:` 菜单中显示 `manage-rules`、`capture-deviation`、`review-rules` 三项。

停用测试使用新会话，以排除之前已经进入历史上下文的规则。停用后模型曾返回工具调用语法文本；转发服务未提供工具定义，这段文本不作为工具执行证据。

## Codex 面板

扩展右上角设置中的 Plugins 页面提供 Add 和 Marketplace。Add 的 Source 接受临时副本的本地路径，Git ref 和 Sparse paths 留空。用户在 Personal 中完成安装，并打开三个 Skill 开关。

输入框旁的船锚图标打开 Review hooks。用户勾选 RuleAnchor 的 UserPromptSubmit 并点击 Allow selected 后，本机查询返回 `trustStatus: trusted`。安装缓存中的 manifest、Hook、启动器、注入脚本和规则库与源副本逐字节一致。Hook 命令展开 `PLUGIN_ROOT` 后与正式配置一致。

用户随后在普通 Codex 新会话中发送两条探针。两条消息之间只通过管理脚本修改测试规则，没有重载窗口或重新安装：

| 消息 | 面板回复 | 本机核对结果 |
| --- | --- | --- |
| `RULEANCHOR_CODEX_PANEL_PROMPT_1` | `RULEANCHOR_CODEX_PANEL_RULE_A` | Hook 成功注入一条规则，会话的 developer 消息包含 A。 |
| `RULEANCHOR_CODEX_PANEL_PROMPT_2` | `RULEANCHOR_CODEX_PANEL_RULE_B` | session ID 保持一致，规则 revision 更新，新的 developer 消息包含 B。 |

Skills 查询同时返回 `rule-anchor:manage-rules`、`rule-anchor:capture-deviation` 和 `rule-anchor:review-rules`。

## 官方说明与此前结论的修正

核对时，[官方 Plugins 页面](https://learn.chatgpt.com/docs/plugins)说明 IDE extension 不支持插件，但[官方 Changelog 的 2026-03-25 条目](https://learn.chatgpt.com/docs/changelog?date=2026-10-15)列出了 IDE extensions。两个页面的说明不一致。

本轮安装和面板操作证明，当前安装的 Codex extension 26.1021.22027 存在本地插件安装与 Hook 审阅入口。此前仅根据一个页面得出“IDE 没有插件安装入口”的判断不成立，当前兼容性文档已修正。历史报告中的 backend 测试仍是当时的测试范围，未改写为面板实测。

## 清理与文档

两个临时插件和 Marketplace 已卸载、移除，两个本机测试服务已停止。Claude Code 使用独立的 `RULE_ANCHOR_HOME`。Codex 原先没有默认规则目录，本轮创建的测试规则和历史已移至本地测试记录中。Codex 的临时 Provider、测试目录信任项和本轮 Hook 信任项已清理，原有默认模型和 Provider 保持不变。

面板观察、合成标记记录及 Hook 状态保存在仓库外的本地测试记录中。发布文档不包含这些私人记录、凭据或本机绝对路径。README、使用说明、兼容性文档、架构中的验证范围和 Support 同步引用本轮结果，原有章节不变。Changelog 追加本轮记录。

## 文档检查与发布包

文档修改后，完整单元测试输出 `Ran 192 tests in 12.085s`、`OK`。实际命令为 `python3 -m unittest discover -q`，通过 user systemd scope 运行，内存上限为 1 GiB，禁止 swap。

`python3 scripts/check_release.py` 通过 Python 编译、JSON、Bash syntax、版本、manifest、模板、Skill、相对链接和公开文件清单检查。另行检查的 187 个相对链接及章节链接均有效。文件哈希核对确认，本轮只有 Markdown 文档变化；已有研究与发布报告保持原样。README、使用说明及其他已有说明文档的标题与顺序保持不变，Changelog 追加本轮记录。

发布包仍使用 `dist/rule-anchor-0.1.0-rc.zip`。构建按公开文件清单收集 65 个文件。原解压目录中修改过的中文 README 措辞已先同步至源文件，再用于构建。版本号保持 0.1.0。

CLI 与 backend fixture 的历史结果仍见此前报告。本轮未重新执行这些集成脚本、Mutation check 或远端 CI。

## 验证范围

本轮验证的是插件安装、Skill 发现和每轮读取规则的实际路径。两个短回复不能证明长期会话中的规则遵从效果。Capture 和 Review 的完整判断、用户确认及保存流程尚未通过面板测试。Codex 面板的 off/on 本轮未执行，其已有 backend fixture 结果仍保留在独立规则目录验收中。

测试平台为 Linux / WSL Ubuntu。原生 Windows、macOS 和桌面应用未在本轮测试。CLI 的已有测试结果保持原样。
