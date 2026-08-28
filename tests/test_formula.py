"""Formula engine tests: tokenizer, parser, evaluator, functions, errors, deps."""

import unittest

from excel_clone.formula import (
    cell_name, column_index, column_name, parse_cell_ref, parse_range,
    parse_formula, evaluate_formula, collect_dependencies,
)
from excel_clone.values import ErrorValue


class FormulaEvalTests(unittest.TestCase):
    def eval(self, formula, cells=None):
        cells = cells or {}

        def get_cell(col, row):
            return cells.get((col, row))

        return evaluate_formula(formula, get_cell)

    # -- coordinates ----------------------------------------------------------

    def test_column_names(self):
        self.assertEqual(column_name(0), "A")
        self.assertEqual(column_name(25), "Z")
        self.assertEqual(column_name(26), "AA")
        self.assertEqual(column_name(27), "AB")
        self.assertEqual(column_index("A"), 0)
        self.assertEqual(column_index("Z"), 25)
        self.assertEqual(column_index("AA"), 26)
        self.assertEqual(cell_name(0, 0), "A1")
        self.assertEqual(cell_name(26, 99), "AA100")
        self.assertEqual(parse_cell_ref("$B$3"), (1, 2))
        self.assertEqual(parse_range("B2:D4"), (1, 1, 3, 3))
        self.assertEqual(parse_range("D4:B2"), (1, 1, 3, 3))

    # -- arithmetic ------------------------------------------------------------

    def test_basic_arithmetic(self):
        self.assertEqual(self.eval("1+2*3"), 7.0)
        self.assertEqual(self.eval("(1+2)*3"), 9.0)
        self.assertEqual(self.eval("2^3^2"), 512.0)  # right associative
        self.assertEqual(self.eval("10/4"), 2.5)
        self.assertEqual(self.eval("-5+3"), -2.0)
        self.assertEqual(self.eval("+5"), 5.0)
        self.assertEqual(self.eval("7%3"), 1.0)
        self.assertEqual(self.eval("1.5e2"), 150.0)

    def test_division_by_zero(self):
        with self.assertRaises(ErrorValue) as cm:
            self.eval("1/0")
        self.assertEqual(cm.exception.code, "#DIV/0!")

    def test_cell_references(self):
        cells = {(0, 0): 10, (1, 1): 3}
        self.assertEqual(self.eval("A1+B2", cells), 13.0)
        self.assertEqual(self.eval("$A$1*$B$2", cells), 30.0)
        self.assertEqual(self.eval("A1", cells), 10)

    def test_string_concat(self):
        self.assertEqual(self.eval('"a"&"b"'), "ab")
        self.assertEqual(self.eval('A1&"!"', {(0, 0): "hi"}), "hi!")
        self.assertEqual(self.eval('"="&1+1'), "=2")

    def test_comparisons(self):
        self.assertIs(self.eval("1<2"), True)
        self.assertIs(self.eval("2<=2"), True)
        self.assertIs(self.eval("3>4"), False)
        self.assertIs(self.eval("3<>4"), True)
        self.assertIs(self.eval('"a"="a"'), True)
        self.assertIs(self.eval('"b">"a"'), True)
        self.assertIs(self.eval("A1=10", {(0, 0): 10}), True)
        self.assertIs(self.eval('A1="x"', {(0, 0): "x"}), True)

    # -- functions ---------------------------------------------------------------

    def test_sum_average_count(self):
        cells = {(0, 0): 1, (0, 1): 2, (0, 2): 3, (0, 3): 4}
        self.assertEqual(self.eval("SUM(A1:A4)", cells), 10.0)
        self.assertEqual(self.eval("SUM(A1:A4, 5)", cells), 15.0)
        self.assertEqual(self.eval("AVERAGE(A1:A4)", cells), 2.5)
        self.assertEqual(self.eval("COUNT(A1:A4)", cells), 4.0)
        self.assertEqual(self.eval("SUM(A1:A4,B1:B2)", cells), 10.0)

    def test_count_ignores_text(self):
        cells = {(0, 0): 1, (0, 1): "n/a", (0, 2): None, (0, 3): 3}
        self.assertEqual(self.eval("COUNT(A1:A4)", cells), 2.0)
        self.assertEqual(self.eval("COUNTA(A1:A4)", cells), 3.0)

    def test_min_max(self):
        cells = {(0, 0): 5, (0, 1): 2, (0, 2): 9}
        self.assertEqual(self.eval("MIN(A1:A3)", cells), 2.0)
        self.assertEqual(self.eval("MAX(A1:A3)", cells), 9.0)

    def test_if(self):
        self.assertEqual(self.eval('IF(1>2,"a","b")'), "b")
        self.assertEqual(self.eval('IF(2>1,"a","b")'), "a")
        self.assertEqual(self.eval('IF(2>1,"a")'), "a")
        self.assertIs(self.eval('IF(2>3,"a")'), False)
        self.assertEqual(self.eval('IF(A1>0,A1*2,0)', {(0, 0): 21}), 42.0)

    def test_string_functions(self):
        self.assertEqual(self.eval('UPPER("ab")'), "AB")
        self.assertEqual(self.eval('LOWER("AB")'), "ab")
        self.assertEqual(self.eval('LEN("abc")'), 3.0)
        self.assertEqual(self.eval('TRIM("  a  b  ")'), "a b")
        self.assertEqual(self.eval('CONCAT("a","b","c")'), "abc")
        self.assertEqual(self.eval('TEXT(1.5,"0.00")'), "1.50")

    def test_math_functions(self):
        self.assertEqual(self.eval("ABS(-4)"), 4.0)
        self.assertEqual(self.eval("ROUND(2.345,2)"), 2.35)
        self.assertEqual(self.eval("SQRT(9)"), 3.0)
        self.assertEqual(self.eval("POWER(2,10)"), 1024.0)
        self.assertEqual(self.eval("MOD(10,3)"), 1.0)
        self.assertEqual(self.eval("INT(3.9)"), 3.0)
        self.assertEqual(self.eval("INT(-3.1)"), -4.0)

    def test_logical_functions(self):
        self.assertIs(self.eval("AND(1>0, 2>1)"), True)
        self.assertIs(self.eval("AND(1>0, 2<1)"), False)
        self.assertIs(self.eval("OR(1>2, 2>1)"), True)
        self.assertIs(self.eval("NOT(TRUE)"), False)

    def test_single_cell_range_scalar(self):
        self.assertEqual(self.eval("(A1:B1)+1", {(0, 0): 5}), 6.0)
        with self.assertRaises(ErrorValue):
            self.eval("A1:A2", {(0, 0): 1, (0, 1): 2})

    # -- errors --------------------------------------------------------------------

    def test_errors(self):
        with self.assertRaises(ErrorValue) as cm:
            self.eval("FOO(1)")
        self.assertEqual(cm.exception.code, "#NAME?")
        with self.assertRaises(ErrorValue) as cm:
            self.eval("1+")
        self.assertEqual(cm.exception.code, "#NAME?")
        with self.assertRaises(ErrorValue):
            self.eval('"unterminated')
        with self.assertRaises(ErrorValue):
            self.eval("SUM(")
        with self.assertRaises(ErrorValue) as cm:
            self.eval("AVERAGE(A1:A2)", {(0, 0): "x", (0, 1): "y"})
        self.assertEqual(cm.exception.code, "#DIV/0!")

    def test_boolean_literals(self):
        self.assertIs(self.eval("TRUE"), True)
        self.assertIs(self.eval("FALSE"), False)
        self.assertEqual(self.eval("IF(TRUE,1,0)"), 1.0)

    # -- dependency extraction ---------------------------------------------------------

    def test_collect_dependencies(self):
        ast = parse_formula("SUM(A1:B2)+C3*4")
        deps = collect_dependencies(ast)
        self.assertEqual(deps, {(0, 0), (1, 0), (0, 1), (1, 1), (2, 2)})

    def test_parse_roundtrip_types(self):
        ast = parse_formula("1+2")
        self.assertIsNotNone(ast)


if __name__ == "__main__":
    unittest.main()
