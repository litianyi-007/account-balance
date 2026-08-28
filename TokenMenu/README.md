# Token — macOS 菜单栏余额查看器 / macOS Menu Bar Balance Viewer

> 🛠️ **Developed by DeepSeek Harness on ClawHive** ｜ 由 DeepSeek Harness（ClawHive 平台）开发

在菜单栏常驻一个图标，点击弹出面板，同时/分别查看 **DeepSeek 开放平台**、
**火山引擎** 与 **智谱（bigmodel.cn）** 的账户余额/配额。令牌只保存在本机钥匙串，
接口与算法与仓库根目录的 `check_balance.py`（CLI）完全一致（火山引擎 V4 签名已做字节级交叉校验）。

A native macOS menu bar app (SwiftUI) showing DeepSeek / Volcengine balances and the
Zhipu GLM Coding Plan quota. Credentials live in the Keychain; signing logic is
byte-level identical to the Python CLI.

| 截图 / Screenshot | 说明 |
|---|---|
| ![All](../docs/screenshots/screenshot-all.png) | 全部视图：两侧 CNY 合计 + 概览行 / All: combined CNY total + overview rows |
| ![DeepSeek](../docs/screenshots/screenshot-deepseek.png) | DeepSeek tab |
| ![Volc](../docs/screenshots/screenshot-volc.png) | 火山引擎 tab（含信用额度）/ Volcengine tab incl. credit limit |
| ![Zhipu](../docs/screenshots/screenshot-zhipu.png) | 智谱 tab（GLM Coding Plan 配额）/ Zhipu tab (quota) |
| ![Settings](../docs/screenshots/screenshot-settings.png) | 设置窗口 / Settings window |

## 交互设计

- **菜单栏图标**：抽象派 "Token" 字标（T·O·K·E·N 几何板条拼贴，非从左到右的单词），
  模板剪影自动适配菜单栏深浅色；**只显示图标，不显示金额**，余额全部放在点开的面板里。
- **点击图标 → 弹出面板**，顶部为 **全部 / DeepSeek / 火山引擎** 分段控件，三个 tab 分工：
  - **全部**：余额汇总总览 —— 顶部汇总卡显示两侧 **CNY 合计** 与状态摘要
    （如 "DeepSeek 可调用 · 火山 正常"），下方每侧一行概览（状态点 / 掩码令牌 / 主余额），
    **点击某一行即聚焦到该侧**（切换到对应 tab 查看完整卡片）；
  - **DeepSeek**：该侧完整卡片 —— 状态点（可调用 / 余额不足）、**可用额度**（总余额，CNY 优先）、
    赠送 / 充值构成、多币种明细（可展开）、未配置 / 失败引导；
  - **火山引擎**：该侧完整卡片 —— 状态点（正常 / 有欠费）、**可用余额 + 信用额度**、
    现金 / 冻结 / 欠费构成、账户 ID 与全部科目明细（可展开）、未配置 / 失败引导；
  - **智谱**：该侧完整卡片 —— 状态点（按已用% 红/黄/绿）、**GLM Coding Plan 配额**（套餐档位、
    5h Token 窗口已用%、周配额、时间额度与按模型 usage 明细，可展开）；智谱无公开余额 API，
    此处展示官方配额接口：`GET {base}/api/monitor/usage/quota/limit`；
  - 右上角刷新按钮；
  - **数据保鲜**（stale-while-revalidate）：每次打开面板先立即显示上次查询到的数据，
    同时后台重新请求；刷新成功即更新，刷新失败保留旧数据并在底部提示
    "刷新失败，当前显示上次数据"；
  - 未配置令牌时显示引导卡。
- **设置窗口**（面板齿轮按钮或 ⌘,）：填写 DeepSeek API Key、火山 AK/SK，
  支持单边"测试连接"即时验证；令牌写入 macOS 钥匙串，绝不落盘明文。

## 构建与运行

```bash
cd TokenMenu
./build.sh          # 产物: build/Token.app
open build/Token.app
# 或安装: cp -R build/Token.app /Applications/
```

要求：macOS 13+、Xcode Command Line Tools 或完整 Xcode。无任何第三方依赖。

> 签名与钥匙串：build.sh 优先使用本机固定的 Apple Development 身份签名；构建完成后
> 自动运行 `swift test --filter TightenACL`，把钥匙串项的 ACL 同步为**仅最新构建可访问**
> （SecTrustedApplication 基于构建时的签名，重建后会变化），因此重建后无需再授权。
> 找不到签名身份时 fallback 到 ad-hoc（每次重建首次读取会弹窗，点"始终允许"一次即可）。
> 需要跳过 ACL 同步时用 `./build.sh --skip-acl`。

## 手动验证

1. `swift test` 通过（含火山签名向量回归测试）；
2. 首次启动 → 点齿轮 → 填入令牌 → "测试连接"绿标；
3. 面板应显示两边余额，与控制台（DeepSeek 用量页 / 火山费用中心账户总览）一致；
   「全部」tab 的 CNY 合计 = DeepSeek CNY 总余额 + 火山可用余额；
4. 菜单栏图标为纯色抽象字标，说明模板渲染正常。

## 目录结构

```
TokenMenu/
├── Package.swift
├── build.sh                  # 一键构建 .app（编译→图标→签名）
├── Resources/Info.plist
├── Sources/
│   ├── TokenCore/            # 逻辑库（可单测）
│   │   ├── Models.swift      # 两端响应模型
│   │   ├── DeepSeekClient.swift
│   │   ├── VolcClient.swift
│   │   ├── VolcSigner.swift  # V4 签名（与官方 SDK 交叉校验）
│   │   ├── KeychainStore.swift  # 钥匙串令牌存储 + 掩码
│   │   ├── BalanceStore.swift   # 状态 / 刷新 / 凭证解析
│   │   └── TokenIcon.swift      # 抽象 Token 图标绘制
│   └── TokenMenu/            # 应用壳
│       ├── TokenMenuApp.swift
│       ├── main.swift        # 含 --render-icons 渲染模式
│       ├── BalancePanel.swift   # 面板：全部/DeepSeek/火山 三个 tab
│       └── SettingsView.swift
└── Tests/TokenMenuTests/
```

## 🔒 安全性说明 / Security Notes

- **密钥处理**：令牌只存于钥匙串（SecureField 输入、掩码展示），绝不写盘明文；
  CLI 只读环境变量 / `.env`（已 gitignore），任何输出中的密钥均掩码。
- **钥匙串 ACL**：仅允许 Token.app 本体访问（`SecTrustedApplication`），本机其他进程
  读不到 API 密钥；`build.sh` 每次构建后同步 ACL（`--skip-acl` 可跳过）。
- **日志**：`/tmp/token-debug.log`（`0600`）只记录密钥长度与状态，不含密钥内容。
- **传输**：全 HTTPS，默认证书校验。
- **审查记录**（2026-08）：排查并修复了面板不显示数据的多重根因（ScrollView 高度塌陷、
  SwiftUI 布局死循环、视图渲染路径同步读钥匙串、`.task` 取消刷新任务），
  并收紧钥匙串 ACL、加固日志权限；代码中无硬编码密钥、无真实密钥泄漏。

## 🧪 运维工具 / Ops Utilities

| 命令 | 用途 |
|---|---|
| `build/Token.app/Contents/MacOS/Token --self-test` | 自检：当前签名能否读取钥匙串令牌（只输出长度） |
| `TokenMenu --render-screenshots <dir>` | 离屏渲染产品截图（示例数据） |
| `swift test --filter TightenACL` | 把钥匙串 ACL 同步为指定 Token.app（`TOKEN_APP_PATH`） |
