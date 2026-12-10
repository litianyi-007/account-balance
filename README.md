# Token · 账户余额查询工具 / Account Balance Menu Bar App

> 🛠️ **dev by DeepSeek Harness on ClawHive** · 由 DeepSeek Harness 在 ClawHive 上开发

<p align="left">
  <a href="https://github.com/deepseek-ai/deepseek-harness" title="DeepSeek Harness 黑鲸"><img src="docs/brand/deepseek-harness-whale.svg" width="76" height="76" alt="DeepSeek Harness 黑鲸 / Black Whale" title="DeepSeek Harness — 黑鲸 / Black Whale"/></a>
  &nbsp;&nbsp;
  <a href="http://yunxin.163.com/promotion/clawhive" title="ClawHive 帝王蟹（网易智企）"><img src="docs/brand/clawhive-crab.png" width="76" height="76" alt="ClawHive 帝王蟹产品标识 / King Crab" title="ClawHive — 帝王蟹 / King Crab"/></a>
  &nbsp;
  <sub><i>标识来源 / Sources: DeepSeek Harness 官方仓库 deepseek-ai/deepseek-harness · ClawHive 官方应用图标（clawhive-app resources/tray/tray-icon.png）</i></sub>
</p>

> 一个同时查询 **DeepSeek 开放平台**、**火山引擎（Volcengine）** 与 **智谱（bigmodel.cn）** 账户余额/配额的
> 轻量工具：纯 Python 标准库 CLI + 原生 macOS 菜单栏应用（SwiftUI）+ Windows 通知区域托盘应用。
>
> A lightweight tool that checks **DeepSeek**, **Volcengine** and **Zhipu (bigmodel.cn)** balances/quotas
> at a glance: a zero-dependency Python CLI, a native macOS menu bar app (SwiftUI), and a Windows tray app.

| English | 中文 |
|---|---|
| Menu bar / tray app keeps your API balance one click away | 菜单栏或通知区域常驻，余额一触即达 |
| CLI works everywhere Python runs | CLI 纯标准库，随处可跑 |
| Tokens live in the OS vault, never on disk in plaintext | 令牌存于系统凭据库（钥匙串 / 凭据管理器），绝不落盘明文 |

---

## ✨ Features / 功能特性

- **macOS menu bar app (Token)** — a status item + a popover panel showing both providers:
  - **All / 全部**: combined CNY total and per-provider overview rows (click a row to focus it);
  - **DeepSeek**: available balance (total, CNY first), granted / topped-up breakdown, per-currency details;
  - **Volcengine**: available balance + **credit limit**, cash / frozen / arrears breakdown, account ID and all fields returned by the API;
  - **Zhipu (智谱)**: **cash balance** (live-verified `query-customer-account-report`: balance/available, top-up & grant, spend, frozen, credit status) plus Token resource-package balance and GLM Coding Plan quota (optional add-ons).
  - **stale-while-revalidate**: every panel open shows the last-known data instantly, then
    re-queries in the background; a failed refresh keeps the last data with a hint (never blanks).
- **Windows tray app (Token)** — the same panel in the notification area. Left-click opens it,
  the gear opens settings, and tokens go to **Windows Credential Manager** (not a plaintext file).
  See `TokenTray/README.md`.
- **CLI (`check_balance.py`)** — `all` / `deepseek` / `volc` / `zhipu`, `--json` output, masks every key in output.
- **Security first** — credentials are read from environment variables, a gitignored `.env`,
  the macOS Keychain, or Windows Credential Manager. Every displayed key is masked.
- **Zero third-party dependencies** — Python standard library; Swift package with no external packages.
  The Windows UI uses tkinter and Win32, both shipped with Windows Python.
- **Byte-level verified Volcengine V4 signing** — Swift implementation cross-checked against the
  official Go SDK vectors (`swift test`).

## 📸 Screenshots / 截图

