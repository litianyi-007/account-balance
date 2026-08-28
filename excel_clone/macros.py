"""VBA-style macro engine (a pragmatic subset).

Supports:
    Dim x As Integer
    x = 1 + 2 * 3
    Range("A1").Value = 42
    Range("A1:C3").Value = 0              (fills the range)
    Range("A" & i).Value = 5              (dynamic address)
    Cells(2, 1) = "hello"                 (row, col 1-based; indices may be vars)
    MsgBox x
    If cond Then ... / ElseIf ... / Else ... / End If
    For i = 1 To 10 [Step 2] ... Next
    While cond ... Wend
    ' comments ; Sub Name() ... End Sub

Expressions reuse the spreadsheet formula engine; macro variables are resolved
through a _VAR() bridge, and dynamic Range()/Cells() reads through _RANGE()/
_CELLS() bridges, so variables and cell references coexist naturally.
"""

from __future__ import annotations

import re
import threading
from typing import Any, Dict, List, Optional, Tuple

from .formula import FUNCTIONS, cell_name, parse_cell_ref, parse_formula, evaluate_node
from .model import Sheet
from .values import CellValue, ErrorValue, number_or_raise, to_bool, to_number, to_string

# ---------------------------------------------------------------------------
# Bridges: formula-engine functions reading interpreter state
# ---------------------------------------------------------------------------

_MACRO_SCOPE: Dict[str, CellValue] = {}
_MACRO_SHEET: Optional[Sheet] = None
_SCOPE_LOCK = threading.Lock()


def _sheet_lookup(addr: str) -> CellValue:
    addr = addr.strip()
    with _SCOPE_LOCK:
        sheet = _MACRO_SHEET
    if sheet is None:
        return None
    try:
        col, row = parse_cell_ref(addr)
    except ErrorValue:
        return None
    return sheet.get_value(col, row)


def _register_bridges() -> None:
    from .formula import StringNode

    def _var(ctx, args):
        if len(args) != 1 or not isinstance(args[0], StringNode):
            raise ErrorValue("#VALUE!", "_VAR expects a string literal")
        with _SCOPE_LOCK:
            return _MACRO_SCOPE.get(args[0].value, None)

    def _range(ctx, args):
        value = evaluate_node(args[0], ctx._get_cell)
        return _sheet_lookup(to_string(value))

    def _cells(ctx, args):
        if len(args) != 2:
            raise ErrorValue("#VALUE!", "_CELLS expects 2 arguments")
        row = number_or_raise(evaluate_node(args[0], ctx._get_cell))
        col = number_or_raise(evaluate_node(args[1], ctx._get_cell))
        return _sheet_lookup(cell_name(int(col) - 1, int(row) - 1))

    FUNCTIONS["_VAR"] = _var
    FUNCTIONS["_RANGE"] = _range
    FUNCTIONS["_CELLS"] = _cells


_register_bridges()

# ---------------------------------------------------------------------------
# Expression preprocessing
# ---------------------------------------------------------------------------

_CELL_PAT = re.compile(r"^\$?[A-Za-z]{1,3}\$?\d{1,7}$")
_IDENT_PAT = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")
_STRING_OR_IDENT_PAT = re.compile(r'"(?:[^"]|"")*"|\b[A-Za-z_][A-Za-z0-9_]*\b')

_RANGE_STATIC_PAT = re.compile(
    r'Range\("(\$?[A-Za-z]{1,3}\$?\d{1,7})(?::(\$?[A-Za-z]{1,3}\$?\d{1,7}))?"\)\.Value', re.I)
_RANGE_DYN_PAT = re.compile(r"Range\((.+?)\)\.Value", re.I)
_CELLS_READ_PAT = re.compile(r"Cells\s*\((.*?),(.*?)\)", re.I)


