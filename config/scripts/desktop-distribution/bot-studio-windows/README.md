# Orca861 Windows x64 桌面版

在原 Orca 主窗口的侧栏打开「Bots」或「工作流」。在「Bots」里创建 Bot，选择 CLI、自定义名称、职责、指令及权限。点名称进入该 Agent 的原生终端对话，点设置图标编辑 Profile。工作流节点会按 Bot ID 打开同一对话。Windows 需预先安装要使用的 Agent CLI，并为相应 Profile 完成登录或模型配置。

## 在工作流中参与群组对话

在「工作流」选择一次运行，右侧「群组对话」按发言顺序显示成员回复、你的消息及阶段和轮次。窄窗口可切换到「群组对话」。选择「发给全组」可补充要求，后续步骤会读取最近的公开对话。选择「请某位成员回复」会调用这位成员，回答保存在同一讨论中。也可以从历史运行中追问，原有步骤和结果继续保留。

## 从源码打包

使用 Windows x64、Node 24 x64、项目锁定的 pnpm、Python 3.11+、Git、Visual Studio C++ Build Tools、Windows SDK、Rust 和 NSIS 3（含 x64 Unicode stub）。构建机还需要能下载项目依赖和固定版本的可嵌入 Python。在仓库根目录执行：

```powershell
.\config\scripts\desktop-distribution\bot-studio-windows\build.ps1
```

脚本按 Orca 的完整桌面发布流程构建，在 Windows 上检查主程序、内置 Python、本地服务的握手及四个 Agent 适配项。输出在 `.build/bot-studio-windows-x64` 下。安装器名为 `Orca861-Desktop-v1-Windows-x64-Setup.exe`，同目录的 `Orca861-Windows-x64.zip` 可解压运行。也可在自己的 fork 手动运行 `Orca861 Windows x64 desktop (local artifact)` 工作流。

安装向导的「选择安装位置」页支持输入路径或浏览文件夹。首次安装默认使用 `%LOCALAPPDATA%\Programs\Orca861`，升级时会显示上一次的安装目录。选择新目录可迁移已有安装。安装完成后，当前用户的桌面和开始菜单都会出现名为 Orca861 的快捷方式。卸载会移除这两个快捷方式和程序文件，保留 Bot 数据。可在 Windows「已安装的应用」中卸载。Bot 数据位于 `%USERPROFILE%\.orca861\bot-studio`，兼容上一版预览创建的 Profile。请先退出预览版，以便释放数据目录锁。旧版网页私聊记录仍在 SQLite 数据库中，原生终端使用各 CLI 自己的会话历史。

## 云服务

自有云开关与环境变量见 `resources/bot-studio/SELF-HOSTED-zh.md`。本地 Bot 和工作流由桌面应用管理。生成 Agent 回复使用所选 CLI 的账号与模型。

## 独立预览

本目录下文件名含 `preview` 的脚本仅用于旧版独立窗口。日常开发和发布完整桌面版请使用上面的 `build.ps1`。