| All view / 全部视图 | DeepSeek tab | Volcengine tab | Zhipu tab | Settings / 设置 |
|---|---|---|---|---|
| ![All](docs/screenshots/screenshot-all.png) | ![DeepSeek](docs/screenshots/screenshot-deepseek.png) | ![Volc](docs/screenshots/screenshot-volc.png) | ![Zhipu](docs/screenshots/screenshot-zhipu.png) | ![Settings](docs/screenshots/screenshot-settings.png) |

*(Sample data shown. / 截图使用示例数据。)*

Windows tray / Windows 通知区域（示例数据）：

| All / 全部 | Zhipu / 智谱 | Settings / 设置 |
|---|---|---|
| ![Windows all](docs/screenshots/screenshot-windows.png) | ![Windows Zhipu](docs/screenshots/screenshot-windows-zhipu.png) | ![Windows settings](docs/screenshots/screenshot-windows-settings.png) |

## 🚀 Quick Start / 快速开始

### Option A: Python CLI

```bash
cd account-balance

# credentials via environment variables
export DEEPSEEK_API_KEY=sk-xxxx
export VOLC_ACCESS_KEY=AKLTxxxx
export VOLC_SECRET_KEY=xxxx

python3 check_balance.py all          # DeepSeek + Volcengine + Zhipu
python3 check_balance.py deepseek     # one side only
python3 check_balance.py zhipu        # Zhipu cash balance (+ packages & quota)
python3 check_balance.py all --json   # machine-readable output
```

Or copy `.env.example` to `.env` (gitignored) and fill in real keys.

### Option B: macOS menu bar app (Token)

```bash
cd TokenMenu
./build.sh                 # builds build/Token.app (compile → icons → sign → keychain ACL sync)
open build/Token.app       # or: cp -R build/Token.app /Applications/
```

Open the panel via the menu bar icon → gear button (or `⌘,`) → save your tokens to the
Keychain (SecureField, masked display). **First keychain access may ask for permission
once** — click “Always Allow” and enter your login password; with the fixed code-signing
identity used by `build.sh`, later rebuilds stay authorized (see Security below).

### Option C: Windows tray app (Token)

Requires Python 3.8+ with tkinter (the default python.org installer). No extra packages.

```bat
cd account-balance
TokenTray\run.bat
```

Or `powershell -File TokenTray\run.ps1`. The icon sits in the notification area (check the
overflow arrow). Left-click opens the panel; the gear saves tokens into
**Windows Credential Manager**. `run.ps1 -Install` adds a Startup shortcut,
`-Uninstall` removes it.

Environment variables and a gitignored `.env` still override the saved tokens, same as the CLI.

## 🔌 APIs & Fields / 接口与字段

### DeepSeek — `GET https://api.deepseek.com/user/balance`

| Field | Meaning |
|---|---|
| `is_available` | Whether the balance is sufficient to call APIs |
| `balance_infos[]` | Per-currency: `total_balance` (total), `granted_balance` (unexpired grant), `topped_up_balance` (top-up) |

### Volcengine — `POST https://billing.volcengineapi.com/` `QueryBalanceAcct`

| Field | Meaning |
|---|---|
| `AccountID` | Account ID |
| `AvailableBalance` | Available balance |
| `CashBalance` / `FreezeAmount` / `ArrearsBalance` / `CreditLimit` | Cash / frozen / arrears / **credit limit** |

### Zhipu (bigmodel.cn) — Cash balance, token packages & Coding Plan quota

**Cash account balance** (primary, live-verified) — `GET https://bigmodel.cn/api/biz/account/query-customer-account-report`

| Field | Meaning |
|---|---|
| `data.balance` / `data.availableBalance` | Cash balance (¥) — available first |
| `data.rechargeAmount` / `data.giveAmount` | Top-up / granted amounts |
| `data.totalSpendAmount` / `data.todaySpendAmount` | Total / today spend |
| `data.frozenBalance` / `data.creditStatus` | Frozen amount / credit status |
| `data.modelSpendAmountList[]` | Per-model spend (when present) |

