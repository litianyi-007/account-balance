"""Formula engine: tokenizer, recursive-descent parser, evaluator, functions.

Supported syntax (a pragmatic Excel subset):
    =1+2*3^2,  =(A1+B2)*C3,  =-A1,  =A1&" text"
    =SUM(A1:A4), =IF(A1>0,"pos","neg"), =A1:B2 (range in arguments)
    Cell refs: A1, $A$1, A$1, $A1; ranges: A1:B3
    Strings "..." , numbers, TRUE/FALSE, comparisons = <> < > <= >=
"""

from __future__ import annotations

import math
import re
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

from .values import (
    CellValue, ErrorValue, DIV0, VALUE, REF, NAME, CYCLE, NA, NUM,
    is_empty, to_number, number_or_raise, raise_if_error, to_bool, to_string,
    clean_number,
)

# ---------------------------------------------------------------------------
# Coordinates
# ---------------------------------------------------------------------------

_CELL_REF_RE = re.compile(r"^\$?([A-Za-z]{1,3})\$?(\d{1,7})$")


def column_index(letters: str) -> int:
    """'A' -> 0, 'Z' -> 25, 'AA' -> 26 ..."""
    idx = 0
    for ch in letters.upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def column_name(idx: int) -> str:
    """0 -> 'A', 25 -> 'Z', 26 -> 'AA' ..."""
    idx += 1
    out = ""
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        out = chr(ord("A") + rem) + out
    return out


def parse_cell_ref(token: str) -> Tuple[int, int]:
    m = _CELL_REF_RE.match(token)
    if not m:
        raise ErrorValue(REF, f"bad cell reference {token!r}")
    return column_index(m.group(1)), int(m.group(2)) - 1


def cell_name(col: int, row: int) -> str:
    if col < 0 or row < 0:
        raise ErrorValue(REF, "negative coordinate")
    return f"{column_name(col)}{row + 1}"


def parse_range(token: str) -> Tuple[int, int, int, int]:
    """'A1:B3' -> (c1, r1, c2, r2) normalized so c1<=c2, r1<=r2."""
    left, _, right = token.partition(":")
    c1, r1 = parse_cell_ref(left)
    c2, r2 = parse_cell_ref(right)
    return min(c1, c2), min(r1, r2), max(c1, c2), max(r1, r2)


# ---------------------------------------------------------------------------
# AST
# ---------------------------------------------------------------------------

class Node:
    __slots__ = ()


class NumberNode(Node):
    __slots__ = ("value",)

    def __init__(self, value: float) -> None:
        self.value = value


class StringNode(Node):
    __slots__ = ("value",)

    def __init__(self, value: str) -> None:
        self.value = value


class BoolNode(Node):
    __slots__ = ("value",)

    def __init__(self, value: bool) -> None:
        self.value = value


class CellNode(Node):
    __slots__ = ("col", "row")

    def __init__(self, col: int, row: int) -> None:
        self.col, self.row = col, row


class RangeNode(Node):
    __slots__ = ("c1", "r1", "c2", "r2")

    def __init__(self, c1: int, r1: int, c2: int, r2: int) -> None:
        self.c1, self.r1, self.c2, self.r2 = c1, r1, c2, r2


class FuncNode(Node):
    __slots__ = ("name", "args")

    def __init__(self, name: str, args: List[Node]) -> None:
        self.name = name.upper()
        self.args = args


class BinOpNode(Node):
    __slots__ = ("op", "left", "right")

    def __init__(self, op: str, left: Node, right: Node) -> None:
        self.op, self.left, self.right = op, left, right


class UnaryNode(Node):
    __slots__ = ("op", "operand")

    def __init__(self, op: str, operand: Node) -> None:
        self.op, self.operand = op, operand


# ---------------------------------------------------------------------------
# Tokenizer
# ---------------------------------------------------------------------------

_TOKEN_RE = re.compile(
    r"""
    (?P<ws>\s+)
  | (?P<number>(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)
  | (?P<string>"(?:[^"]|"")*")
  | (?P<cell>\$?[A-Za-z]{1,3}\$?\d{1,7})
  | (?P<ident>[A-Za-z_][A-Za-z0-9_.]*)
  | (?P<op><=|>=|<>|:=|[+\-*/^%&<>=():])
  | (?P<comma>,)
    """,
    re.VERBOSE,
)