def _macro_expr_to_formula(expr: str) -> str:
    """Rewrite a macro expression into formula syntax.

    - static Range("A1").Value / Range("A1:B2").Value become cell refs
    - dynamic Range(expr).Value becomes _RANGE(expr)
    - Cells(r, c) becomes _CELLS(r, c)
    - plain identifiers become _VAR("name"); quoted strings are left alone
    """
    expr = _RANGE_STATIC_PAT.sub(
        lambda m: m.group(1) if m.group(2) is None else m.group(1) + ":" + m.group(2),
        expr)
    expr = _RANGE_DYN_PAT.sub(lambda m: "_RANGE(" + m.group(1) + ")", expr)
    expr = _CELLS_READ_PAT.sub(lambda m: "_CELLS(" + m.group(1) + "," + m.group(2) + ")", expr)

    def ident_repl(m):
        token = m.group(0)
        if token.startswith('"'):
            return token
        if _CELL_PAT.match(token):
            return token
        if token.upper() in ("TRUE", "FALSE"):
            return token.upper()
        return '_VAR("' + token + '")'

    return _STRING_OR_IDENT_PAT.sub(ident_repl, expr)


class MacroError(Exception):
    pass


# ---------------------------------------------------------------------------
# Statement parser
# ---------------------------------------------------------------------------

class Statement:
    pass


class AssignStmt(Statement):
    def __init__(self, target: str, expr: str) -> None:
        self.target = target
        self.expr = expr


class DimStmt(Statement):
    def __init__(self, name: str) -> None:
        self.name = name


class MsgBoxStmt(Statement):
    def __init__(self, expr: str) -> None:
        self.expr = expr


class IfStmt(Statement):
    def __init__(self, branches: List[Tuple[str, List[Statement]]],
                 otherwise: List[Statement]) -> None:
        self.branches = branches      # [(cond_expr, stmts)]
        self.otherwise = otherwise


class ForStmt(Statement):
    def __init__(self, var: str, start: str, end: str, step: Optional[str],
                 body: List[Statement]) -> None:
        self.var, self.start, self.end, self.step = var, start, end, step
        self.body = body


class WhileStmt(Statement):
    def __init__(self, cond: str, body: List[Statement]) -> None:
        self.cond, self.body = cond, body


_COMMENT_RE = re.compile(r"^\s*'")
_DIM_RE = re.compile(r"^\s*Dim\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s+As\s+[A-Za-z]+)?\s*$", re.I)
_MSGBOX_RE = re.compile(r"^\s*MsgBox\s+(.+?)\s*$", re.I)
_IF_HEAD_RE = re.compile(r"^\s*If\s+(.+?)\s+Then\s*(.*)$", re.I)
_ELSEIF_RE = re.compile(r"^\s*ElseIf\s+(.+?)\s+Then\s*(.*)$", re.I)
_ELSE_RE = re.compile(r"^\s*Else\s*$", re.I)
_ENDIF_RE = re.compile(r"^\s*End\s+If\s*$", re.I)
_FOR_RE = re.compile(r"^\s*For\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+?)\s+To\s+(.+?)(?:\s+Step\s+(.+?))?\s*$", re.I)
_NEXT_RE = re.compile(r"^\s*Next\s*([A-Za-z_][A-Za-z0-9_]*)?\s*$", re.I)
_WHILE_RE = re.compile(r"^\s*While\s+(.+?)\s*$", re.I)
_WEND_RE = re.compile(r"^\s*Wend\s*$", re.I)
_SUB_RE = re.compile(r"^\s*Sub\s+[A-Za-z_][A-Za-z0-9_]*\s*\(.*\)\s*$", re.I)
_END_SUB_RE = re.compile(r"^\s*End\s+Sub\s*$", re.I)
_ASSIGN_RE = re.compile(
    r"^\s*([A-Za-z_][A-Za-z0-9_]*|Range\([^)]*\)\.Value|Cells\s*\([^)]*\))\s*=\s*(.+?)\s*$",
    re.I)


def _clean_lines(source: str) -> List[str]:
    lines: List[str] = []
    for line in source.splitlines():
        stripped = line.strip()
        if not stripped or _COMMENT_RE.match(line):
            continue
        if _END_SUB_RE.match(stripped):
            break
        if _SUB_RE.match(stripped):
            continue
        lines.append(line)
    return lines


