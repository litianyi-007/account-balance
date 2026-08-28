"""Cell value model and coercion helpers.

Excel cells hold one of: float, int, str, bool, None (empty).  We keep Python
types and provide Excel-flavoured coercion rules used by the formula engine.
"""

from __future__ import annotations

from typing import Any, Optional, Union

CellValue = Union[float, int, str, bool, None]

# ---------------------------------------------------------------------------
# Error codes (Excel-style)
# ---------------------------------------------------------------------------

class ErrorValue(Exception):
    """Carries an Excel-style error code, e.g. #DIV/0!."""

    def __init__(self, code, message: str = "") -> None:
        if isinstance(code, ErrorValue):
            code = code.code
        super().__init__(code)
        self.code = code
        self.message = message

    def __str__(self) -> str:
        return self.code + (f" ({self.message})" if self.message else "")


DIV0 = ErrorValue("#DIV/0!")
VALUE = ErrorValue("#VALUE!")
REF = ErrorValue("#REF!")
NAME = ErrorValue("#NAME?")
CYCLE = ErrorValue("#CYCLE!")
NA = ErrorValue("#N/A!")
NUM = ErrorValue("#NUM!")

ERROR_CODES = {"#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#CYCLE!", "#N/A!", "#NUM!"}


# ---------------------------------------------------------------------------
# Coercion helpers
# ---------------------------------------------------------------------------

def is_empty(v: Any) -> bool:
    return v is None or v == ""


def to_number(v: Any) -> Optional[float]:
    """Coerce a value to float; None for values that are not numeric."""
    if is_empty(v):
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        s = v.strip().replace(",", "").replace("¥", "").replace("$", "")
        try:
            return float(s)
        except ValueError:
            return None
    return None


def to_bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    n = to_number(v)
    if n is not None:
        return n != 0
    if isinstance(v, str):
        return v.strip().lower() in ("true", "yes", "1")
    return False


def to_string(v: Any) -> str:
    if is_empty(v):
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v))
        return f"{v:g}"
    return str(v)


def number_or_raise(v: Any) -> float:
    n = to_number(v)
    if n is None:
        raise ErrorValue("#VALUE!", f"cannot coerce {v!r} to number")
    return n


def is_error_value(v: Any) -> bool:
    return isinstance(v, str) and v in ERROR_CODES


def raise_if_error(v: Any) -> None:
    """Propagate Excel error strings (e.g. cell holding #DIV/0!)."""
    if is_error_value(v):
        raise ErrorValue(v)


def clean_number(v: float) -> float:
    if v != v or v in (float("inf"), float("-inf")):
        raise ErrorValue("#NUM!", "non-finite numeric result")
    return v
