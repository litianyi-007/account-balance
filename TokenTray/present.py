"""Text and color for the panel. Kept separate from tk so it can be unit tested."""

from __future__ import annotations

import time
from dataclasses import dataclass

from TokenTray.store import (
    FAILED,
    IDLE,
    LOADED,
    LOADING,
    NOT_CONFIGURED,
    effective_rows,
    to_float,
    total_token_balance,
)

GREEN = "#30d158"
YELLOW = "#ffd60a"
RED = "#ff453a"
ORANGE = "#ff9f0a"
GRAY = "#8e8e93"

FILTERS = (
    ("all", "全部"),
    ("deepseek", "DeepSeek"),
    ("volc", "火山引擎"),
    ("zhipu", "智谱"),
)

TITLES = {
    "deepseek": "DeepSeek 开放平台",
    "volc": "火山引擎",
    "zhipu": "智谱开放平台",
}

UNCONFIGURED = {
    "deepseek": "尚未配置 API Key。到设置里保存后即可查询。",
    "volc": "尚未配置 AK/SK。到设置里保存后即可查询。",
    "zhipu": "尚未配置 API Key。到设置里保存后即可查询。",
}


@dataclass(frozen=True)
class RowView:
    provider: str
    title: str
    color: str
    status: str
    amount: str


@dataclass(frozen=True)
class CardView:
    provider: str
    title: str
    subtitle: str
    dot: str
    dot_label: str
    kind: str
    message: str
    symbol: str
    amount: str
    caption: str
    chips: tuple[str, ...]
    extra: str
    details: tuple[tuple[str, str], ...]
    note: str
    note_color: str


def _brief(state) -> str:
    if state.kind == IDLE:
        return "idle"
    if state.kind == LOADING:
        return "查询中…"
    if state.kind == LOADED:
        return "已加载"
    if state.kind == NOT_CONFIGURED:
        return "未配置"
    return f"失败:{state.error}"


def debug_status(store) -> str:
    return (
        f"DeepSeek: {_brief(store.get('deepseek'))}"
        f" · 火山: {_brief(store.get('volc'))}"
        f" · 智谱: {_brief(store.get('zhipu'))}"
    )


def deepseek_status(store) -> str:
    state = store.get("deepseek")
    if state.kind == IDLE:
        return "未查询"
    if state.kind == LOADING:
        return "查询中…"
    if state.kind == NOT_CONFIGURED:
        return "未配置"
    if state.kind == FAILED:
        return "查询失败"
    return "可调用" if state.data.get("is_available") else "余额不足"


def volc_status(store) -> str:
    state = store.get("volc")
    if state.kind == IDLE:
        return "未查询"
    if state.kind == LOADING:
        return "查询中…"
    if state.kind == NOT_CONFIGURED:
        return "未配置"
    if state.kind == FAILED:
        return "查询失败"
    arrears = to_float(state.data.get("ArrearsBalance")) or 0
    return "有欠费" if arrears > 0 else "正常"


def zhipu_status(store) -> str:
    """Summary line is status only. Amounts stay on the card and the row."""
    state = store.get("zhipu")
    if state.kind == IDLE:
        return "未查询"
    if state.kind == LOADING:
        return "查询中…"
    if state.kind == NOT_CONFIGURED:
        return "未配置"
    if state.kind == FAILED:
        return "查询失败"
    return "正常"


def status_line(store) -> str:
    return f"DeepSeek {deepseek_status(store)} · 火山 {volc_status(store)} · 智谱 {zhipu_status(store)}"


def total_text(store) -> str:
    total = store.total_cny()
    if total is None:
        return "——"
    return f"{total:.2f}"


def format_updated(timestamp: float | None, background: bool) -> str:
    if background:
        return "正在更新…"
    if not timestamp:
        return "尚未查询"
    return "上次更新 " + time.strftime("%H:%M:%S", time.localtime(timestamp))


def format_token_amount(value: float) -> str:
    absolute = abs(value)
    if absolute >= 100_000_000:
        return f"{value / 100_000_000:.2f}亿"
    if absolute >= 10_000:
        return f"{value / 10_000:.2f}万"
    return f"{value:.0f}"