def parse_macro(source: str) -> List[Statement]:
    lines = _clean_lines(source)
    pos = [0]

    def parse_block(terminators) -> List[Statement]:
        stmts: List[Statement] = []
        while pos[0] < len(lines):
            line = lines[pos[0]]
            stripped = line.strip()
            if any(t.match(stripped) for t in terminators):
                break
            stmts.append(parse_stmt(line))
        return stmts

    def parse_stmt(line: str) -> Statement:
        stripped = line.strip()
        m = _DIM_RE.match(stripped)
        if m:
            pos[0] += 1
            return DimStmt(m.group(1))
        m = _MSGBOX_RE.match(stripped)
        if m:
            pos[0] += 1
            return MsgBoxStmt(m.group(1))
        m = _IF_HEAD_RE.match(stripped)
        if m:
            return parse_if(m)
        m = _FOR_RE.match(stripped)
        if m:
            return parse_for(m)
        m = _WHILE_RE.match(stripped)
        if m:
            pos[0] += 1
            body = parse_block([_WEND_RE])
            if pos[0] >= len(lines) or not _WEND_RE.match(lines[pos[0]].strip()):
                raise MacroError("missing Wend")
            pos[0] += 1
            return WhileStmt(m.group(1), body)
        m = _ASSIGN_RE.match(stripped)
        if m:
            pos[0] += 1
            return AssignStmt(m.group(1).strip(), m.group(2).strip())
        raise MacroError(f"cannot parse statement: {stripped!r}")

    def parse_if(head) -> IfStmt:
        pos[0] += 1
        cond = head.group(1)
        inline = head.group(2).strip()
        branches: List[Tuple[str, List[Statement]]] = []
        inline_stmts = [parse_stmt(inline)] if inline else []
        branches.append((cond, inline_stmts))
        otherwise: List[Statement] = []
        while pos[0] < len(lines):
            stripped = lines[pos[0]].strip()
            m = _ELSEIF_RE.match(stripped)
            if m:
                pos[0] += 1
                inline2 = m.group(2).strip()
                if inline2:
                    branches.append((m.group(1), [parse_stmt(inline2)]))
                else:
                    body = parse_block([_ELSEIF_RE, _ELSE_RE, _ENDIF_RE])
                    branches.append((m.group(1), body))
                continue
            if _ELSE_RE.match(stripped):
                pos[0] += 1
                otherwise = parse_block([_ENDIF_RE])
                break
            if _ENDIF_RE.match(stripped):
                pos[0] += 1
                break
            if inline:
                raise MacroError("statement after inline Then")
            body = parse_block([_ELSEIF_RE, _ELSE_RE, _ENDIF_RE])
            branches[-1] = (branches[-1][0], body)
        if pos[0] >= len(lines):
            raise MacroError("missing End If")
        return IfStmt(branches, otherwise)

    def parse_for(head) -> ForStmt:
        pos[0] += 1
        body = parse_block([_NEXT_RE])
        if pos[0] >= len(lines) or not _NEXT_RE.match(lines[pos[0]].strip()):
            raise MacroError("missing Next")
        pos[0] += 1
        return ForStmt(head.group(1), head.group(2), head.group(3), head.group(4), body)

    stmts: List[Statement] = []
    while pos[0] < len(lines):
        stmts.append(parse_stmt(lines[pos[0]]))
    return stmts


# ---------------------------------------------------------------------------
# Interpreter
# ---------------------------------------------------------------------------

