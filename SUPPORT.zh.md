# 问题反馈

RuleAnchor 需要 Python 3.8+、Bash 和支持的客户端。安装、更新和修改 Hook 后需要开启新会话；规则修改在下一轮生效。安装和管理命令见[使用说明](docs/usage.zh.md)。

## 规则没有生效时按以下顺序排查

第一步，检查 `/hooks` 中是否已注册 `UserPromptSubmit` Hook。

第二步，运行 status 命令查看最近一次记录：Claude Code 使用 `/rule-anchor:manage-rules status`，Codex 使用 `$rule-anchor:manage-rules status`。记录中带有会话 ID；该记录可能来自另一个会话。没有记录，可能是 Hook 没有运行，也可能是状态写入失败。

第三步，确认 Hook 和管理脚本指向同一个规则目录：Claude Code 默认为 `~/.claude/rule-anchor`，Codex 默认为 `~/.codex/rule-anchor`。`RULE_ANCHOR_HOME` 可以覆盖默认值；两个客户端设置为同一路径时，才会共用规则和配置。

第四步，Windows 上如果 `/hooks` 已显示 Hook，但 status 没有记录，检查启动客户端的进程能否找到 `bash`。Git 安装目录下包含 `bash.exe` 的 `bin` 目录需要在该进程的 PATH 中；修改 PATH 后重新加载客户端，或从 Git Bash 启动客户端。对话记录中可能出现 `Executable not found in $PATH: "bash"`。

直接运行管理命令时，需要在脚本路径前使用启动器的 `--client claude` 或 `--client codex` 选择客户端；未指定时的默认行为见使用说明。

## 两个客户端分别保存规则

已有的 Claude 规则保留在原目录。Codex 目录尚未初始化时，需要选择空白规则、选定模板，或者导入指定文件；更新不会复制另一个客户端的规则。两个客户端的开关和预算相互独立，除非用户显式共用规则目录。

## 安装与 Hook 审阅

[安装说明](docs/usage.zh.md#安装与-hook-审阅)覆盖命令行和 VS Code 面板。在 Codex 中，右上角设置菜单打开 Plugins，输入框旁的船锚图标打开 Review hooks；未信任的 RuleAnchor Hook 需要勾选并点击 Allow selected 后方可运行。

## 报告问题时提供以下内容

报告应包含插件版本、完整命令、预期结果和实际结果，以及一份能够复现问题的示例规则或配置。提交前应删除用户名、个人路径、会话 ID 和密钥。模型行为问题还需要安全的规则示例、模型 ID、可读取的对话范围和实际偏差。脚本输出记录的是注入情况；模型是否遵守，需要查看对话记录。

[安全政策](SECURITY.zh.md)说明敏感数据和文件丢失类问题的报告方式。维护者不承诺响应时间。

[English](SUPPORT.md)
