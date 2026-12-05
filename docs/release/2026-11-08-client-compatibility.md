# Codex、Claude Code CLI 与 VS Code 扩展可用情况

本次测试于 2026-11-08 在 Windows 的 WSL Ubuntu 中执行，VS Code 版本为 1.145.2。测试先更新默认 CLI，再通过本机 API fixture 检查实际请求中的规则。该次测试时，仓库配置通过 Claude Code CLI 集成检查，两个 Codex 后端均未注入规则。全部模型响应由本机提供，没有接入付费服务。

## 版本与更新

| 程序 | 检查前 | 检查后 | 更新依据 |
| --- | --- | --- | --- |
| Codex CLI | 0.161.0 | 0.167.0 | npm `@openai/codex@latest`，安装后重新执行版本命令。 |
| Claude Code CLI | 2.1.295 | 2.1.319 | `claude update` 的 latest 通道，安装后重新读取版本。 |
| Codex VS Code 扩展 | 26.1021.22027 | 同版本 | Marketplace 当前稳定版；执行定向更新后返回已安装。 |
| Claude Code VS Code 扩展 | 2.1.319 | 同版本 | Marketplace 当前稳定版；执行定向更新后返回已安装。 |

默认 CLI 分别通过 `npm install -g @openai/codex@latest` 和 `claude update` 升级。安装后的版本输出为 `codex-cli 0.167.0` 与 `2.1.319 (Claude Code)`。扩展检查执行 `code --install-extension openai.chatgpt --force --install-extension anthropic.claude-code --force`，并核对 Marketplace 稳定版元数据。Codex 预览版未纳入本次安装。

两个扩展使用各自附带的后端，其版本与全局 CLI 分别记录：

- Codex 扩展 26.1021.22027 带 `codex-cli 0.164.0-alpha.11.1`。
- Claude 扩展 2.1.319 带 `2.1.319 (Claude Code)`。

WSL 和 Windows 扩展目录中的包版本一致，实际运行使用 WSL 后端。原生 Windows CLI 没有在本次验证。Claude 更新器还发现一份未被默认命令使用的旧 npm 安装，该安装保留原样；本次没有另装第二套 CLI 或删除用户软件。

## 当前仓库的结果

| 入口 | 原始插件的实测结果 | 仍未验证的部分 |
| --- | --- | --- |
| Claude Code CLI 2.1.319 | 客户端集成测试通过，规则出现在实际发往本机 fixture 的请求里。 | 真实模型的规则遵从和 Capture/Review 判断。 |
| Codex CLI 0.167.0 | 能安装、发现三个 Skills，也能发现 Hook；信任后 Hook 仍以 127 退出，没有注入规则。 | 原始配置未通过每轮注入验证。 |
| Claude VS Code 扩展 2.1.319 | 扩展内置后端通过同一套客户端集成测试。 | 扩展面板中提交 prompt、确认提案的完整交互未完成。 |
| Codex VS Code 扩展 26.1021.22027 | 内置后端复现原始 Hook 不注入的问题。 | 扩展面板交互未完成，原始配置也未通过后端注入验证。 |

CLI 测试直接调用二进制，没有操作扩展面板。面板测试曾尝试连接文档控制会话，但当时没有可用会话；WSL 的 `code` 忽略了开发宿主测试参数，经 Windows 启动器再次尝试后也未取得测试结果。因此，面板提交和确认流程仍未验证。

## Claude 跑了哪些操作

升级后的默认 CLI 和扩展内置后端分别运行了仓库的 [test_claude_integration.py](../../scripts/test_claude_integration.py)。扩展二进制由临时测试调用指定，仓库脚本在本次测试中未改动。

两次测试都完成了本地 Marketplace 安装、插件发现、UserPromptSubmit 执行，并在实际请求中检查到 additionalContext。手工修改规则后，下一轮读取了新文本。Capture/Review 内容加载、off/on、插件禁用与恢复、更新及卸载的数据保留也均通过。更新测试将临时源从 0.1.0 改为 0.1.1，随后核对规则、配置和历史文件，避免将版本未变的 update 当作更新验证。

`max_chars=20000` 的测试保留了配置值。Hook 实际输出超过 10,000 字符，但客户端发往模型的内容只有预览。两次运行均得到以下输出：

```text
PASS UserPromptSubmit execution and additionalContext in actual outgoing request
PASS edited rules take effect on next prompt
PASS skill expansion: capture-deviation (reasoning/confirmation NOT evaluated)
PASS skill expansion: review-rules (reasoning/confirmation NOT evaluated)
PASS max_chars 20000 honored; real client sends preview instead of full block
PASS update 0.1.0 -> 0.1.1, plugin disable/enable, uninstall retain user rules
PASS CLAUDE_INTEGRATION_COMPLETE (local API fixture; no real model inference)
```

