"""Balance state for the Windows tray app.

Query behaviour matches the macOS BalanceStore: environment variables win over
the credential vault, a failed refresh keeps the last successful payload, and
an in-flight refresh is reused instead of cancelled.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parent
else:
    ROOT = Path(__file__).resolve().parents[1]
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

import check_balance as cb

from TokenTray.credentials import (
    DEEPSEEK,
    VOLC_AK,
    VOLC_SK,
    ZHIPU,
    CredentialStore,
    MemoryCredentials,
    mask_key,
)
from TokenTray.logutil import debug_log

IDLE = "idle"
LOADING = "loading"
LOADED = "loaded"
NOT_CONFIGURED = "notConfigured"
FAILED = "failed"

PROVIDERS = ("deepseek", "volc", "zhipu")


@dataclass(frozen=True)
class CredInfo:
    configured: bool
    masked: str
    source: str


@dataclass(frozen=True)
class ProviderState:
    kind: str
    data: object = None
    error: str = ""


def to_float(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "")
    if not text or text in {"—", "-"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def deepseek_cny(data: dict) -> float | None:
    for info in data.get("balance_infos") or []:
        if info.get("currency") == "CNY":
            return to_float(info.get("total_balance"))
    return None


def volc_available(data: dict) -> float | None:
    return to_float(data.get("AvailableBalance"))


def zhipu_cash(data: dict) -> float | None:
    account = (data or {}).get("account") or {}
    available = to_float(account.get("availableBalance"))
    if available is not None:
        return available
    return to_float(account.get("balance"))


def effective_rows(rows) -> list:
    rows = list(rows or [])
    effective = [row for row in rows if row.get("status") == "EFFECTIVE"]
    return effective or rows


def total_token_balance(rows) -> float:
    return sum(to_float(row.get("tokenBalance")) or 0.0 for row in effective_rows(rows))


class LiveQueries:
    """Calls the same functions as ``check_balance.py``."""

    def deepseek(self, key: str) -> dict:
        base = os.environ.get("DEEPSEEK_BASE_URL", cb.DEEPSEEK_DEFAULT_BASE)
        return cb.query_deepseek(key, base)

    def volc(self, access_key: str, secret_key: str) -> dict:
        region = os.environ.get("VOLC_REGION", cb.VOLC_DEFAULT_REGION)
        endpoint = os.environ.get("VOLC_BILLING_ENDPOINT", cb.VOLC_DEFAULT_ENDPOINT)
        result, _meta = cb.query_volcengine(access_key, secret_key, region, endpoint)
        return result

    def zhipu(self, key: str) -> dict:
        base = os.environ.get("ZHIPU_BASE_URL", cb.ZHIPU_DEFAULT_BASE).rstrip("/")
        account = cb.query_zhipu_account(key)
        try:
            rows = cb.query_zhipu_balance(key)
        except RuntimeError:
            rows = None
        try:
            quota = cb.query_zhipu(key, base)
        except RuntimeError:
            quota = None
        return {"account": account, "rows": rows, "quota": quota}


SAMPLE_DEEPSEEK = {
    "is_available": True,
    "balance_infos": [
        {
            "currency": "CNY",
            "total_balance": "59.17",
            "granted_balance": "0.00",
            "topped_up_balance": "59.17",
        },
        {
            "currency": "USD",
            "total_balance": "1.20",
            "granted_balance": "1.20",
            "topped_up_balance": "0.00",
        },
    ],
}

SAMPLE_VOLC = {
    "AccountID": 2100000001,
    "AvailableBalance": "63.08",
    "CashBalance": "63.08",
    "FreezeAmount": "0.00",
    "ArrearsBalance": "0.00",
    "CreditLimit": "100.00",
}

SAMPLE_ZHIPU = {
    "account": {
        "balance": 99.98,
        "availableBalance": 99.98,
        "rechargeAmount": 100.0,
        "giveAmount": 0.0,
        "totalSpendAmount": 0.02,
        "todaySpendAmount": 0.0,
        "frozenBalance": 0.0,
        "creditStatus": "NOT_OPEN",
        "modelSpendAmountList": [{"modelCode": "glm-4.6", "spendAmount": 0.02}],
    },
    "rows": [
        {
            "tokenBalance": 125000000,
            "tokensMagnitude": 1,
            "status": "EFFECTIVE",
            "resourcePackageName": "GLM-4.6 资源包",
            "suitableModel": "glm-4.6",
        },
        {
            "tokenBalance": 5000,
            "tokensMagnitude": 1,
            "status": "EXPIRED",
            "resourcePackageName": "旧包",
            "suitableModel": "glm-4.5",
        },
    ],
    "quota": {
        "success": True,
        "data": {
            "level": "GLM Coding Plan Plus",
            "limits": [
                {
                    "type": "TOKENS_LIMIT",
                    "unit": 3,
                    "percentage": 12.5,
                    "nextResetTime": "2026-08-20T10:00:00+08:00",
                },
                {"type": "TOKENS_LIMIT", "unit": 6, "percentage": 40.0},
                {
                    "type": "TIME_LIMIT",
                    "percentage": 3.0,
                    "usageDetails": [{"modelCode": "glm-4.6", "usage": 0.5}],
                },
            ],
        },
    },
}


class SampleQueries:
    """Offline payloads for preview mode. Refresh never touches the network."""

    def deepseek(self, key: str) -> dict:
        return SAMPLE_DEEPSEEK

    def volc(self, access_key: str, secret_key: str) -> dict:
        return SAMPLE_VOLC

    def zhipu(self, key: str) -> dict:
        return SAMPLE_ZHIPU


class BalanceStore:
    def __init__(self, credentials, queries, environ=None) -> None:
        self.credentials = credentials
        self.queries = queries
        self.environ = os.environ if environ is None else environ
        self.states = {name: ProviderState(IDLE) for name in PROVIDERS}
        self.creds = {
            name: CredInfo(False, mask_key(""), "") for name in PROVIDERS
        }
        self.filter = "all"
        self.last_updated: float | None = None
        self.background = False
        self.last_refresh_failed: str | None = None
        self.on_change: Callable[[], None] | None = None
        self._state_lock = threading.Lock()
        self._kick_lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._in_flight = False

    def emit(self) -> None:
        callback = self.on_change
        if callback:
            callback()

    def get(self, name: str) -> ProviderState:
        with self._state_lock:
            return self.states[name]

    def cred(self, name: str) -> CredInfo:
        with self._state_lock:
            return self.creds[name]

    @property
    def any_configured(self) -> bool:
        return any(self.cred(name).configured for name in PROVIDERS)

    def _env(self, *names: str) -> str | None:
        for name in names:
            value = str(self.environ.get(name, "")).strip()
            if value:
                return value
        return None

    def resolve(self, name: str) -> tuple[CredInfo, dict]:
        if name == "deepseek":
            env_key = self._env("DEEPSEEK_API_KEY")
            key = env_key or self.credentials.load(DEEPSEEK)
            source = "环境变量" if env_key else ("凭据管理器" if key else "")
            info = CredInfo(bool(key), mask_key(key or ""), source)
            return info, {"key": key}
        if name == "volc":
            env_ak = self._env("VOLC_ACCESS_KEY", "VOLCENGINE_ACCESS_KEY")
            env_sk = self._env("VOLC_SECRET_KEY", "VOLCENGINE_SECRET_KEY")
            ak = env_ak or self.credentials.load(VOLC_AK)
            sk = env_sk or self.credentials.load(VOLC_SK)
            ok = bool(ak and sk)
            if env_ak or env_sk:
                source = "环境变量"
            elif ok:
                source = "凭据管理器"
            else:
                source = ""
            masked = f"{mask_key(ak or '')} / {mask_key(sk or '')}" if ok else mask_key("")
            return CredInfo(ok, masked, source), {"ak": ak, "sk": sk}
        env_key = self._env("ZHIPU_API_KEY", "BIGMODEL_API_KEY")
        key = env_key or self.credentials.load(ZHIPU)
        source = "环境变量" if env_key else ("凭据管理器" if key else "")
        return CredInfo(bool(key), mask_key(key or ""), source), {"key": key}

    def prime(self) -> None:
        for name in PROVIDERS:
            info, _secret = self.resolve(name)
            with self._state_lock:
                self.creds[name] = info

    def has_loaded(self) -> bool:
        return any(self.get(name).kind == LOADED for name in PROVIDERS)

    def total_cny(self) -> float | None:
        total = 0.0
        any_value = False
        deepseek = self.get("deepseek")
        if deepseek.kind == LOADED:
            value = deepseek_cny(deepseek.data)
            if value is not None:
                total += value
                any_value = True
        volc = self.get("volc")
        if volc.kind == LOADED:
            value = volc_available(volc.data)
            if value is not None:
                total += value
                any_value = True
        zhipu = self.get("zhipu")
        if zhipu.kind == LOADED:
            value = zhipu_cash(zhipu.data)
            if value is not None:
                total += value
                any_value = True
        return total if any_value else None

    def kick_refresh(self) -> None:
        with self._kick_lock:
            if self._worker and self._worker.is_alive():
                debug_log("kickRefresh: reuse running task")
                return
            self._worker = threading.Thread(
                target=self.refresh_all, name="token-refresh", daemon=True
            )
            self._worker.start()

    def refresh_all(self) -> None:
        with self._kick_lock:
            if self._in_flight:
                debug_log("refreshAll skipped (already refreshing)")
                return
            self._in_flight = True
        try:
            self.last_refresh_failed = None
            self.background = self.has_loaded()
            self.emit()
            debug_log("refreshAll start")
            threads = [
                threading.Thread(target=self.refresh_provider, args=(name,), daemon=True)
                for name in PROVIDERS
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            debug_log("refreshAll done")
        finally:
            with self._kick_lock:
                self._in_flight = False
            self.background = False
            self.emit()

    def refresh_provider(self, name: str) -> None:
        has_stale = self.get(name).kind == LOADED
        if not has_stale:
            with self._state_lock:
                self.states[name] = ProviderState(LOADING)
            self.emit()
        info, secret = self.resolve(name)
        with self._state_lock:
            self.creds[name] = info
        if not info.configured:
            debug_log(f"{name}: no credential -> notConfigured")
            with self._state_lock:
                self.states[name] = ProviderState(NOT_CONFIGURED)
                self.last_updated = time.time()
            self.emit()
            return
        debug_log(f"{name}: querying stale={has_stale} source={info.source}")
        try:
            if name == "deepseek":
                data = self.queries.deepseek(secret["key"])
            elif name == "volc":
                data = self.queries.volc(secret["ak"], secret["sk"])
            else:
                data = self.queries.zhipu(secret["key"])
        except Exception as exc:  # noqa: BLE001 - surface a single message, keep stale data
            message = str(exc) or exc.__class__.__name__
            debug_log(f"{name}: failed {message}")
            with self._state_lock:
                if has_stale:
                    self.last_refresh_failed = "刷新失败，当前显示上次数据"
                else:
                    self.states[name] = ProviderState(FAILED, error=message)
                self.last_updated = time.time()
            self.emit()
            return
        debug_log(f"{name}: loaded")
        with self._state_lock:
            self.states[name] = ProviderState(LOADED, data=data)
            self.last_updated = time.time()
        self.emit()

    def load_sample(self) -> None:
        self.credentials.save(DEEPSEEK, "sk-a1b2cdef5678")
        self.credentials.save(VOLC_AK, "AKLTexamplekey1234")
        self.credentials.save(VOLC_SK, "secretkeyvalue5678")
        self.credentials.save(ZHIPU, "zhipu-demo-key-9999")
        self.prime()
        with self._state_lock:
            self.states["deepseek"] = ProviderState(LOADED, SAMPLE_DEEPSEEK)
            self.states["volc"] = ProviderState(LOADED, SAMPLE_VOLC)
            self.states["zhipu"] = ProviderState(LOADED, SAMPLE_ZHIPU)
            self.last_updated = time.time()
            self.last_refresh_failed = None
            self.background = False
            self.filter = "all"


def make_store(*, preview: bool = False, credentials=None, queries=None, environ=None) -> BalanceStore:
    if preview:
        credentials = MemoryCredentials() if credentials is None else credentials
        queries = SampleQueries() if queries is None else queries
    else:
        credentials = CredentialStore() if credentials is None else credentials
        queries = LiveQueries() if queries is None else queries
    store = BalanceStore(credentials, queries, environ=environ)
    if preview:
        store.load_sample()
    else:
        cb.load_env()
        store.prime()
    return store