def _percent(value) -> str:
    number = to_float(value)
    if number is None:
        return "—"
    return f"{number:.1f}%"


def tokens_window_percentage(quota: dict | None):
    limits = ((quota or {}).get("data") or {}).get("limits") or []
    for limit in limits:
        if limit.get("type") == "TOKENS_LIMIT" and limit.get("unit") == 3:
            return to_float(limit.get("percentage"))
    for limit in limits:
        if limit.get("type") == "TOKENS_LIMIT":
            return to_float(limit.get("percentage"))
    return None


def _quota_color(pct) -> str:
    if pct is None:
        return GREEN
    if pct >= 90:
        return RED
    if pct >= 70:
        return YELLOW
    return GREEN


def _headline_currency(balance: dict) -> tuple[str, dict | None]:
    infos = balance.get("balance_infos") or []
    chosen = next((info for info in infos if info.get("currency") == "CNY"), None)
    if chosen is None and infos:
        chosen = infos[0]
    symbol = "¥" if chosen and chosen.get("currency") == "CNY" else "$"
    return symbol, chosen


def _money(value) -> str | None:
    number = to_float(value)
    if number is None:
        return None
    return f"¥{number:.2f}"


def _model_name(item: dict) -> str:
    return str(item.get("modelCode") or item.get("modelName") or "?")


def _model_spend(item: dict):
    for key in ("spendAmount", "amount", "spend"):
        if item.get(key) is not None:
            return to_float(item.get(key))
    return None


def _short_reset(value: str) -> str:
    text = str(value).replace("T", " ")
    for separator in ("+", "Z"):
        if separator in text:
            text = text.split(separator, 1)[0]
    text = text.strip()
    if text.count(":") >= 2:
        text = text.rsplit(":", 1)[0]
    return text


def _limit_name(limit: dict) -> str:
    kind = limit.get("type")
    unit = limit.get("unit")
    if kind == "TOKENS_LIMIT":
        if unit == 3:
            return "5h Token 窗口"
        if unit == 6:
            return "周配额"
        return "Token 额度"
    if kind == "TIME_LIMIT":
        return "时间额度"
    return str(kind or "额度")


def summary_rows(store) -> list[RowView]:
    return [_row(store, name) for name in ("deepseek", "volc", "zhipu")]


def _row(store, provider: str) -> RowView:
    state = store.get(provider)
    title = {"deepseek": "DeepSeek", "volc": "火山引擎", "zhipu": "智谱"}[provider]
    if state.kind in (IDLE, LOADING):
        return RowView(provider, title, ORANGE, "查询中…", "——")
    if state.kind == NOT_CONFIGURED:
        return RowView(provider, title, GRAY, "未配置", "——")
    if state.kind == FAILED:
        return RowView(provider, title, RED, "查询失败", "——")
    if provider == "deepseek":
        symbol, info = _headline_currency(state.data)
        amount = (symbol + str(info.get("total_balance"))) if info else "——"
        ok = bool(state.data.get("is_available"))
        return RowView(provider, title, GREEN if ok else YELLOW, "可调用" if ok else "余额不足", amount)
    if provider == "volc":
        arrears = to_float(state.data.get("ArrearsBalance")) or 0
        raw = state.data.get("AvailableBalance")
        amount = f"¥{raw}" if raw not in (None, "") else "——"
        return RowView(
            provider, title, RED if arrears > 0 else GREEN,
            "有欠费" if arrears > 0 else "正常", amount,
        )
    cash = _money(zhipu_cash_from_state(state.data))
    if cash is not None:
        color = GREEN
        amount = cash
    else:
        pct = tokens_window_percentage(state.data.get("quota"))
        tokens = total_token_balance(state.data.get("rows"))
        if pct is not None and (state.data.get("account") or {}).get("balance") is None:
            color = _quota_color(pct)
        elif tokens > 0:
            color = GREEN
        else:
            color = GREEN
        if pct is not None and cash is None and tokens <= 0:
            amount = "已用 " + _percent(pct)
        elif tokens > 0 and cash is None:
            amount = format_token_amount(tokens)
        else:
            amount = "——"
    return RowView(provider, title, color, "现金余额", amount)


