"""Sheet & Workbook: the spreadsheet grid model.

- Sheet stores raw cell content ("42", "'text", "=SUM(A1:A4)").
- Values are computed lazily with caching; Workbook.recalc() invalidates.
- Cycle detection is enforced by an evaluation guard.
- Serialization to/from plain dicts powers the collaboration layer.
"""

from __future__ import annotations

import threading
from typing import Any, Dict, List, Optional, Tuple

from .formula import (
    cell_name, column_index, column_name, parse_cell_ref,
    collect_dependencies, evaluate_node, parse_formula, EvalGuard,
)
from .values import CellValue, ErrorValue, to_string, is_error_value


class Cell:
    """A single grid cell: raw content + cached computed value."""

    __slots__ = ("raw", "value", "dirty")

    def __init__(self, raw: Any) -> None:
        self.raw = raw
        self.value: CellValue = None
        self.dirty = True


class Sheet:
    def __init__(self, name: str = "Sheet1") -> None:
        self.name = name
        self._cells: Dict[str, Cell] = {}
        self._guard = EvalGuard()
        self._lock = threading.RLock()

    # -- accessors ----------------------------------------------------------

    @property
    def cells(self) -> Dict[str, Cell]:
        return self._cells

    def has(self, col: int, row: int) -> bool:
        return cell_name(col, row) in self._cells

    def _cell(self, coord: str, create: bool = False) -> Optional[Cell]:
        cell = self._cells.get(coord)
        if cell is None and create:
            cell = Cell(None)
            self._cells[coord] = cell
        return cell

    def get_raw(self, col: int, row: int) -> Any:
        cell = self._cell(cell_name(col, row))
        return cell.raw if cell is not None else None

    def get_raw_by_name(self, coord: str) -> Any:
        col, row = parse_cell_ref(coord)
        return self.get_raw(col, row)

    def get_value(self, col: int, row: int) -> CellValue:
        """Computed value with cycle guard & per-recalc caching."""
        name = cell_name(col, row)
        with self._lock:
            cell = self._cell(name)
            if cell is None:
                return None
            if not cell.dirty and cell.value is not None:
                return cell.value
            if isinstance(cell.raw, str) and cell.raw.startswith("="):
                body = cell.raw[1:]
                try:
                    ast = parse_formula(body)
                except ErrorValue as e:
                    cell.value = e.code
                    cell.dirty = False
                    return cell.value
                coord = (col, row)
                self._guard.enter(coord)
                try:
                    cell.value = evaluate_node(ast, self.get_value)
                except ErrorValue as e:
                    cell.value = e.code
                finally:
                    self._guard.leave(coord)
                cell.dirty = False
                return cell.value
            cell.value = cell.raw
            cell.dirty = False
            return cell.value

    def get_value_by_name(self, coord: str) -> CellValue:
        col, row = parse_cell_ref(coord)
        return self.get_value(col, row)

    # -- mutation -----------------------------------------------------------

    def set(self, col: int, row: int, value: Any) -> None:
        """Set a cell. Strings starting with '=' are formulas."""
        with self._lock:
            name = cell_name(col, row)
            if isinstance(value, str):
                value = value.strip()
                if value == "":
                    self._cells.pop(name, None)
                    self._mark_dependents_dirty(col, row)
                    return
            elif value is None:
                self._cells.pop(name, None)
                self._mark_dependents_dirty(col, row)
                return
            cell = self._cell(name, create=True)
            if cell.raw == value and not cell.dirty:
                return
            cell.raw = value
            cell.dirty = True
            self._mark_dependents_dirty(col, row)

    def set_by_name(self, coord: str, value: Any) -> None:
        col, row = parse_cell_ref(coord)
        self.set(col, row, value)

    def clear_range(self, c1: int, r1: int, c2: int, r2: int) -> None:
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                self._cells.pop(cell_name(c, r), None)
                self._mark_dependents_dirty(c, r)

    def _mark_dependents_dirty(self, col: int, row: int) -> None:
        for name, cell in self._cells.items():
            if cell.dirty:
                continue
            raw = cell.raw
            if isinstance(raw, str) and raw.startswith("="):
                try:
                    deps = collect_dependencies(parse_formula(raw[1:]))
                except ErrorValue:
                    continue
                if (col, row) in deps:
                    cell.dirty = True

    # -- bulk / display helpers ----------------------------------------------

    def used_bounds(self) -> Tuple[int, int, int, int]:
        if not self._cells:
            return 0, 0, 0, 0
        cols = [parse_cell_ref(n)[0] for n in self._cells]
        rows = [parse_cell_ref(n)[1] for n in self._cells]
        return min(cols), min(rows), max(cols), max(rows)

    def grid(self, rows: int = 20, cols: int = 10) -> List[List[CellValue]]:
        """2-D array of computed values for display / export."""
        return [[self.get_value(c, r) for c in range(cols)] for r in range(rows)]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "cells": {name: cell.raw for name, cell in self._cells.items()},
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Sheet":
        sheet = cls(data.get("name", "Sheet1"))
        for coord, raw in (data.get("cells") or {}).items():
            col, row = parse_cell_ref(coord)
            sheet.set(col, row, raw)
        return sheet


class Workbook:
    def __init__(self) -> None:
        self.sheets: List[Sheet] = [Sheet("Sheet1")]
        self._lock = threading.RLock()
        self._recalc_version = 0

    # -- sheet management -----------------------------------------------------

    def add_sheet(self, name: str) -> Sheet:
        if self.get_sheet(name) is not None:
            raise ValueError(f"sheet {name!r} already exists")
        sheet = Sheet(name)
        self.sheets.append(sheet)
        return sheet

    def get_sheet(self, name: str) -> Optional[Sheet]:
        for sheet in self.sheets:
            if sheet.name == name:
                return sheet
        return None

    def remove_sheet(self, name: str) -> None:
        if len(self.sheets) <= 1:
            raise ValueError("cannot remove the last sheet")
        sheet = self.get_sheet(name)
        if sheet is None:
            raise KeyError(name)
        self.sheets.remove(sheet)

    @property
    def active(self) -> Sheet:
        return self.sheets[0]

    # -- recalc ---------------------------------------------------------------

    def recalc(self) -> int:
        with self._lock:
            for sheet in self.sheets:
                for cell in sheet.cells.values():
                    cell.dirty = True
            for sheet in self.sheets:
                for name, cell in sheet.cells.items():
                    if isinstance(cell.raw, str) and cell.raw.startswith("="):
                        col, row = parse_cell_ref(name)
                        sheet.get_value(col, row)
            self._recalc_version += 1
            return self._recalc_version

    @property
    def version(self) -> int:
        return self._recalc_version

    # -- serialization ----------------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        return {"sheets": [s.to_dict() for s in self.sheets]}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Workbook":
        wb = cls()
        wb.sheets = [Sheet.from_dict(s) for s in (data.get("sheets") or [])]
        if not wb.sheets:
            wb.sheets = [Sheet("Sheet1")]
        return wb

    def render_text(self, rows: int = 12, cols: int = 8) -> str:
        """Plain-text grid rendering (CLI preview / tests)."""
        sheet = self.active
        header = "     | " + " | ".join(f"{column_name(c):>7}" for c in range(cols))
        lines = [header, "-" * len(header)]
        for r in range(rows):
            vals = [to_string(sheet.get_value(c, r))[:7] for c in range(cols)]
            lines.append(f"{r + 1:>4} | " + " | ".join(f"{v:>7}" for v in vals))
        return "\n".join(lines)
