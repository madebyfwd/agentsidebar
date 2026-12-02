<!-- Changed for agentsidebar (madebyfwd), 2026-12-02: renamed from iterm-agents to agentsidebar;
     added the fwdbuilder sections. -->

# agentsidebar

[简体中文](README.md) | [English](README.en.md)

在 iTerm2 工具栏（Toolbelt）里一眼看到所有 AI 编程智能体的状态：谁在运行、谁已完成、谁在空闲。点击会话即可跳到对应窗格，接手下一步

![完整的 iTerm2 窗口：左侧为终端窗格，右侧为 Agent Sidebar 面板](docs/iterm-window.png)

支持 Claude Code、Codex、Cursor Agent、Devin CLI、Kimi Code、Qoder CN CLI 和 Antigravity CLI（`agy`）。

- **实时状态**：`running`（处理中）、`done`（本轮刚结束）、`idle`（空闲）
- **一键跳转**：点击会话，聚焦对应终端窗格
- **按仓库分组**：worktree 归入主仓库，还可创建带名称和颜色的自定义分组
- **搜索**：按会话、仓库、分组、分支或智能体查找
- **可与 [fwdbuilder](https://fwdbuilder.com) 配合使用**（可选）：按应用分组会话并显示 fwdbuilder 的状态，见下文“可选：连接 fwdbuilder”

所有数据都留在你的 Mac 上：监控程序读取本地进程、Git 仓库和 iTerm2 中可见的终端文本，面板服务只监听 `127.0.0.1`。连接 fwdbuilder 是可选的，并且只下载数据（见下文）。

## 安装

需要 macOS 和 [iTerm2](https://iterm2.com/)，以及至少一个已安装并登录的智能体 CLI（agentsidebar 只监控，不会安装或启动它们）。

**1. 配置 iTerm2**

- 按 `Cmd+,`，打开 **General → Magic**，勾选 **Enable Python API**
- 选择 **iTerm2 → Install Shell Integration**，完成后按 `Cmd+T` 开一个新标签页（用于显示仓库和分支）

**2. 在 iTerm2 中运行安装命令**

```bash
curl -fsSL https://raw.githubusercontent.com/madebyfwd/agentsidebar/main/install.sh | bash
```

脚本会自动配置 uv、Python 和依赖，并设置随 iTerm2 自动启动。默认装在 `~/.local/share/agentsidebar`，不需要 Homebrew 或 `sudo`。如果 `git --version` 报错，先运行 `xcode-select --install`。

**3. 重启 iTerm2**

按 `Cmd+Q` 退出后重新打开，右侧会出现 **Agent Sidebar** 面板（没有的话选择 **View → Show Toolbelt**）。工具栏里默认还会显示 iTerm2 自带的 **Profiles** 工具；想让侧边栏占满工具栏，在菜单栏的 **Toolbelt** 菜单中取消勾选 **Profiles**。拖动工具栏左边缘可调整宽度。在终端里运行 `claude`、`codex` 等智能体，面板就会显示它们。

## 使用

- **done** 只表示本轮已结束，不代表任务成功。点击会话会清除完成标记
- 右键会话：添加标签、加入分组、标记为已读、上移或下移
- 拖动卡片或分组标题可调整顺序；把卡片拖到分组上即可加入
- 右键分组标题：改名、换颜色、解散分组（保留会话），或在确认后关闭组内所有会话
- 按住 `Cmd`、`Ctrl` 或 `Shift` 点击可多选，`Esc` 取消
- `Cmd+Shift+M` 打开当前窗口的面板并聚焦搜索框；`↑` / `↓` 选择，`Enter` 跳转

## 可选：连接 fwdbuilder

agentsidebar 可以完全独立使用。如果你在用 [fwdbuilder](https://fwdbuilder.com)，连接后可以：

- 按 fwdbuilder 空间里的应用为会话分组；
- 为 Claude Code 会话显示 fwdbuilder 的状态：等待你确认、轮到你、正在做什么、对应的路线图条目，以及 Remote Control 是否开启（需要在 Claude Code 中安装 fwdbuilder 插件）；
- 点击应用标题，打开它在 fwdbuilder.com 上的页面。
- 按 fwdbuilder 排序（⇅）：应用按 fwdbuilder 的顺序排列，每个应用内等待你确认的会话在前，其余按最近变化排列。之后不会自动移动；右键点击应用标题可移动它。
- 在面板底部一行中查看其他地方的会话（其他终端、云端或另一台 Mac）。

连接方法：点击面板底部的 **Connect to fwdbuilder**，浏览器会打开 fwdbuilder 页面，批准这台 Mac 即可。侧边栏会获得自己的只读密钥：只能读取你的应用和会话，不能做任何修改。它会出现在 fwdbuilder 设置里的已连接 Mac 列表中，可以随时断开。不用 fwdbuilder？可以在面板中隐藏这个链接。

侧边栏只从 fwdbuilder 下载数据。终端文本、进程和对话记录始终留在你的 Mac 上。

### Agent Sidebar 会在终端中输入什么

只有在连接了 fwdbuilder，并且你点击了 **Restart session**（会话卡片的右键菜单）、卡片上的 “update” 标记，或 **Restart N sessions for the update** 时，侧边栏才会在该标签页中输入以下两行，且仅此两行：

```
/exit
claude --resume <会话的 id>
```

输入之前，它会当场检查该标签页：Claude Code 必须停在空的输入框。如果它正在工作、有问题等你回答，或输入框里已有文字，就什么都不输入，并在面板中说明原因。第二行只在 shell 提示符重新出现后才输入（依靠 iTerm2 的 Shell Integration）；如果 15 秒内没有出现，就不再输入任何内容。fwdbuilder 无法让侧边栏输入任何东西；第一次重启时会先显示将要输入的确切文本。

## 更新与卸载

**更新**：再次运行安装命令，然后重启 iTerm2。

**卸载**：

```bash
rm "$HOME/Library/Application Support/iTerm2/Scripts/AutoLaunch/agentsidebar.py"
pkill -f 'bin/agentsidebar'
rm -rf "$HOME/.local/share/agentsidebar"
```

只想关闭自动启动时，只删第一行的脚本即可，之后仍可手动运行 `"$HOME/.local/share/agentsidebar/venv/bin/agentsidebar"`。

面板空白或卡住时，运行 `"$HOME/.local/share/agentsidebar/venv/bin/agentsidebar" --reload-panel` 重建面板，不影响终端会话。不想自动启动时，可以保持 `agentsidebar` 命令在一个标签页里运行，`Ctrl+C` 停止；需要固定端口时加 `--port 50123`。

<details>
<summary>从源码安装（开发者）</summary>

先完成上面的 iTerm2 配置，再在 iTerm2 中执行：

```bash
git clone https://github.com/madebyfwd/agentsidebar.git
cd agentsidebar
uv sync
uv run agentsidebar                       # 手动运行；Ctrl+C 停止
uv run agentsidebar --install-autolaunch  # 可选：随 iTerm2 自动启动
```

也可以用本地仓库运行安装脚本：`bash install.sh --source .`（`--no-autolaunch` 不设置自动启动，`--force-autolaunch` 覆盖已有的启动脚本，`--help` 查看全部选项）。

开发命令：

```bash
uv run pytest            # 测试
uv run ruff check src/   # lint
uv run mypy src/         # 类型检查
```

模块职责与数据流见 [Python 架构说明](docs/architecture.md)。

</details>

## iTerm2 退出后标签页消失

更新 iTerm2 后面板为空白：iTerm2 可能会要求重新安装它的 Python 运行时。请同意并等待安装完成，面板随后就会出现。

iTerm2 默认遵循 macOS 的“退出应用时关闭窗口”（系统设置 > 桌面与程序坞），该选项默认开启。取消勾选它，并在 iTerm2 设置 > General > Startup 中保留 “Use System Window Restoration Setting”。会丢失标签页时，面板会显示提示；它只读取这些设置，从不修改。

## 检测原理

通过本地 CLI 进程识别智能体会话，再结合子进程、系统活动信号和终端屏幕提示判断是否在处理任务；从运行转为空闲时显示 **done**。屏幕提示目前只匹配英文文本。细节见[进程检测](src/agentsidebar/detector.py)和[屏幕信号](src/agentsidebar/screen_signals.py)。

## 致谢与许可证

本项目是 [iterm-agents](https://github.com/faithk7/iterm-agents) 的分支（fork），由 madebyfwd 修改（改名以便与原版同时运行）。iterm-agents 衍生自 [@mkusaka](https://github.com/mkusaka) 的 [it2ag](https://github.com/mkusaka/it2ag)，详见 [NOTICE](NOTICE)。许可证 GPL-2.0，见 [LICENSE](LICENSE)。
