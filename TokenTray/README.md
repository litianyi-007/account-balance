# Token — Windows 通知区域余额查看器 / Windows Tray Balance Viewer

在任务栏通知区域常驻一个图标，点击弹出面板，查看 **DeepSeek**、**火山引擎** 与 **智谱** 的账户余额。
查询实现与仓库根目录的 `check_balance.py` 相同；令牌写入 **Windows 凭据管理器**，不落盘明文。

A notification-area app for the same three providers. It reuses the CLI’s HTTP and Volcengine V4
signing code. Secrets go to Windows Credential Manager.

| 截图 | 说明 |
|---|---|
| ![全部](../docs/screenshots/screenshot-windows.png) | 全部：CNY 合计 + 每家一行 |
| ![智谱](../docs/screenshots/screenshot-windows-zhipu.png) | 智谱现金余额 |
| ![设置](../docs/screenshots/screenshot-windows-settings.png) | 设置：掩码展示，输入框不回填明文 |

## 运行

需要 Python 3.8+，并带 tkinter（python.org 安装器默认包含）。没有第三方包。

```bat
TokenTray\run.bat
```

或：

```powershell
powershell -File TokenTray\run.ps1          # 启动
powershell -File TokenTray\run.ps1 -Install # 开机启动 + 开始菜单
powershell -File TokenTray\run.ps1 -Uninstall
python -m TokenTray                          # 在仓库根目录
python -m TokenTray --self-test              # 只打印凭据是否存在，以及长度
```

图标在通知区域，可能收在「显示隐藏的图标」里。左键打开面板，拖动标题栏或空白处可移动；点标题栏的 ▴，或点到面板外面，会收成胶囊，再点胶囊展开。面板底部可以刷新、打开设置或退出。

未配置任何令牌时，启动后会直接打开面板。

## 编译客户端

```powershell
powershell -File TokenTray\build.ps1
```

产物是 `TokenTray\dist\Token.exe`（单文件，无控制台）。脚本结束时会把它启动起来。重新编译前请先退出通知区域里的 Token，否则文件会被占用。

## 交互

与 macOS 版同一套信息：

- 展开面板先给出三家合计，下面每家一张卡片：主余额、构成、可展开明细。标题下的一行只写各家是否正常。
- 拖动标题栏、卡片空白处或胶囊本身可移动窗口；靠近屏幕边缘时会轻轻贴边。
- 点标题栏 ▴，或点到展开面板的外面，窗口会收成胶囊。胶囊左侧是合计，右侧是三家金额。点胶囊展开；点胶囊上的 ×，或再点一次托盘图标，可关掉。展开时按 Esc 也会关掉。
- 底部「刷新」「设置」「退出」分别重新查询、打开凭据、退出程序。
- 打开面板先显示上次结果，再在后台刷新。刷新失败时保留旧数据，并提示「刷新失败，当前显示上次数据」。
- 已有刷新在进行时，再次打开不会取消它。

## 凭据

优先级：环境变量（以及仓库里被 gitignore 的 `.env`）高于凭据管理器。

| 账户 | 环境变量 | 凭据名 |
|---|---|---|
| DeepSeek | `DEEPSEEK_API_KEY` | `Token:deepseek.api_key` |
| 火山引擎 | `VOLC_ACCESS_KEY` / `VOLC_SECRET_KEY` | `Token:volc.access_key` / `Token:volc.secret_key` |
| 智谱 | `ZHIPU_API_KEY` | `Token:zhipu.api_key` |

设置页只显示掩码（前 4 位与后 4 位）。输入框是密码框，保存后清空，不会把密钥打进日志。
调试日志在 `%LOCALAPPDATA%\Token\token-debug.log`，只记状态和来源。

## 测试

```bat
python -m unittest tests.test_token_tray
```

覆盖合计、失败时保留旧数据、环境变量优先、凭据管理器读写，以及预览窗口能画出面板和设置页且不出现完整密钥。