class Token:
    __slots__ = ("kind", "text", "pos")

    def __init__(self, kind: str, text: str, pos: int) -> None:
        self.kind, self.text, self.pos = kind, text, pos

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Token({self.kind},{self.text!r})"


def tokenize(src: str) -> List[Token]:
    tokens: List[Token] = []
    pos = 0
    while pos < len(src):
        m = _TOKEN_RE.match(src, pos)
        if not m:
            raise ErrorValue(NAME, f"unexpected character at position {pos}")
        pos = m.end()
        kind = m.lastgroup
        if kind == "ws":
            continue
        text = m.group()
        if kind == "string":
            tokens.append(Token("string", text[1:-1].replace('""', '"'), m.start()))
        elif kind == "number":
            tokens.append(Token("number", text, m.start()))
        elif kind == "ident":
            upper = text.upper()
            if upper == "TRUE":
                tokens.append(Token("bool", "TRUE", m.start()))
            elif upper == "FALSE":
                tokens.append(Token("bool", "FALSE", m.start()))
            else:
                tokens.append(Token("ident", upper, m.start()))
        else:
            tokens.append(Token(kind, text, m.start()))
    tokens.append(Token("eof", "", len(src)))
    return tokens


# ---------------------------------------------------------------------------
# Parser (recursive descent)
# ---------------------------------------------------------------------------

class Parser:
    def __init__(self, src: str) -> None:
        self.src = src
        self.tokens = tokenize(src)
        self.i = 0

    def peek(self) -> Token:
        return self.tokens[self.i]

    def next(self) -> Token:
        tok = self.tokens[self.i]
        self.i += 1
        return tok

    def expect(self, kind: str, text: Optional[str] = None) -> Token:
        tok = self.peek()
        if tok.kind != kind or (text is not None and tok.text != text):
            raise ErrorValue(NAME, f"expected {text or kind}, got {tok.text!r}")
        return self.next()

    # grammar ---------------------------------------------------------------

    def parse(self) -> Node:
        node = self.expr()
        tok = self.peek()
        if tok.kind != "eof":
            raise ErrorValue(NAME, f"unexpected trailing input {tok.text!r}")
        return node

    def expr(self) -> Node:
        return self.concat()

    def concat(self) -> Node:
        left = self.additive()
        while self.peek().kind == "op" and self.peek().text == "&":
            self.next()
            right = self.additive()
            left = BinOpNode("&", left, right)
        return left

    def additive(self) -> Node:
        left = self.multiplicative()
        while self.peek().kind == "op" and self.peek().text in ("+", "-"):
            op = self.next().text
            right = self.multiplicative()
            left = BinOpNode(op, left, right)
        return left

    def multiplicative(self) -> Node:
        left = self.power()
        while self.peek().kind == "op" and self.peek().text in ("*", "/", "%"):
            op = self.next().text
            right = self.power()
            left = BinOpNode(op, left, right)
        return left

    def power(self) -> Node:
        operand = self.unary()
        if self.peek().kind == "op" and self.peek().text == "^":
            self.next()
            right = self.power()
            return BinOpNode("^", operand, right)
        return operand

    def unary(self) -> Node:
        if self.peek().kind == "op" and self.peek().text in ("+", "-"):
            op = self.next().text
            return UnaryNode(op, self.unary())
        return self.primary()

    def primary(self) -> Node:
        tok = self.peek()
        if tok.kind == "number":
            self.next()
            return NumberNode(float(tok.text))
        if tok.kind == "string":
            self.next()
            return StringNode(tok.text)
        if tok.kind == "bool":
            self.next()
            return BoolNode(tok.text == "TRUE")
        if tok.kind == "cell":
            self.next()
            if self.peek().kind == "op" and self.peek().text == ":":
                self.next()
                right = self.expect("cell")
                c1, r1 = parse_cell_ref(tok.text)
                c2, r2 = parse_cell_ref(right.text)
                return RangeNode(min(c1, c2), min(r1, r2), max(c1, c2), max(r1, r2))
            col, row = parse_cell_ref(tok.text)
            return CellNode(col, row)
        if tok.kind == "ident":
            self.next()
            if self.peek().kind == "op" and self.peek().text == "(":
                self.next()
                args: List[Node] = []
                if not (self.peek().kind == "op" and self.peek().text == ")"):
                    while True:
                        args.append(self.expr())
                        if self.peek().kind == "comma":
                            self.next()
                            continue
                        break
                self.expect("op", ")")
                return FuncNode(tok.text, args)
            # bare identifier -> name error
            raise ErrorValue(NAME, f"unknown name {tok.text}")
        if tok.kind == "op" and tok.text == "(":
            self.next()
            node = self.expr()
            self.expect("op", ")")
            return node
        raise ErrorValue(NAME, f"unexpected token {tok.text!r}")


