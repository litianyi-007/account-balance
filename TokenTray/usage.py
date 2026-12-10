"""Last-24-hour usage and request prices for the three providers.

What each credential can actually read:

* DeepSeek's API key only has the balance endpoint. Call history lives behind
  the platform login token. The prices shown here are the published list
  prices, not this account's settlement prices.
* Volcengine Ark (AK/SK) returns hourly inference totals via GetInferenceUsage
  and the account's inference catalog prices via ListModelChargeItems. It does
  not return one row per HTTP request.
* Zhipu's API key can read the daily expense bill. Rows are billing lines
  (input / cache / output), not individual requests. A unit price is derived
  only when a line has both a settlement amount and a token count.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import check_balance as cb

from TokenTray.present import format_token_amount
from TokenTray.store import to_float

SHANGHAI = timezone(timedelta(hours=8))
ARK = {
    "service": "ark",
    "region": "cn-beijing",
    "endpoint": "https://ark.cn-beijing.volcengineapi.com",
    "version": "2024-01-01",
}

# Official list prices, USD per 1M tokens. Peak is Mon–Fri 09:00–12:00 and
# 14:00–18:00 Beijing time; other hours are off-peak. Source: DeepSeek pricing
# page (deepseek-flash, deepseek-v4-pro).
DEEPSEEK_LIST = (
    ("deepseek-flash", (
        ("输入 · 缓存命中", "$0.003 闲时 · $0.006 高峰"),
        ("输入 · 缓存未命中", "$0.15 闲时 · $0.30 高峰"),
        ("输出", "$0.60 闲时 · $1.20 高峰"),
    )),
    ("deepseek-v4-pro", (
        ("输入 · 缓存命中", "$0.022 闲时 · $0.044 高峰"),
        ("输入 · 缓存未命中", "$0.66 闲时 · $1.32 高峰"),
        ("输出", "$1.98 闲时 · $3.96 高峰"),
    )),
)

INFERENCE_LABELS = (
    ("InferencePrompt", "输入"),
    ("InferenceCompletion", "输出"),
    ("ContextSessionHit", "缓存命中"),
    ("ContextSessionStorage", "缓存存储"),
)


@dataclass(frozen=True)
class UsagePrice:
    model: str
    lines: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class UsageRecord:
    when: str
    title: str
    detail: str
    amount: str
    sort_key: str = ""
    requests: float = 0
    input_tokens: float = 0
    output_tokens: float = 0
    cache_tokens: float = 0


@dataclass(frozen=True)
class UsageReport:
    provider: str
    note: str
    summary: tuple[tuple[str, str], ...]
    prices: tuple[UsagePrice, ...]
    records: tuple[UsageRecord, ...]
    empty: str = ""
    error: str = ""


def usage_window(now: datetime | None = None) -> tuple[datetime, datetime]:
    current = now.astimezone(SHANGHAI) if now else datetime.now(SHANGHAI)
    if current.tzinfo is None:
        current = current.replace(tzinfo=SHANGHAI)
    return current - timedelta(hours=24), current


def deepseek_report() -> UsageReport:
    return UsageReport(
        provider="deepseek",
        note="API Key 只能查余额。调用记录在平台登录态里，当前密钥读不到。下面是官网标价，单位是美元 / 百万 tokens，不是这个账户的结算单价。高峰为工作日北京时间 9:00–12:00 和 14:00–18:00。",
        summary=(),
        prices=tuple(UsagePrice(model, lines) for model, lines in DEEPSEEK_LIST),
        records=(),
        empty="没有可查询的调用记录。",
    )


def volc_report(usage: dict, charges: list, now: datetime | None = None, price_error: str = "") -> UsageReport:
    start, end = usage_window(now)
    records = tuple(sorted(volc_records(usage, start, end), key=lambda row: row.sort_key, reverse=True))
    prices = volc_prices(charges)
    note = "方舟按小时汇总请求和 token，不提供每一条请求。单价是当前账号的推理目录价，按千 tokens。"
    if price_error:
        note += " 单价没有读到：" + price_error
    summary = ()
    if records:
        summary = (
            ("请求", _trim_number(sum(row.requests for row in records))),
            ("输入", format_token_amount(sum(row.input_tokens for row in records))),
            ("输出", format_token_amount(sum(row.output_tokens for row in records))),
            ("缓存命中", format_token_amount(sum(row.cache_tokens for row in records))),
        )
    return UsageReport(
        provider="volc",
        note=note,
        summary=summary,
        prices=prices,
        records=records,
        empty="这 24 小时没有推理用量。新调用可能要过几分钟才出现在小时汇总里。",
    )


def zhipu_report(rows: list, today_spend, now: datetime | None = None) -> UsageReport:
    start, end = usage_window(now)
    records = tuple(sorted(zhipu_records(rows, start, end), key=lambda row: row.sort_key, reverse=True))
    summary = []
    spent = to_float(today_spend)
    if spent is not None:
        summary.append(("今日消费", format_cny(spent)))
    if records:
        summary.append(("账单条数", str(len(records))))
    return UsageReport(
        provider="zhipu",
        note="费用账单按天汇总，不是每一条请求。近 24 小时对应今天和昨天。单价只在账单同时给出结算金额和 token 数时折算，单位是元 / 百万 tokens。",
        summary=tuple(summary),
        prices=(),
        records=records,
        empty="今天和昨天没有费用账单。套餐内调用不会出现在现金账单里。",
    )


def load_usage(provider: str, secret: dict, now: datetime | None = None) -> UsageReport:
    if provider == "deepseek":
        return deepseek_report()
    if provider == "volc":
        start, end = usage_window(now)
        usage = cb.call_volc(
            secret["ak"], secret["sk"], "GetInferenceUsage",
            {
                "QueryInterval": "Hour",
                "StartTime": start.date().isoformat(),
                "EndTime": (end.date() + timedelta(days=1)).isoformat(),
            },
            **ARK,
        )
        charges: list = []
        price_error = ""
        try:
            charges = _volc_charge_pages(secret["ak"], secret["sk"])
        except RuntimeError as exc:
            price_error = str(exc)
        return volc_report(usage, charges, now, price_error)
    months = []
    start, end = usage_window(now)
    for moment in (end, start):
        month = moment.strftime("%Y-%m")
        if month not in months:
            months.append(month)
    rows: list = []
    for month in months:
        rows.extend(cb.query_zhipu_expense_bills(secret["key"], month))
    today = None
    try:
        today = cb.query_zhipu_account(secret["key"]).get("todaySpendAmount")
    except RuntimeError:
        today = None
    return zhipu_report(rows, today, now)


def sample_usage(provider: str) -> UsageReport:
    if provider == "deepseek":
        return deepseek_report()
    if provider == "volc":
        return UsageReport(
            provider="volc",
            note="方舟按小时汇总请求和 token，不提供每一条请求。单价是当前账号的推理目录价，按千 tokens。",
            summary=(("请求", "128"), ("输入", "1.20万"), ("输出", "3400"), ("缓存命中", "800")),
            prices=(
                UsagePrice("doubao-seed-1-6", (
                    ("输入", "¥0.0008 / 千tokens"),
                    ("输出", "¥0.002 / 千tokens"),
                    ("缓存命中", "¥0.00016 / 千tokens"),
                )),
            ),
            records=(
                UsageRecord(
                    "12-10 18:00", "全部模型",
                    "128 次 · 输入 1.20万 · 输出 3400 · 缓存命中 800",
                    "1.62万 tokens", "2026-12-10 18",
                ),
            ),
            empty="",
        )
    return UsageReport(
        provider="zhipu",
        note="费用账单按天汇总，不是每一条请求。近 24 小时对应今天和昨天。单价只在账单同时给出结算金额和 token 数时折算，单位是元 / 百万 tokens。",
        summary=(("今日消费", "¥0.02"), ("账单条数", "1")),
        prices=(),
        records=(
            UsageRecord(
                "12-10", "glm-4.6 · 输入",
                "1.00万 tokens · 12 次",
                "¥0.08 · 约 ¥8 / 百万 tokens",
                "2026-12-10",
            ),
        ),
        empty="",
    )


def volc_records(usage: dict, start: datetime, end: datetime) -> list[UsageRecord]:
    fields = [item.get("Name") for item in (usage or {}).get("Fields") or [] if isinstance(item, dict)]
    index = {name: pos for pos, name in enumerate(fields) if name}
    found = []
    for raw in (usage or {}).get("Data") or []:
        if not isinstance(raw, (list, tuple)):
            continue
        day = _cell(raw, index, "Day")
        hour = _as_int(_cell(raw, index, "Hour"))
        stamp = _volc_stamp(day, hour)
        if stamp is None or stamp < start or stamp > end:
            continue
        incoming = _as_float(_cell(raw, index, "InputTokens")) or 0
        outgoing = _as_float(_cell(raw, index, "OutputTokens")) or 0
        cache = _as_float(_cell(raw, index, "CacheTokensHit")) or 0
        requests = _as_float(_cell(raw, index, "ReqCnt")) or 0
        if incoming == 0 and outgoing == 0 and cache == 0 and requests == 0:
            continue
        found.append(UsageRecord(
            when=stamp.strftime("%m-%d %H:00"),
            title="全部模型",
            detail=(
                f"{_trim_number(requests)} 次 · 输入 {format_token_amount(incoming)}"
                f" · 输出 {format_token_amount(outgoing)} · 缓存命中 {format_token_amount(cache)}"
            ),
            amount=f"{format_token_amount(incoming + outgoing + cache)} tokens",
            sort_key=stamp.strftime("%Y-%m-%d %H"),
            requests=requests,
            input_tokens=incoming,
            output_tokens=outgoing,
            cache_tokens=cache,
        ))
    return found


def volc_prices(items: list) -> tuple[UsagePrice, ...]:
    prices = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("DisplayName") or item.get("FoundationModelName") or item.get("Name") or "").strip()
        if not name:
            continue
        by_type = {}
        for charge in item.get("ChargeItems") or []:
            if isinstance(charge, dict) and charge.get("Type"):
                by_type[str(charge["Type"])] = charge
        lines = []
        for kind, label in INFERENCE_LABELS:
            charge = by_type.get(kind)
            if not charge or to_float(charge.get("Price")) is None:
                continue
            lines.append((label, _charge_text(charge)))
        if lines:
            prices.append(UsagePrice(name, tuple(lines)))
    prices.sort(key=lambda item: item.model.lower())
    return tuple(prices)


def zhipu_records(rows: list, start: datetime, end: datetime) -> list[UsageRecord]:
    found = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        stamp = _bill_stamp(_first(row, ("billingDate", "billTime", "createTime", "statisticsDate")))
        if stamp is None or stamp < start.replace(hour=0, minute=0, second=0, microsecond=0) or stamp > end:
            continue
        model = str(_first(row, ("modelCode", "modelProductName", "modelName", "productName")) or "未命名模型")
        kind = str(_first(row, ("tokenType", "usageType", "billItem")) or "").strip()
        tokens = _as_float(_first(row, ("usageCount", "tokenCount", "tokens")))
        calls = _as_float(_first(row, ("apiUsage", "requestCount", "callCount")))
        amount = _as_float(_first(row, ("settlementAmount", "dueAmount", "payAmount", "amount")))
        parts = []
        if tokens is not None:
            parts.append(f"{format_token_amount(tokens)} tokens")
        if calls is not None:
            parts.append(f"{_trim_number(calls)} 次")
        money = ""
        if amount is not None:
            money = format_cny(amount)
            if tokens and tokens > 0 and amount > 0:
                unit = amount / tokens * 1_000_000
                money += f" · 约 {format_cny(unit)} / 百万 tokens"
            elif amount == 0:
                money += " · 未扣现金"
        found.append(UsageRecord(
            when=stamp.strftime("%m-%d"),
            title=f"{model} · {kind}" if kind else model,
            detail=" · ".join(parts) or "—",
            amount=money or "—",
            sort_key=stamp.strftime("%Y-%m-%d"),
        ))
    return found


def format_cny(value) -> str:
    number = to_float(value)
    if number is None:
        return "—"
    if abs(number) >= 0.01:
        return f"¥{number:.2f}"
    text = f"{number:.6f}".rstrip("0").rstrip(".")
    return f"¥{text}" if text not in {"", "-0"} else "¥0"


def _volc_charge_pages(access_key: str, secret_key: str) -> list:
    items: list = []
    for page in (1, 2):
        result = cb.call_volc(
            access_key, secret_key, "ListModelChargeItems",
            {"PageNumber": page, "PageSize": 50, "Filter": {"FoundationModelDomain": "LLM"}},
            **ARK,
        )
        batch = result.get("Items") or []
        if not isinstance(batch, list):
            break
        items.extend(batch)
        total = result.get("TotalCount")
        if not batch or (isinstance(total, int) and len(items) >= total):
            break
    return items


def _charge_text(charge: dict) -> str:
    text = format_cny(charge.get("Price")) + _unit_suffix(charge.get("UnitCode"))
    original = to_float(charge.get("OriginalPrice"))
    price = to_float(charge.get("Price"))
    if original is not None and price is not None and abs(original - price) > 1e-9:
        text += f"（标价 {format_cny(original)}）"
    return text


def _unit_suffix(unit) -> str:
    text = str(unit or "").strip()
    return f" / {text}" if text else ""


def _cell(raw, index: dict, name: str):
    pos = index.get(name)
    if pos is None or pos >= len(raw):
        return None
    return raw[pos]


def _first(row: dict, names: tuple[str, ...]):
    for name in names:
        if row.get(name) not in (None, ""):
            return row.get(name)
    return None


def _as_float(value):
    return to_float(value)


def _as_int(value):
    number = to_float(value)
    if number is None:
        return None
    return int(number)


def _trim_number(value: float) -> str:
    if abs(value - round(value)) < 1e-6:
        return str(int(round(value)))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _volc_stamp(day, hour: int | None) -> datetime | None:
    text = str(day or "").strip()
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        try:
            year, month, day_num = int(text[0:4]), int(text[5:7]), int(text[8:10])
        except ValueError:
            return None
    elif len(text) >= 8 and text[:8].isdigit():
        year, month, day_num = int(text[0:4]), int(text[4:6]), int(text[6:8])
    else:
        return None
    try:
        return datetime(year, month, day_num, hour or 0, tzinfo=SHANGHAI)
    except ValueError:
        return None


def _bill_stamp(value) -> datetime | None:
    text = str(value or "").strip()
    if len(text) < 10:
        return None
    try:
        return datetime(int(text[0:4]), int(text[5:7]), int(text[8:10]), tzinfo=SHANGHAI)
    except ValueError:
        return None