这些检查确认了规则进入实际请求。真实模型是否正确提出建议、等待确认和遵守规则，未在本次 fixture 测试中测量。

## Codex 的失败点

安装检查在独立配置目录中执行以下命令：

```text
codex plugin marketplace add <repo> --json
codex plugin add rule-anchor@rule-anchor --json
codex plugin list --json
```

插件安装成功，三个 Skills 均为 enabled：`rule-anchor:manage-rules`、`rule-anchor:capture-deviation` 和 `rule-anchor:review-rules`。测试通过 `/hooks` 审阅并信任 Hook 后才提交消息，未使用绕过信任的参数。

该次测试时，仓库中的 Hook 配置如下：

```json
{
  "type": "command",
  "command": "bash",
  "args": [
    "${CLAUDE_PLUGIN_ROOT}/scripts/launcher.sh",
    "--hook",
    "${CLAUDE_PLUGIN_ROOT}/scripts/inject.py"
  ]
}
```

`hooks/list` 只显示命令 `bash`。实际 `hook/completed` 事件的 `status` 为 `failed`，错误为 `hook exited with code 127`。规则文件包含一条测试标记，但请求中没有该标记，也未生成 `last_inject.json`。客户端仍收到本机 fixture 的回答并以 0 退出，因此退出码未反映 Hook 注入失败。

扩展内置的 0.164.0-alpha.11.1 后端在同一配置下也没有注入规则。插件安装和 Skill 发现已经成功，下一步对照因此只改变 Hook 命令格式，排除了规则解析和真实模型能力对本次失败的解释。

## 临时副本中的对照

本地临时副本删除独立的 `args`，将同一组参数写入完整命令：

```json
{
  "type": "command",
  "command": "bash \"${CLAUDE_PLUGIN_ROOT}/scripts/launcher.sh\" --hook \"${CLAUDE_PLUGIN_ROOT}/scripts/inject.py\""
}
```

新定义经审阅和信任后，两个 Codex 后端均成功注入。同一测试规则在两者中都生成一条规则、418 字符、105 估计 Token 的记录，请求中也实际出现标记。

| 对照 | 规则在实际请求中 | 注入记录 |
| --- | --- | --- |
| Codex CLI，原始 command + args | 否 | 无 |
| Codex CLI，临时完整命令 | 是 | ok=true，1 条 |
| Codex 扩展后端，原始 command + args | 否 | 无 |
| Codex 扩展后端，临时完整命令 | 是 | ok=true，1 条 |

独立的 Claude 插件源副本也采用完整命令，并使用 Claude Code 2.1.319 重跑客户端测试，结果为 `CLAUDE_INTEGRATION_COMPLETE`。这些对照支持将完整命令用于后续修复，但当时正式仓库的 Hook 尚未修改。正式修改还需同步调整固定检查 command/args 的发布检查，并补充跨客户端回归。临时副本的结果在本报告中单独记录。

## 其他检查与保留事项

该次源码的 Python 单元和进程测试重新运行，输出为 `Ran 149 tests in 6.184s`、`OK`。这些测试没有检查 Codex 如何解释 Hook 参数，因此通过结果未覆盖上述集成失败。

所有模型请求均发往本机 Messages/Responses fixture。Codex 另有后台插件目录请求，未登录配置收到 401；该请求不涉及付费模型，也不是 Hook 失败原因。测试日志、协议事件、验证脚本和临时副本保存在仓库外，公开记录省略个人路径、会话 ID 和凭据。

本次完成默认 CLI 更新、稳定版扩展核对，以及正式插件和临时副本的对照测试。用户规则、权限模式和模型配置保持原样。测试规则仅用于独立配置，本次没有执行 commit、push、reset、checkout、tag 或 release。

## 参考

- [Codex 开发命令](https://learn.chatgpt.com/docs/developer-commands?surface=cli)列出 CLI 与插件管理命令。
- [Codex Hooks](https://learn.chatgpt.com/docs/hooks)说明 Hook 的审阅和信任流程。
- [OpenAI 插件打包说明](https://developers.openai.com/plugins/build/plugins)说明兼容清单、Hook 和环境变量。
- [Claude Code 更新说明](https://code.claude.com/docs/en/setup)说明原生安装和更新通道。
- [Claude Code VS Code 说明](https://code.claude.com/docs/en/vs-code)说明扩展插件管理与 CLI 的关系。