**Token resource packages** — `GET https://bigmodel.cn/api/biz/tokenAccounts/list/my`

| Field | Meaning |
|---|---|
| `rows[].tokenBalance` / `tokensMagnitude` | Remaining tokens in the resource package |
| `rows[].status` | `EFFECTIVE` / `EXPIRED` ... (effective packages shown first) |
| `rows[].resourcePackageName` / `suitableModel` | Package name & applicable models |

**Coding Plan quota** — `GET {base}/api/monitor/usage/quota/limit` (optional)`

| Field | Meaning |
|---|---|
| `data.level` | GLM Coding Plan tier |
| `limits[].type` / `unit` | `TOKENS_LIMIT` unit=3 → 5h token window; unit=6 → weekly quota; `TIME_LIMIT` → time quota |
| `limits[].percentage` / `nextResetTime` | Usage % and reset time |
| `usageDetails[]` | Per-model usage breakdown (TIME_LIMIT) |

> **Note**: The cash-account endpoint was verified live (`balance=99.98` returned for a
> real API key). Token packages & Coding Plan quota are additive and silently skipped
> when absent. Auth is `Bearer <ZHIPU_API_KEY>` in all cases.

> These are account balances/limits, not model RPM/TPM quotas or resource-package remaining.

## 🔒 Security / 安全说明

- **Credentials** are only read from environment variables, a gitignored `.env`, the macOS
  Keychain, or Windows Credential Manager. They are never hard-coded, never printed in full
  (always masked, e.g. `sk-a****5678`), and never written to disk in plaintext by the app.
- **Keychain ACL** is scoped to the app itself (`SecTrustedApplication`): other local
  processes cannot read your API keys. `build.sh` uses a **fixed Apple Development
  identity** when available (stable signing → stable keychain authorization) and
  re-syncs the ACL after each build (`--skip-acl` to opt out). If your machine has no
  signing identity it falls back to ad-hoc (each rebuild then asks once — click “Always Allow”).
- **Transport**: HTTPS everywhere, default certificate validation (Swift `URLSession` /
  Python `urllib`).
- **Audit** (2026-08): reviewed key handling, logging (no secrets, `0600` log file),
  git contents (no leaked keys) and keychain ACLs; see the Security section in
  `TokenMenu/README.md` for details.

## 🧪 Tests / 测试

```bash
# macOS app
cd TokenMenu && swift test

