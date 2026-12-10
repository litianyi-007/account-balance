#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
查询 DeepSeek、火山引擎（Volcengine）与智谱（bigmodel.cn）的账户余额/配额。
纯 Python 标准库实现，无第三方依赖（Python >= 3.8 即可）。

用法:
    python3 check_balance.py              # 查询全部（等价于 all）
    python3 check_balance.py all          # 查询全部
    python3 check_balance.py deepseek     # 只查 DeepSeek
    python3 check_balance.py volc         # 只查火山引擎
    python3 check_balance.py zhipu        # 只查智谱 GLM Coding Plan 配额
    python3 check_balance.py all --json   # JSON 输出（机器可读）

凭证来源（优先级从高到低）:
    1. 环境变量
    2. 当前工作目录（或脚本所在目录）下的 .env 文件（不入库，见 .gitignore）

环境变量:
    DEEPSEEK_API_KEY            DeepSeek 开放平台 API Key（必填，查 DeepSeek 时）
    DEEPSEEK_BASE_URL           (可选) DeepSeek API 基地址，默认 https://api.deepseek.com
    VOLC_ACCESS_KEY             火山引擎 AccessKey ID（别名 VOLCENGINE_ACCESS_KEY）
    VOLC_SECRET_KEY             火山引擎 Secret AccessKey（别名 VOLCENGINE_SECRET_KEY）
    VOLC_REGION                 (可选) 签名区域，默认 cn-north-1
    VOLC_BILLING_ENDPOINT       (可选) 费用中心 OpenAPI 地址，默认 https://billing.volcengineapi.com
    ZHIPU_API_KEY               智谱开放平台 API Key（别名 BIGMODEL_API_KEY，查智谱时）
    ZHIPU_BASE_URL              (可选) 智谱配额接口基地址，默认 https://open.bigmodel.cn，
                                国际站可设 https://api.z.ai

安全说明:
    - 本脚本从不打印完整密钥；任何输出里密钥都会被掩码。
    - 密钥只从环境变量或本地 .env 读取，.env 已被 .gitignore 忽略。
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------

TIMEOUT = 20


def mask_key(value):
    """掩码密钥：只保留前 4 位与后 4 位。"""
    if not value:
        return "<未设置>"
    if len(value) <= 8:
        return "*" * len(value)
    return value[:4] + "*" * 8 + value[-4:]


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_dotenv(path: str) -> None:
    """极简 .env 解析：KEY=VALUE 每行一个，# 开头为注释。已存在的环境变量优先。"""
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def get_secret(*names):
    """按顺序取第一个非空环境变量值。"""
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return None


def http_request(url, method="GET", body=None, headers=None, timeout=TIMEOUT):
    """发起 HTTP 请求，返回 (status, json_or_none, raw_text)。"""
    req = urllib.request.Request(url, data=body, method=method)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(raw), raw
            except json.JSONDecodeError:
                return resp.status, None, raw
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(raw), raw
        except json.JSONDecodeError:
            return e.code, None, raw
    except urllib.error.URLError as e:
        raise RuntimeError(f"网络错误: {e.reason}") from e


# ---------------------------------------------------------------------------
# DeepSeek 开放平台
# ---------------------------------------------------------------------------
# 官方文档: https://api-docs.deepseek.com/api/get-user-balance/
# 接口: GET {base}/user/balance
# 鉴权: Authorization: Bearer <DEEPSEEK_API_KEY>
# 返回: is_available(bool) + balance_infos[]，每项含 currency / total_balance /
#       granted_balance / topped_up_balance（金额字段为字符串）。

DEEPSEEK_DEFAULT_BASE = "https://api.deepseek.com"


def query_deepseek(api_key, base_url=DEEPSEEK_DEFAULT_BASE):
    url = base_url.rstrip("/") + "/user/balance"
    status, data, raw = http_request(
        url,
        method="GET",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
        },
    )
    if status != 200:
        msg = _deepseek_error_message(data, raw)
        raise RuntimeError(f"DeepSeek 接口返回 HTTP {status}: {msg}")
    if not isinstance(data, dict) or "balance_infos" not in data:
        raise RuntimeError(f"DeepSeek 返回格式异常: {raw[:300]}")
    return data