def parse_formula(src: str) -> Node:
    """Parse the part after '='."""
    return Parser(src).parse()


# ---------------------------------------------------------------------------
# Function library
# ---------------------------------------------------------------------------

class FuncContext:
    """Evaluator-facing helpers for argument flattening & coercion."""

    def __init__(self, get_cell: Callable[[int, int], CellValue]) -> None:
        self._get_cell = get_cell

    def flat_values(self, node: Node) -> List[CellValue]:
        """Flatten a node into scalar values (ranges expand cell-by-cell)."""
        if isinstance(node, RangeNode):
            out: List[CellValue] = []
            for r in range(node.r1, node.r2 + 1):
                for c in range(node.c1, node.c2 + 1):
                    out.append(self._get_cell(c, r))
            return out
        if isinstance(node, (NumberNode, StringNode, BoolNode)):
            return [node.value]
        if isinstance(node, CellNode):
            return [self._get_cell(node.col, node.row)]
        return [evaluate_node(node, self._get_cell)]


def _numeric_iter(values: List[CellValue]):
    for v in values:
        raise_if_error(v)
        n = to_number(v)
        if n is not None:
            yield n


FUNCTIONS: Dict[str, Callable[[FuncContext, List[Node]], CellValue]] = {}


def _register(name: str):
    def deco(fn):
        FUNCTIONS[name] = fn
        return fn
    return deco


@_register("SUM")
def _sum(ctx: FuncContext, args: List[Node]) -> CellValue:
    total = 0.0
    for arg in args:
        for v in ctx.flat_values(arg):
            n = to_number(v)
            if n is not None:
                total += n
    return clean_number(total)


@_register("AVERAGE")
def _average(ctx: FuncContext, args: List[Node]) -> CellValue:
    nums = [n for arg in args for n in _numeric_iter(ctx.flat_values(arg))]
    if not nums:
        raise DIV0
    return clean_number(sum(nums) / len(nums))


@_register("COUNT")
def _count(ctx: FuncContext, args: List[Node]) -> CellValue:
    return float(sum(1 for arg in args for n in _numeric_iter(ctx.flat_values(arg))))


@_register("COUNTA")
def _counta(ctx: FuncContext, args: List[Node]) -> CellValue:
    return float(sum(1 for arg in args for v in ctx.flat_values(arg) if not is_empty(v)))


@_register("MIN")
def _min(ctx: FuncContext, args: List[Node]) -> CellValue:
    nums = [n for arg in args for n in _numeric_iter(ctx.flat_values(arg))]
    if not nums:
        raise NUM
    return clean_number(min(nums))


@_register("MAX")
def _max(ctx: FuncContext, args: List[Node]) -> CellValue:
    nums = [n for arg in args for n in _numeric_iter(ctx.flat_values(arg))]
    if not nums:
        raise NUM
    return clean_number(max(nums))


@_register("IF")
def _if(ctx: FuncContext, args: List[Node]) -> CellValue:
    if len(args) < 2 or len(args) > 3:
        raise ErrorValue(NAME, "IF requires 2 or 3 arguments")
    cond = evaluate_node(args[0], ctx._get_cell)
    if to_bool(cond):
        return evaluate_node(args[1], ctx._get_cell)
    if len(args) == 3:
        return evaluate_node(args[2], ctx._get_cell)
    return False


@_register("ABS")
def _abs(ctx: FuncContext, args: List[Node]) -> CellValue:
    return clean_number(abs(number_or_raise(evaluate_node(args[0], ctx._get_cell))))


