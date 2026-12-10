"""Windows Credential Manager storage for API tokens.

Equivalent of the macOS Keychain store: secrets stay in the user credential
vault (DPAPI), never in a plaintext file. Target names are
``Token:<account>``.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from TokenTray.winutil import ERROR_NOT_FOUND, advapi32

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2

DEEPSEEK = "deepseek.api_key"
VOLC_AK = "volc.access_key"
VOLC_SK = "volc.secret_key"
ZHIPU = "zhipu.api_key"

ACCOUNTS = (DEEPSEEK, VOLC_AK, VOLC_SK, ZHIPU)


class FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


class CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_byte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


PCREDENTIALW = ctypes.POINTER(CREDENTIALW)

advapi32.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIALW), wintypes.DWORD]
advapi32.CredWriteW.restype = wintypes.BOOL
advapi32.CredReadW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(PCREDENTIALW),
]
advapi32.CredReadW.restype = wintypes.BOOL
advapi32.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
advapi32.CredDeleteW.restype = wintypes.BOOL
advapi32.CredFree.argtypes = [ctypes.c_void_p]
advapi32.CredFree.restype = None


def mask_key(value: str | None) -> str:
    """Keep the first 4 and last 4 characters. Empty becomes 「(未设置)」."""
    if not value:
        return "(未设置)"
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}****{value[-4:]}"


class MemoryCredentials:
    """In-memory stand-in used by preview mode and tests."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.last_error = ""

    def load(self, account: str) -> str | None:
        value = self.data.get(account)
        return value or None

    def save(self, account: str, value: str) -> bool:
        if not value:
            self.last_error = "空值未保存"
            return False
        self.data[account] = value
        self.last_error = ""
        return True

    def delete(self, account: str) -> bool:
        self.data.pop(account, None)
        self.last_error = ""
        return True


class CredentialStore:
    """Generic credentials under ``<prefix>:<account>``."""

    def __init__(self, prefix: str = "Token") -> None:
        self.prefix = prefix
        self.last_error = ""

    def target(self, account: str) -> str:
        return f"{self.prefix}:{account}"

    def load(self, account: str) -> str | None:
        self.last_error = ""
        target = self.target(account)
        pcred = PCREDENTIALW()
        ok = advapi32.CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.byref(pcred))
        if not ok:
            err = ctypes.get_last_error()
            if err == ERROR_NOT_FOUND:
                return None
            self.last_error = f"读取失败（{err}）"
            return None
        try:
            cred = pcred.contents
            size = int(cred.CredentialBlobSize)
            if size <= 0 or not cred.CredentialBlob:
                return None
            blob = ctypes.string_at(cred.CredentialBlob, size)
            return blob.decode("utf-8")
        finally:
            advapi32.CredFree(pcred)

    def save(self, account: str, value: str) -> bool:
        if not value:
            self.last_error = "空值未保存"
            return False
        blob = value.encode("utf-8")
        blob_buf = ctypes.create_string_buffer(blob)
        target_buf = ctypes.create_unicode_buffer(self.target(account))
        comment_buf = ctypes.create_unicode_buffer("Token account balance")
        user_buf = ctypes.create_unicode_buffer("Token")
        cred = CREDENTIALW()
        cred.Type = CRED_TYPE_GENERIC
        cred.TargetName = ctypes.cast(target_buf, wintypes.LPWSTR)
        cred.Comment = ctypes.cast(comment_buf, wintypes.LPWSTR)
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = ctypes.cast(blob_buf, ctypes.POINTER(ctypes.c_byte))
        cred.Persist = CRED_PERSIST_LOCAL_MACHINE
        cred.UserName = ctypes.cast(user_buf, wintypes.LPWSTR)
        ok = advapi32.CredWriteW(ctypes.byref(cred), 0)
        if not ok:
            self.last_error = f"保存失败（{ctypes.get_last_error()}）"
            return False
        self.last_error = ""
        return True

    def delete(self, account: str) -> bool:
        ok = advapi32.CredDeleteW(self.target(account), CRED_TYPE_GENERIC, 0)
        if not ok:
            err = ctypes.get_last_error()
            if err != ERROR_NOT_FOUND:
                self.last_error = f"删除失败（{err}）"
                return False
        self.last_error = ""
        return True