def _deepseek_error_message(data, raw):
    if isinstance(data, dict):
        err = data.get("error") or {}
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
        if data.get("message"):
            return str(data["message"])
    return raw.strip()[:300] or "(空响应)"


def format_deepseek(data):
    lines = []
    lines.append(f"状态     : is_available = {data.get('is_available')} "
                 f"({'余额充足，可调用 API' if data.get('is_available') else '余额不足，可能无法调用 API'})")
    infos = data.get("balance_infos") or []
    if not infos:
        lines.append("币种明细 : (无 balance_infos 数据)")
    for info in infos:
        cur = info.get("currency", "?")
        lines.append(f"币种 {cur}:")
        lines.append(f"  总余额    total_balance     = {info.get('total_balance', '-')}")
        lines.append(f"  赠送余额  granted_balance   = {info.get('granted_balance', '-')}")
        lines.append(f"  充值余额  topped_up_balance = {info.get('topped_up_balance', '-')}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 火山引擎费用中心 OpenAPI（billing.QueryBalanceAcct）
# ---------------------------------------------------------------------------
# 官方说明:
#   - 文档中心(费用中心): https://docs.volcengine.com/docs/6269/...
#   - 新版 OpenAPI 调用方法/签名机制: https://docs.volcengine.com/docs/6638/173358
#   - 官方 SDK(Go) 实现: volcengine/volcengine-go-sdk 的 service/billing，
#     volc-sdk-golang 的 base/sign.go（签名算法逐行对照该文件实现）。
# 接口: POST https://billing.volcengineapi.com/
#       Query: Action=QueryBalanceAcct&Version=2022-01-01
#       Body:  {}（本接口无入参，Content-Type: application/json; charset=utf-8）
# 鉴权: 火山引擎 OpenAPI 签名（HMAC-SHA256，类似 AWS SigV4），
#       需要 VOLC_ACCESS_KEY / VOLC_SECRET_KEY。
# 返回(Result): AccountID / AvailableBalance(可用余额) / CashBalance(现金余额) /
#       FreezeAmount(冻结金额) / ArrearsBalance(欠费金额) / CreditLimit(信用额度)。
#       金额字段为字符串。

VOLC_DEFAULT_ENDPOINT = "https://billing.volcengineapi.com"
VOLC_DEFAULT_REGION = "cn-north-1"
VOLC_SERVICE = "billing"
VOLC_VERSION = "2022-01-01"
VOLC_ACTION = "QueryBalanceAcct"


def _norm_query(query: dict) -> str:
    """对齐 Go SDK normquery：url.Values.Encode() 后把 '+' 换成 '%20'。"""
    return urllib.parse.urlencode(query).replace("+", "%20")


def sign_v4(access_key, secret_key, service, region, host, method, path, query, body,
            now=None):
    """
    按 volc-sdk-golang base/sign.go 的 GetSignRequest / getSignatureStr 逻辑实现。
    返回需要发送的额外请求头字典（含 Authorization）。

    now 参数仅用于测试（注入固定时间）；正常调用不传。
    """
    now = now or datetime.now(timezone.utc)
    xdate = now.strftime("%Y%m%dT%H%M%SZ")  # Go: timeFormatV4 = "20060102T150405Z"
    date = xdate[:8]                        # Go: tsDateV4
    credential_scope = f"{date}/{region}/{service}/request"
    content_type = "application/json; charset=utf-8"
    body_hash = sha256_hex(body)

    # 等价于 Go 的 requestSignMap：已有请求头 + X-Date/Host/Content-Type/X-Content-Sha256
    sign_map = {
        "content-type": content_type,
        "host": host,
        "x-date": xdate,
        "x-content-sha256": body_hash,
    }

    # Go sortHeaders: content-type/content-md5/host/x-security-token 及所有 X-* 头参与签名
    def is_signed(key: str) -> bool:
        return key in ("content-type", "content-md5", "host", "x-security-token") or key.startswith("x-")

    signed_headers = sorted(k for k in sign_map if is_signed(k))

    # Go getCanonicalHeaders: 每行 "key:value\n"，host 去掉默认端口
    canonical_headers = ""
    for key in signed_headers:
        value = sign_map[key].strip()
        if key == "host" and ":" in value:
            host_part, _, port = value.rpartition(":")
            if port in ("80", "443"):
                value = host_part
        canonical_headers += f"{key}:{value}\n"

    canonical_query = _norm_query(query)
    canonical_request = "\n".join([
        method,                       # POST
        path,                         # /
        canonical_query,              # Action=QueryBalanceAcct&Version=2022-01-01
        canonical_headers,            # 以 \n 结尾，故 join 后与 signed headers 之间有空行
        ";".join(signed_headers),
        body_hash,
    ])
    hashed_canonical_request = sha256_hex(canonical_request.encode("utf-8"))

    string_to_sign = "\n".join([
        "HMAC-SHA256",
        xdate,
        credential_scope,
        hashed_canonical_request,
    ])

    # Go signingKeyV4: 逐级 HMAC
    k_date = hmac.new(secret_key.encode("utf-8"), date.encode("utf-8"), hashlib.sha256).digest()
    k_region = hmac.new(k_date, region.encode("utf-8"), hashlib.sha256).digest()
    k_service = hmac.new(k_region, service.encode("utf-8"), hashlib.sha256).digest()
    k_signing = hmac.new(k_service, b"request", hashlib.sha256).digest()
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    authorization = (
        f"HMAC-SHA256 Credential={access_key}/{credential_scope}, "
        f"SignedHeaders={';'.join(signed_headers)}, Signature={signature}"
    )

    return {
        "Host": host,
        "Content-Type": content_type,
        "X-Date": xdate,
        "X-Content-Sha256": body_hash,
        "Authorization": authorization,
    }


def query_volcengine(access_key, secret_key, region=VOLC_DEFAULT_REGION,
                     endpoint=VOLC_DEFAULT_ENDPOINT):
    parsed = urllib.parse.urlparse(endpoint)
    host = parsed.netloc
    if not host:
        raise RuntimeError(f"火山引擎 endpoint 非法: {endpoint}")
    path = parsed.path or "/"
    query = {"Action": VOLC_ACTION, "Version": VOLC_VERSION}
    body = b"{}"  # QueryBalanceAcct 无入参，发送空 JSON 对象（与官方 SDK 一致）

    headers = sign_v4(
        access_key, secret_key, VOLC_SERVICE, region, host, "POST", path, query, body,
    )

    url = f"{endpoint.rstrip('/')}{path}?{urllib.parse.urlencode(query)}"
    status, data, raw = http_request(url, method="POST", body=body, headers=headers)

    if status != 200:
        msg = _volc_error_message(data, raw)
        raise RuntimeError(f"火山引擎接口返回 HTTP {status}: {msg}")
    if not isinstance(data, dict):
        raise RuntimeError(f"火山引擎返回格式异常: {raw[:300]}")
    meta = data.get("ResponseMetadata") or {}
    err = meta.get("Error")
    if isinstance(err, dict) and err.get("Code"):
        raise RuntimeError(f"火山引擎接口错误: [{err.get('Code')}] {err.get('Message', '')}")
    result = data.get("Result") or data  # 兼容嵌套 Result 与顶层返回
    if not isinstance(result, dict) or "AvailableBalance" not in result:
        raise RuntimeError(f"火山引擎返回中未找到 AvailableBalance: {raw[:300]}")
    return result, meta


def call_volc(access_key, secret_key, action, payload, *, service, region, endpoint, version):
    """POST a signed Volcengine OpenAPI action and return its Result object."""
    parsed = urllib.parse.urlparse(endpoint)
    host = parsed.netloc
    if not host:
        raise RuntimeError(f"火山引擎 endpoint 非法: {endpoint}")
    path = "/"
    body = json.dumps(payload or {}, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    query = {"Action": action, "Version": version}
    headers = sign_v4(access_key, secret_key, service, region, host, "POST", path, query, body)
    url = f"{endpoint.rstrip('/')}{path}?{urllib.parse.urlencode(query)}"
    status, data, raw = http_request(url, method="POST", body=body, headers=headers)
    if status != 200:
        raise RuntimeError(f"火山引擎接口返回 HTTP {status}: {_volc_error_message(data, raw)}")
    if not isinstance(data, dict):
        raise RuntimeError(f"火山引擎返回格式异常: {raw[:300]}")
    meta = data.get("ResponseMetadata") or {}
    err = meta.get("Error")
    if isinstance(err, dict) and err.get("Code"):
        raise RuntimeError(f"火山引擎接口错误: [{err.get('Code')}] {err.get('Message', '')}")
    result = data.get("Result")
    return result if isinstance(result, dict) else {}


def _volc_error_message(data, raw):
    if isinstance(data, dict):
        meta = data.get("ResponseMetadata") or {}
        err = meta.get("Error") or {}
        if isinstance(err, dict) and err.get("Code"):
            return f"[{err.get('Code')}] {err.get('Message', '')}"
    return raw.strip()[:300] or "(空响应)"


VOLC_FIELD_LABELS = [
    ("AccountID", "账户ID"),
    ("AvailableBalance", "可用余额 AvailableBalance"),
    ("CashBalance", "现金余额 CashBalance"),
    ("FreezeAmount", "冻结金额 FreezeAmount"),
    ("ArrearsBalance", "欠费金额 ArrearsBalance"),
    ("CreditLimit", "信用额度 CreditLimit"),
]


def format_volcengine(result):
    lines = []
    for field, label in VOLC_FIELD_LABELS:
        if field in result:
            lines.append(f"{label:<32} = {result[field]}")
    if not lines:
        lines.append("(未解析到余额字段)")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 智谱开放平台（bigmodel.cn）GLM Coding Plan 配额
# ---------------------------------------------------------------------------
# 说明：智谱没有公开的"现金余额" API；官方消费明细仅在网页财务总览
# （https://open.bigmodel.cn/finance/overview）可见。
# 本工具使用官方配额接口（第三方长期实测）：
#   GET {base}/api/monitor/usage/quota/limit
#   鉴权: Authorization: Bearer <API_KEY> （国内站裸 key 亦可）
#   返回: {success, data: {level, limits:[
#            {type:"TOKENS_LIMIT", unit:3|6, percentage, nextResetTime, usageDetails},
#            {type:"TIME_LIMIT", percentage, nextResetTime, usageDetails:[{modelCode, usage}]}]}}

ZHIPU_DEFAULT_BASE = "https://open.bigmodel.cn"   # 国际站: https://api.z.ai
ZHIPU_BIZ_BASE = "https://bigmodel.cn"

# 智谱没有公开的"现金余额" API；tokenAccounts 返回 Token 资源包余额
# （普通 API Key 账号适用）。查询顺序：余额（主）→ Coding Plan 配额（附加，可失败）。


def query_zhipu_account(api_key, biz_base=ZHIPU_BIZ_BASE):
    """现金账户余额：GET /api/biz/account/query-customer-account-report（实测可用）。"""
    url = biz_base.rstrip("/") + "/api/biz/account/query-customer-account-report"
    status, data, raw = http_request(
        url,
        method="GET",
        headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
    )
    if status in (401, 403):
        raise RuntimeError(f"智谱接口鉴权失败（HTTP {status}）: 请检查 ZHIPU_API_KEY 是否有效")
    if status != 200:
        msg = (data or {}).get("msg") if isinstance(data, dict) else None
        raise RuntimeError(f"智谱接口返回 HTTP {status}: {msg or raw.strip()[:200]}")
    if not isinstance(data, dict) or data.get("code") not in (200, "200"):
        msg = (data or {}).get("msg") if isinstance(data, dict) else None
        raise RuntimeError(f"智谱接口返回失败: {msg or raw.strip()[:200]}")
    d = data.get("data")
    if not isinstance(d, dict) or d.get("balance") is None:
        raise RuntimeError("响应中未找到账户余额（data.balance 缺失）")
    return d


def query_zhipu_expense_bills(api_key, month, biz_base=ZHIPU_BIZ_BASE, page_size=100, max_pages=5):
    """费用账单。按天汇总，鉴权与余额接口相同，用的是 API Key 而不是网页登录态。"""
    rows = []
    page = 1
    while page <= max_pages:
        query = urllib.parse.urlencode({
            "billingMonth": month,
            "billStatus": "",
            "modelProductName": "",
            "paymentType": "",
            "pageNum": page,
            "pageSize": page_size,
        })
        url = biz_base.rstrip("/") + "/api/finance/expenseBill/expenseBillList?" + query
        status, data, raw = http_request(
            url,
            method="GET",
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
        )
        if status in (401, 403):
            raise RuntimeError(f"智谱账单鉴权失败（HTTP {status}）: 请检查 ZHIPU_API_KEY 是否有效")
        if status != 200:
            msg = (data or {}).get("msg") if isinstance(data, dict) else None
            raise RuntimeError(f"智谱账单返回 HTTP {status}: {msg or raw.strip()[:200]}")
        if not isinstance(data, dict) or data.get("code") not in (200, "200"):
            msg = (data or {}).get("msg") if isinstance(data, dict) else None
            raise RuntimeError(f"智谱账单返回失败: {msg or raw.strip()[:200]}")
        batch = data.get("rows") or []
        if not isinstance(batch, list):
            break
        rows.extend(item for item in batch if isinstance(item, dict))
        total = data.get("total")
        if not batch or (isinstance(total, int) and len(rows) >= total):
            break
        page += 1
    return rows


def query_zhipu_balance(api_key, biz_base=ZHIPU_BIZ_BASE):
    url = biz_base.rstrip("/") + "/api/biz/tokenAccounts/list/my?pageNum=1&pageSize=50"
    status, data, raw = http_request(
        url,
        method="GET",
        headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
    )
    if status in (401, 403):
        raise RuntimeError(f"智谱接口鉴权失败（HTTP {status}）: 请检查 ZHIPU_API_KEY 是否有效")
    if status != 200:
        msg = (data or {}).get("msg") if isinstance(data, dict) else None
        raise RuntimeError(f"智谱接口返回 HTTP {status}: {msg or raw.strip()[:200]}")
    if not isinstance(data, dict) or data.get("code") not in (200, "200"):
        msg = (data or {}).get("msg") if isinstance(data, dict) else None
        raise RuntimeError(f"智谱接口返回失败: {msg or raw.strip()[:200]}")
    rows = data.get("rows") or []
    if not rows:
        raise RuntimeError("响应中未找到资源包数据（rows 为空）")
    return rows


def query_zhipu(api_key, base_url=ZHIPU_DEFAULT_BASE):
    url = base_url.rstrip("/") + "/api/monitor/usage/quota/limit"
    status, data, raw = http_request(
        url,
        method="GET",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
        },
    )
    if status in (401, 403):
        raise RuntimeError(f"智谱接口鉴权失败（HTTP {status}）: 请检查 ZHIPU_API_KEY 是否有效")
    if status != 200:
        msg = (data or {}).get("message") if isinstance(data, dict) else None
        raise RuntimeError(f"智谱接口返回 HTTP {status}: {msg or raw.strip()[:200]}")
    if not isinstance(data, dict) or data.get("success") is False:
        raise RuntimeError(f"智谱接口返回异常: {raw[:200]}")
    return data


def _fmt_token_amount(value):
    value = float(value or 0)
    if value >= 100_000_000:
        return f"{value / 100_000_000:.2f}亿"
    if value >= 10_000:
        return f"{value / 10_000:.2f}万"
    return f"{value:.0f}"


def format_zhipu_account(d):
    def m(v):
        return f"¥{float(v):.2f}" if v is not None else "—"
    lines = [f"现金余额  : {m(d.get('availableBalance') or d.get('balance'))}",
             f"充值金额  : {m(d.get('rechargeAmount'))}",
             f"赠送金额  : {m(d.get('giveAmount'))}",
             f"总消费    : {m(d.get('totalSpendAmount'))}",
             f"今日消费  : {m(d.get('todaySpendAmount'))}",
             f"冻结金额  : {m(d.get('frozenBalance'))}"]
    credit = d.get("creditStatus")
    if credit:
        lines.append(f"信用状态  : {credit}")
    for model in (d.get("modelSpendAmountList") or []):
        name = model.get("modelCode") or model.get("modelName") or "?"
        lines.append(f"  模型 {name}: {m(model.get('spendAmount') or model.get('amount'))}")
    return "\n".join(lines)


def format_zhipu_balance(rows):
    effective = [r for r in rows if r.get("status") == "EFFECTIVE"] or rows
    total = sum(float(r.get("tokenBalance") or 0) for r in effective)
    lines = [f"Token 余额 \u2500\u2500\u2500 合计 {_fmt_token_amount(total)}（{len(effective)} 个有效资源包）"]
    for r in effective:
        name = r.get("resourcePackageName") or "未命名资源包"
        balance = r.get("tokenBalance") or 0
        mag = r.get("tokensMagnitude")
        model = r.get("suitableModel") or ""
        status = r.get("status") or "?"
        line = f"  {name:<20} {_fmt_token_amount(balance)}"
        if mag:
            line += f" ×{_fmt_token_amount(mag)}"
        if model:
            line += f" (适用 {model})"
        line += f" [{status}]"
        lines.append(line)
    return "\n".join(lines)


def format_zhipu_quota(data):
    d = data.get("data") or {}
    lines = []
    level = d.get("level")
    lines.append(f"Coding Plan 档位: {level if level else '(未知)'}")
    limits = d.get("limits") or []
    if not limits:
        lines.append("配额明细 : (接口未返回 limits / 非 Coding Plan 账号)")
    for lim in limits:
        kind = lim.get("type")
        pct = lim.get("percentage")
        reset = lim.get("nextResetTime")
        reset_txt = f"，重置 {reset}" if reset else ""
        if kind == "TOKENS_LIMIT":
            unit = lim.get("unit")
            if unit == 3:
                lines.append(f"5h Token : 已用 {pct}%{reset_txt}")
            elif unit == 6:
                lines.append(f"周配额   : 已用 {pct}%{reset_txt}")
            else:
                lines.append(f"Token 额度(unit={unit}): 已用 {pct}%{reset_txt}")
        elif kind == "TIME_LIMIT":
            lines.append(f"时间额度 : 已用 {pct}%{reset_txt}")
        else:
            lines.append(f"{kind or '?':<9}: 已用 {pct}%{reset_txt}")
    return "\n".join(lines)


def run_zhipu(json_out):
    api_key = get_secret("ZHIPU_API_KEY", "BIGMODEL_API_KEY")
    if not api_key:
        raise RuntimeError("未找到 ZHIPU_API_KEY（环境变量或 .env）。"
                           "可在 https://open.bigmodel.cn/userkey/apikey 创建 API Key。")
    base = os.environ.get("ZHIPU_BASE_URL", ZHIPU_DEFAULT_BASE).rstrip("/")
    account = query_zhipu_account(api_key)
    rows = None
    try:
        rows = query_zhipu_balance(api_key)
    except RuntimeError:
        rows = None
    quota = None
    try:
        quota = query_zhipu(api_key, base)
    except RuntimeError as e:
        quota_err = str(e)
    if json_out:
        return {"provider": "zhipu", "api_key_masked": mask_key(api_key),
                "data": {"account": account, "tokenAccounts": rows, "quota": quota,
                         "quota_error": locals().get("quota_err")}}
    print("===== 智谱开放平台（bigmodel.cn）=====")
    print(f"余额接口 : GET {ZHIPU_BIZ_BASE}/api/biz/account/query-customer-account-report")
    print(f"凭证   : ZHIPU_API_KEY = {mask_key(api_key)}")
    print(format_zhipu_account(account))
    if rows:
        print()
        print(f"资源包   : GET {ZHIPU_BIZ_BASE}/api/biz/tokenAccounts/list/my")
        print(format_zhipu_balance(rows))
    if quota:
        print()
        print(f"配额接口 : GET {base}/api/monitor/usage/quota/limit")
        print(format_zhipu_quota(quota))
    elif locals().get("quota_err"):
        print()
        print(f"配额提示 : {quota_err}（不影响余额查询）")
    return None


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def load_env() -> None:
    """按优先级加载 .env：脚本目录、打包后的 exe 目录，然后是当前工作目录。"""
    here = os.path.dirname(os.path.abspath(__file__))
    load_dotenv(os.path.join(here, ".env"))
    if getattr(sys, "frozen", False):
        load_dotenv(os.path.join(os.path.dirname(sys.executable), ".env"))
    load_dotenv(os.path.join(os.getcwd(), ".env"))


def run_deepseek(json_out):
    api_key = get_secret("DEEPSEEK_API_KEY")
    if not api_key:
        raise RuntimeError("未找到 DEEPSEEK_API_KEY（环境变量或 .env）。"
                           "可在 https://platform.deepseek.com 的 API Keys 页面创建。")
    base = os.environ.get("DEEPSEEK_BASE_URL", DEEPSEEK_DEFAULT_BASE).rstrip("/")
    if json_out:
        return {"provider": "deepseek", "api_key_masked": mask_key(api_key), "data": query_deepseek(api_key, base)}
    print("===== DeepSeek 开放平台 =====")
    print(f"接口   : GET {base}/user/balance")
    print(f"凭证   : DEEPSEEK_API_KEY = {mask_key(api_key)}")
    print(format_deepseek(query_deepseek(api_key, base)))
    return None


def run_volc(json_out):
    ak = get_secret("VOLC_ACCESS_KEY", "VOLCENGINE_ACCESS_KEY")
    sk = get_secret("VOLC_SECRET_KEY", "VOLCENGINE_SECRET_KEY")
    if not ak or not sk:
        raise RuntimeError("未找到 VOLC_ACCESS_KEY / VOLC_SECRET_KEY（环境变量或 .env）。"
                           "可在 https://console.volcengine.com/iam/keymanage 创建 API 访问密钥。")
    region = os.environ.get("VOLC_REGION", VOLC_DEFAULT_REGION)
    endpoint = os.environ.get("VOLC_BILLING_ENDPOINT", VOLC_DEFAULT_ENDPOINT)
    if json_out:
        result, meta = query_volcengine(ak, sk, region, endpoint)
        return {"provider": "volc", "keys_masked": {"access": mask_key(ak), "secret": mask_key(sk)},
                "data": result, "metadata": meta}
    print("===== 火山引擎（费用中心 billing.QueryBalanceAcct）=====")
    print(f"接口   : POST {endpoint}/  (Action=QueryBalanceAcct, Version=2022-01-01)")
    print(f"凭证   : VOLC_ACCESS_KEY = {mask_key(ak)} / VOLC_SECRET_KEY = {mask_key(sk)}")
    print(f"区域   : {region}")
    result, meta = query_volcengine(ak, sk, region, endpoint)
    print(format_volcengine(result))
    return None


def main(argv):
    args = [a for a in argv if not a.startswith("-")]
    json_out = "--json" in argv
    target = args[0] if args else "all"
    if target not in ("all", "deepseek", "volc", "zhipu", "zhipuai"):
        print(__doc__)
        sys.exit(2)

    load_env()
    results = {}
    exit_code = 0

    if target in ("all", "deepseek"):
        try:
            r = run_deepseek(json_out)
            if r is not None:
                results["deepseek"] = r
        except Exception as e:  # noqa: BLE001 - 统一收口为清晰报错
            print(f"[DeepSeek] 查询失败: {e}", file=sys.stderr)
            exit_code = 1

    if target in ("all", "volc"):
        try:
            r = run_volc(json_out)
            if r is not None:
                results["volc"] = r
        except Exception as e:  # noqa: BLE001
            print(f"[火山引擎] 查询失败: {e}", file=sys.stderr)
            exit_code = 1

    if target in ("all", "zhipu", "zhipuai"):
        try:
            r = run_zhipu(json_out)
            if r is not None:
                results["zhipu"] = r
        except Exception as e:  # noqa: BLE001
            print(f"[智谱] 查询失败: {e}", file=sys.stderr)
            exit_code = 1

    if json_out:
        print(json.dumps({"results": results, "ok": exit_code == 0}, ensure_ascii=False, indent=2))

    return exit_code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