@_register("ROUND")
def _round(ctx: FuncContext, args: List[Node]) -> CellValue:
    if len(args) != 2:
        raise ErrorValue(NAME, "ROUND requires 2 arguments")
    value = number_or_raise(evaluate_node(args[0], ctx._get_cell))
    digits = int(number_or_raise(evaluate_node(args[1], ctx._get_cell)))
    return clean_number(round(value, digits))


@_register("SQRT")
def _sqrt(ctx: FuncContext, args: List[Node]) -> CellValue:
    value = number_or_raise(evaluate_node(args[0], ctx._get_cell))
    if value < 0:
        raise NUM
    return clean_number(math.sqrt(value))


@_register("POWER")
def _power(ctx: FuncContext, args: List[Node]) -> CellValue:
    if len(args) != 2:
        raise ErrorValue(NAME, "POWER requires 2 arguments")
    base = number_or_raise(evaluate_node(args[0], ctx._get_cell))
    exp = number_or_raise(evaluate_node(args[1], ctx._get_cell))
    return clean_number(math.pow(base, exp))


@_register("MOD")
def _mod(ctx: FuncContext, args: List[Node]) -> CellValue:
    if len(args) != 2:
        raise ErrorValue(NAME, "MOD requires 2 arguments")
    a = number_or_raise(evaluate_node(args[0], ctx._get_cell))
    b = number_or_raise(evaluate_node(args[1], ctx._get_cell))
    if b == 0:
        raise DIV0
    return clean_number(math.fmod(a, b))


@_register("INT")
def _int(ctx: FuncContext, args: List[Node]) -> CellValue:
    return float(math.floor(number_or_raise(evaluate_node(args[0], ctx._get_cell))))


@_register("CONCAT")
def _concat(ctx: FuncContext, args: List[Node]) -> CellValue:
    parts: List[str] = []
    for arg in args:
        for v in ctx.flat_values(arg):
            parts.append(to_string(v))
    return "".join(parts)


@_register("UPPER")
def _upper(ctx: FuncContext, args: List[Node]) -> CellValue:
    return to_string(evaluate_node(args[0], ctx._get_cell)).upper()


@_register("LOWER")
def _lower(ctx: FuncContext, args: List[Node]) -> CellValue:
    return to_string(evaluate_node(args[0], ctx._get_cell)).lower()


@_register("LEN")
def _len(ctx: FuncContext, args: List[Node]) -> CellValue:
    return float(len(to_string(evaluate_node(args[0], ctx._get_cell))))


@_register("TRIM")
def _trim(ctx: FuncContext, args: List[Node]) -> CellValue:
    return " ".join(to_string(evaluate_node(args[0], ctx._get_cell)).split())


@_register("NOT")
def _not(ctx: FuncContext, args: List[Node]) -> CellValue:
    return not to_bool(evaluate_node(args[0], ctx._get_cell))


@_register("AND")
def _and(ctx: FuncContext, args: List[Node]) -> CellValue:
    for arg in args:
        if not to_bool(evaluate_node(arg, ctx._get_cell)):
            return False
    return True


@_register("OR")
def _or(ctx: FuncContext, args: List[Node]) -> CellValue:
    for arg in args:
        if to_bool(evaluate_node(arg, ctx._get_cell)):
            return True
    return False


@_register("TEXT")
def _text(ctx: FuncContext, args: List[Node]) -> CellValue:
    if len(args) != 2:
        raise ErrorValue(NAME, "TEXT requires 2 arguments")
    value = evaluate_node(args[0], ctx._get_cell)
    fmt = to_string(evaluate_node(args[1], ctx._get_cell)).strip()
    if fmt.startswith("0."):
        digits = len(fmt.split(".")[1])
        return f"{number_or_raise(value):.{digits}f}"
    if fmt.upper() == "0":
        return str(int(number_or_raise(value)))
    return to_string(value)


# ---------------------------------------------------------------------------
# Evaluator
# ---------------------------------------------------------------------------

def _cmp(left: CellValue, right: CellValue) -> int:
    """Ordered comparison with Excel-ish mixed-type fallback."""
    raise_if_error(left)
    raise_if_error(right)
    ln, rn = to_number(left), to_number(right)
    if ln is not None and rn is not None:
        return (ln > rn) - (ln < rn)
    ls, rs = to_string(left), to_string(right)
    if ls < rs:
        return -1
    if ls > rs:
        return 1
    return 0


