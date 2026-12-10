"""Entry point: python -m TokenTray"""

from __future__ import annotations

import os
import sys
import threading
import traceback
from pathlib import Path

if not getattr(sys, "frozen", False):
    ROOT = Path(__file__).resolve().parents[1]
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

from TokenTray.credentials import ACCOUNTS, CredentialStore
from TokenTray.logutil import debug_log


def _install_hooks() -> None:
    def hook(exc_type, exc, tb):
        debug_log("unhandled " + "".join(traceback.format_exception(exc_type, exc, tb)))

    sys.excepthook = hook

    def thread_hook(args):
        debug_log(
            "thread " + "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        )

    threading.excepthook = thread_hook


def self_test() -> int:
    """Print whether credentials exist. Length only — never the secret."""
    store = CredentialStore()
    for account in ACCOUNTS:
        value = store.load(account)
        if store.last_error:
            print(f"{account}: error {store.last_error}")
            return 1
        if value:
            print(f"{account}: set len={len(value)}")
        else:
            print(f"{account}: missing")
    print("ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if os.name != "nt":
        print("Token 托盘应用只支持 Windows。", file=sys.stderr)
        return 2
    if "--help" in argv or "-h" in argv:
        print(
            "用法: python -m TokenTray [--preview] [--settings] [--filter all|deepseek|volc|zhipu]\n"
            "      python -m TokenTray --self-test\n"
            "      pythonw TokenTray\\token_tray.pyw"
        )
        return 0
    if "--self-test" in argv:
        return self_test()

    preview = "--preview" in argv
    if not preview:
        from TokenTray.winutil import acquire_single_instance

        if not acquire_single_instance():
            return 0

    initial = None
    if "--filter" in argv:
        index = argv.index("--filter")
        if index + 1 >= len(argv):
            print("缺少 --filter 参数", file=sys.stderr)
            return 2
        initial = argv[index + 1]

    _install_hooks()
    from TokenTray.ui import TokenApp

    app = TokenApp(preview=preview, open_settings="--settings" in argv, initial_filter=initial)
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