class MacroInterpreter:
    def __init__(self, sheet: Optional[Sheet] = None) -> None:
        self.sheet = sheet
        self.vars: Dict[str, CellValue] = {}
        self.log: List[str] = []

    # -- expression evaluation ------------------------------------------------

    def eval_expr(self, expr: str) -> CellValue:
        global _MACRO_SHEET
        formula = _macro_expr_to_formula(expr)
        ast = parse_formula(formula)
        with _SCOPE_LOCK:
            _MACRO_SCOPE.clear()
            _MACRO_SCOPE.update(self.vars)
            _MACRO_SHEET = self.sheet
        try:
            if self.sheet is None:
                def get_cell(col, row):
                    return None
            else:
                get_cell = self.sheet.get_value
            return evaluate_node(ast, get_cell)
        finally:
            with _SCOPE_LOCK:
                _MACRO_SHEET = None

    # -- statements -------------------------------------------------------------

    def exec_stmt(self, stmt: Statement) -> None:
        if isinstance(stmt, DimStmt):
            self.vars.setdefault(stmt.name, None)
        elif isinstance(stmt, MsgBoxStmt):
            self.log.append(to_string(self.eval_expr(stmt.expr)))
        elif isinstance(stmt, AssignStmt):
            self._exec_assign(stmt)
        elif isinstance(stmt, IfStmt):
            for cond, body in stmt.branches:
                if to_bool(self.eval_expr(cond)):
                    for s in body:
                        self.exec_stmt(s)
                    return
            for s in stmt.otherwise:
                self.exec_stmt(s)
        elif isinstance(stmt, ForStmt):
            self._exec_for(stmt)
        elif isinstance(stmt, WhileStmt):
            guard = 0
            while to_bool(self.eval_expr(stmt.cond)):
                guard += 1
                if guard > 1_000_000:
                    raise MacroError("While loop exceeded iteration guard")
                for s in stmt.body:
                    self.exec_stmt(s)
        else:
            raise MacroError(f"unknown statement {stmt!r}")

    def _exec_for(self, stmt: ForStmt) -> None:
        start = _macro_to_number(self.eval_expr(stmt.start))
        end = _macro_to_number(self.eval_expr(stmt.end))
        step = _macro_to_number(self.eval_expr(stmt.step)) if stmt.step else 1.0
        if step == 0:
            raise MacroError("For Step cannot be 0")
        i = start
        guard = 0
        while (step > 0 and i <= end) or (step < 0 and i >= end):
            guard += 1
            if guard > 1_000_000:
                raise MacroError("For loop exceeded iteration guard")
            self.vars[stmt.var] = i
            for s in stmt.body:
                self.exec_stmt(s)
            i += step

    def _exec_assign(self, stmt: AssignStmt) -> None:
        target = stmt.target
        value = self.eval_expr(stmt.expr)
        if _IDENT_PAT.fullmatch(target) and not _CELL_PAT.match(target):
            self.vars[target] = value
            return
        rm = re.fullmatch(r"Range\((.+?)\)\.Value", target, re.I)
        if rm:
            self._assign_range(rm.group(1), value)
            return
        cm = re.fullmatch(r"Cells\s*\((.*?),(.*?)\)", target, re.I)
        if cm:
            if self.sheet is None:
                raise MacroError("no sheet bound for Cells() write")
            row = _macro_to_number(self.eval_expr(cm.group(1)))
            col = _macro_to_number(self.eval_expr(cm.group(2)))
            self.sheet.set(int(col) - 1, int(row) - 1, value)
            return
        raise MacroError(f"cannot assign to {target!r}")

    def _assign_range(self, address_expr: str, value: CellValue) -> None:
        if self.sheet is None:
            raise MacroError("no sheet bound for Range() write")
        addr = to_string(self.eval_expr(address_expr)).strip()
        if ":" in addr:
            left, _, right = addr.partition(":")
            c1, r1 = parse_cell_ref(left)
            c2, r2 = parse_cell_ref(right)
            for r in range(min(r1, r2), max(r1, r2) + 1):
                for c in range(min(c1, c2), max(c1, c2) + 1):
                    self.sheet.set(c, r, value)
        else:
            col, row = parse_cell_ref(addr)
            self.sheet.set(col, row, value)

    # -- entry points ------------------------------------------------------------

    def run(self, source: str) -> List[str]:
        stmts = parse_macro(source)
        for stmt in stmts:
            self.exec_stmt(stmt)
        return self.log


def _macro_to_number(v: CellValue) -> float:
    n = to_number(v)
    if n is None:
        raise MacroError(f"expected number, got {v!r}")
    return n