# Windows tray + CLI, from the repo root
python -m unittest tests.test_token_tray tests.test_zhipu_cli
```

## 🏷️ Versioning / 版本

- Semantic-ish tags: `v1.0.0` … Tagging pushes trigger the release build (see
  `.github/workflows/release.yml`) which packages `Token.app` as a downloadable artifact.
- Changelog is maintained in this README (see below).

## 📄 Changelog / 更新记录

### Windows tray (2026-12-10)
- Added a Windows notification-area app (`TokenTray`) with the same three providers,
  summary panel, and stale-while-revalidate behavior. Tokens are stored in Windows
  Credential Manager.

### v1.2.2 (2026-08-28)
- UX: 「全部」summary status line shows Zhipu as status-only (正常/查询中/未配置/失败);
  amounts stay in the Zhipu card & overview row (no longer in the status line).

### v1.2.1 (2026-08-28)
- Fixed: 「全部」total now includes **Zhipu cash balance**
  (DeepSeek CNY + Volc available + Zhipu cash); only successfully loaded providers
  are summed. Verified live: 31.17 + 58.10 + 99.98 = ¥189.25.

## 📄 Changelog / 更新记录

### v1.2.0 (2026-08-28)
- Added: Zhipu **cash account balance** via
  `GET bigmodel.cn/api/biz/account/query-customer-account-report` (live-verified:
  `balance=99.98`); shows balance/available, top-up & granted amounts, total/today
  spend, frozen amount, credit status and per-model spend.
- Token resource-package balance & Coding Plan quota remain as additive sections,
  silently skipped when absent.
- CLI prints cash balance first; `--json` includes `data.account`.

## 📄 Changelog / 更新记录

### v1.1.1 (2026-08-28)
- Fixed: Zhipu "接口返回失败" — the quota endpoint (`{code,msg,data}` envelope, not
  `success`) is only meaningful for GLM Coding Plan subscribers; non-subscribers got
  an error card.
- Added: Zhipu **Token balance** via the official tokenAccounts endpoint
  (`bigmodel.cn/api/biz/tokenAccounts/list/my`) — works with any API key; shows
  resource-package rows (balance, status, applicable models) with effective packages
  first. Quota is now an optional add-on, silently skipped when absent.
- Fixed: `refreshAll` was not querying the zhipu provider at all (only
  deepseek/volc); now all three providers refresh.
- Verified live: `zhipu: loaded accounts=1 total=5000000.0 quota=none`.

## 📄 Changelog / 更新记录

### v1.1.0 (2026-08-28)
- Added: **Zhipu (bigmodel.cn)** support — CLI `zhipu` target and a fourth panel tab;
  shows GLM Coding Plan quota (plan tier, 5h token window usage %, weekly quota,
  TIME_LIMIT with per-model breakdown) via the official
  `GET {base}/api/monitor/usage/quota/limit` endpoint (Bearer API key).
- Note: Zhipu exposes no public cash-balance API; official consumption details are
  web-only. The quota endpoint is battle-tested by community tooling.
- Settings: Zhipu API Key field with one-click test connection; key stored in the
  Keychain with app-only ACL.

## 📄 Changelog / 更新记录

### v1.0.1 (2026-08-19)
- Fixed: panel-open refresh race — `onAppear` + `becomeKey` double-triggered refreshes
  cancelled each other, so re-opening the panel later showed "查询失败" (all requests
  `CancellationError`). `kickRefresh` now reuses the in-flight task instead of cancelling.
- UX: stale-while-revalidate — opening the panel shows the last-known balance instantly
  while re-querying in the background; a failed refresh keeps the last data and shows a
  hint instead of an error card.
- Panel opens now always force a fresh query (no more 30-second cache window).

### v1.0.0 (2026-08-19)
- Fixed: menu bar panel now actually renders balance data — root causes were
  a zero-height `ScrollView` inside the `MenuBarExtra` window, a SwiftUI layout loop,
  synchronous Keychain access in the view body, and refresh tasks cancelled by `.task`.
- Fixed: keychain permission dialogs on every rebuild (fixed signing identity + ACL sync).
- Added: 3-tab panel (All summary / DeepSeek / Volcengine), credit limit on the Volc card,
  product screenshots, bilingual README, release pipeline on tags, `--self-test` /
  `--render-screenshots` utilities.
- Security: keychain ACL tightened to the app only; debug log hardened (`0600`).

### 0.1.0 (initial)
- CLI (`check_balance.py`) for DeepSeek + Volcengine balances.
- First menu bar app version (icon + panel).

## 📁 Layout / 目录结构

```
account-balance/
├── check_balance.py        # Python CLI (stdlib only)
├── README.md               # this file
├── .env.example            # credential template (gitignored)
├── docs/screenshots/       # product screenshots
├── TokenMenu/              # macOS menu bar app (Swift/SwiftUI)
│   ├── build.sh            # one-shot build → Token.app
│   ├── Sources/TokenCore/  # logic (models, clients, signer, keychain, store)
│   ├── Sources/TokenMenu/  # app shell (panel, settings, icon, screenshots)
│   └── Tests/              # unit tests incl. V4 signature vectors
└── TokenTray/              # Windows tray app (Python, tkinter + Win32)
    ├── token_tray.pyw      # double-click / pythonw entry
    ├── run.bat / run.ps1   # launch, or -Install for Startup
    └── README.md
```