def zhipu_cash_from_state(data: dict):
    account = (data or {}).get("account") or {}
    available = to_float(account.get("availableBalance"))
    if available is not None:
        return available
    return to_float(account.get("balance"))


def card_view(store, provider: str) -> CardView:
    state = store.get(provider)
    cred = store.cred(provider)
    title = TITLES[provider]
    subtitle = cred.masked
    if state.kind in (IDLE, LOADING):
        return _empty_card(provider, title, subtitle, ORANGE, "查询中", "loading", "正在查询余额…")
    if state.kind == NOT_CONFIGURED:
        return _empty_card(provider, title, subtitle, GRAY, "未配置", "unconfigured", UNCONFIGURED[provider])
    if state.kind == FAILED:
        return _empty_card(provider, title, subtitle, RED, "失败", "failed", state.error or "查询失败")
    if provider == "deepseek":
        return _deepseek_card(provider, title, subtitle, state.data)
    if provider == "volc":
        return _volc_card(provider, title, subtitle, state.data)
    return _zhipu_card(provider, title, subtitle, state.data)


def _empty_card(provider, title, subtitle, dot, dot_label, kind, message) -> CardView:
    return CardView(
        provider, title, subtitle, dot, dot_label, kind, message,
        "", "", "", (), "", (), "", "",
    )


def _deepseek_card(provider, title, subtitle, data: dict) -> CardView:
    symbol, info = _headline_currency(data)
    available = bool(data.get("is_available"))
    details = []
    if not available:
        note, note_color = "余额不足，API 可能无法调用", ORANGE
    else:
        note, note_color = "", ""
    for item in data.get("balance_infos") or []:
        details.append((
            str(item.get("currency") or "?"),
            f"总 {item.get('total_balance', '—')} · 赠送 {item.get('granted_balance', '—')} · 充值 {item.get('topped_up_balance', '—')}",
        ))
    chips = ()
    amount = "—"
    if info:
        amount = str(info.get("total_balance") or "—")
        chips = (
            f"赠送 {symbol}{info.get('granted_balance', '—')}",
            f"充值 {symbol}{info.get('topped_up_balance', '—')}",
        )
    return CardView(
        provider, title, subtitle,
        GREEN if available else YELLOW,
        "可调用" if available else "余额不足",
        "ready", "",
        symbol, amount, "可用额度",
        chips, "", tuple(details), note, note_color,
    )


def _volc_card(provider, title, subtitle, data: dict) -> CardView:
    arrears = to_float(data.get("ArrearsBalance")) or 0
    note = "存在欠费，请及时处理" if arrears > 0 else ""
    details = (
        ("账户 ID", str(data.get("AccountID") if data.get("AccountID") is not None else "—")),
        ("可用余额 AvailableBalance", str(data.get("AvailableBalance") or "—")),
        ("现金余额 CashBalance", str(data.get("CashBalance") or "—")),
        ("冻结金额 FreezeAmount", str(data.get("FreezeAmount") or "—")),
        ("欠费金额 ArrearsBalance", str(data.get("ArrearsBalance") or "—")),
        ("信用额度 CreditLimit", str(data.get("CreditLimit") or "—")),
    )
    chips = (
        f"现金 {data.get('CashBalance') or '—'}",
        f"冻结 {data.get('FreezeAmount') or '—'}",
        f"欠费 {data.get('ArrearsBalance') or '—'}",
    )
    credit = data.get("CreditLimit")
    extra = f"信用额度 ¥{credit}" if credit not in (None, "") else "信用额度 ¥—"
    return CardView(
        provider, title, subtitle,
        RED if arrears > 0 else GREEN,
        "有欠费" if arrears > 0 else "正常",
        "ready", "",
        "¥", str(data.get("AvailableBalance") or "—"), "可用余额",
        chips, extra, details, note, RED if note else "",
    )