def _binary(op: str, left: CellValue, right: CellValue) -> CellValue:
    raise_if_error(left)
    raise_if_error(right)
    if op == "&":
        return to_string(left) + to_string(right)
    if op in ("=", "<>", "<", ">", "<=", ">="):
        c = _cmp(left, right)
        if op == "=":
            return c == 0
        if op == "<>":
            return c != 0
        if op == "<":
            return c < 0
        if op == ">":
            return c > 0
        if op == "<=":
            return c <= 0
        return c >= 0
    ln = number_or_raise(left)
    rn = number_or_raise(right)
    if op == "+":
        return clean_number(ln + rn)
    if op == "-":
        return clean_number(ln - rn)
    if op == "*":
        return clean_number(ln * rn)
    if op == "/":
        if rn == 0:
            raise DIV0
        return clean_number(ln / rn)
    if op == "%":
        if rn == 0:
            raise DIV0
        return clean_number(math.fmod(ln, rn))
    if op == "^":
        return clean_number(math.pow(ln, rn))
    raise ErrorValue(NAME, f"unknown operator {op}")


def evaluate_node(node: Node, get_cell: Callable[[int, int], CellValue]) -> CellValue:
    """Evaluate an AST node against a cell getter (col, row) -> value."""
    if isinstance(node, NumberNode):
        return node.value
    if isinstance(node, StringNode):
        return node.value
    if isinstance(node, BoolNode):
        return node.value
    if isinstance(node, CellNode):
        return get_cell(node.col, node.row)
    if isinstance(node, RangeNode):
        # A bare range in a scalar position -> first cell (Excel behaviour
        # when the range resolves to a single cell); otherwise #VALUE!
        vals = []
        for r in range(node.r1, node.r2 + 1):
            for c in range(node.c1, node.c2 + 1):
                vals.append(get_cell(c, r))
        if len(vals) == 1:
            return vals[0]
        raise VALUE
    if isinstance(node, UnaryNode):
        operand = evaluate_node(node.operand, get_cell)
        raise_if_error(operand)
        if node.op == "+":
            return number_or_raise(operand)
        return clean_number(-number_or_raise(operand))
    if isinstance(node, BinOpNode):
        return _binary(node.op,
                       evaluate_node(node.left, get_cell),
                       evaluate_node(node.right, get_cell))
    if isinstance(node, FuncNode):
        fn = FUNCTIONS.get(node.name)
        if fn is None:
            raise ErrorValue(NAME, f"unknown function {node.name}")
        return fn(FuncContext(get_cell), node.args)
    raise ErrorValue(NAME, "unsupported node")


def evaluate_formula(src: str, get_cell: Callable[[int, int], CellValue]) -> CellValue:
    """Parse + evaluate a formula body (text after '=')."""
    return evaluate_node(parse_formula(src), get_cell)


# ---------------------------------------------------------------------------
# Dependency extraction (for recalc ordering & cycle reporting)
# ---------------------------------------------------------------------------

def collect_dependencies(node: Node, deps: Optional[set] = None) -> set:
    deps = deps if deps is not None else set()
    if isinstance(node, CellNode):
        deps.add((node.col, node.row))
    elif isinstance(node, RangeNode):
        for r in range(node.r1, node.r2 + 1):
            for c in range(node.c1, node.c2 + 1):
                deps.add((c, r))
    elif isinstance(node, UnaryNode):
        collect_dependencies(node.operand, deps)
    elif isinstance(node, BinOpNode):
        collect_dependencies(node.left, deps)
        collect_dependencies(node.right, deps)
    elif isinstance(node, FuncNode):
        for arg in node.args:
            collect_dependencies(arg, deps)
    return deps


# ---------------------------------------------------------------------------
# Thread-safe per-sheet evaluation guard (cycle detection across cells)
# ---------------------------------------------------------------------------

class EvalGuard:
    """Tracks the in-progress evaluation stack to detect circular references."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stack: List[Tuple[int, int]] = []

    def enter(self, coord: Tuple[int, int]) -> None:
        with self._lock:
            if coord in self._stack:
                raise CYCLE
            self._stack.append(coord)

    def leave(self, coord: Tuple[int, int]) -> None:
        with self._lock:
            try:
                self._stack.remove(coord)
            except ValueError:
                pass