def _zhipu_card(provider, title, subtitle, data: dict) -> CardView:
    account = data.get("account") or {}
    cash = zhipu_cash_from_state(data)
    quota = data.get("quota")
    pct = tokens_window_percentage(quota)
    level = ((quota or {}).get("data") or {}).get("level")
    rows = effective_rows(data.get("rows"))
    chips = []
    recharge = _money(account.get("rechargeAmount"))
    if recharge:
        chips.append(f"充值 {recharge}")
    give = to_float(account.get("giveAmount"))
    if give and give > 0:
        chips.append(f"赠送 {_money(give)}")
    spend = _money(account.get("totalSpendAmount"))
    if spend:
        chips.append(f"已消费 {spend}")
    frozen = to_float(account.get("frozenBalance"))
    if frozen and frozen > 0:
        chips.append(f"冻结 {_money(frozen)}")
    if pct is not None and not any(str(item).startswith("5h") for item in chips):
        chips.append(f"5h 已用 {_percent(pct)}")
    if level:
        chips.insert(0, str(level))
    if not chips:
        if rows:
            chips.append(f"Token 资源包 {format_token_amount(total_token_balance(rows))}")
        else:
            chips.append(f"资源包 {len(rows)} 个")
    details: list[tuple[str, str]] = []
    for label, key in (
        ("余额", "balance"),
        ("可用余额", "availableBalance"),
        ("充值金额", "rechargeAmount"),
        ("总消费", "totalSpendAmount"),
        ("今日消费", "todaySpendAmount"),
    ):
        shown = _money(account.get(key))
        if shown and (key != "todaySpendAmount" or account.get(key) is not None):
            if key == "giveAmount":
                continue
            details.append((label, shown))
    if give and give > 0:
        details.insert(3, ("赠送金额", _money(give) or "—"))
    if frozen and frozen > 0:
        details.append(("冻结金额", _money(frozen) or "—"))
    if account.get("creditStatus"):
        details.append(("信用状态", str(account.get("creditStatus"))))
    for item in account.get("modelSpendAmountList") or []:
        spent = _model_spend(item)
        details.append((f"模型 {_model_name(item)}", _money(spent) if spent is not None else "—"))
    if rows:
        details.append(("Token 资源包", f"{len(rows)} 个"))
    for row in rows:
        magnitude = row.get("tokensMagnitude")
        mag = f" ×{format_token_amount(to_float(magnitude) or 0)}" if magnitude else ""
        balance = format_token_amount(to_float(row.get("tokenBalance")) or 0)
        details.append((
            str(row.get("resourcePackageName") or "未命名资源包"),
            f"{balance}{mag} {row.get('status') or ''}".strip(),
        ))
        if row.get("suitableModel"):
            details.append(("适用模型", str(row.get("suitableModel"))))
    if quota:
        if level:
            details.append(("套餐档位", str(level)))
        for limit in ((quota.get("data") or {}).get("limits") or []):
            text = "已用 " + _percent(limit.get("percentage"))
            if limit.get("nextResetTime"):
                text += " · 重置 " + _short_reset(str(limit.get("nextResetTime")))
            details.append((_limit_name(limit), text))
            for usage in limit.get("usageDetails") or []:
                used = usage.get("usage")
                details.append((
                    f"模型 {usage.get('modelCode') or '?'}",
                    f"{used}%" if used is not None else "—",
                ))
    amount = f"{cash:.2f}" if cash is not None else "——"
    status = "可用"
    if pct is not None and pct >= 90:
        status = "额度紧张"
    elif pct is not None and pct >= 70:
        status = "额度偏高"
    return CardView(
        provider, title, subtitle,
        _quota_color(pct),
        status,
        "ready", "",
        "¥" if cash is not None else "",
        amount,
        "现金余额",
        tuple(chips),
        "",
        tuple(details),
        "余额为智谱现金账户；资源包与 Coding Plan 配额为附加信息",
        GRAY,
    )
