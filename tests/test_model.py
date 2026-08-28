"""Workbook / Sheet model tests: grid, formulas, recalc, cycles, serialization."""

import unittest

from excel_clone.model import Workbook, Sheet


class SheetTests(unittest.TestCase):
    def setUp(self):
        self.wb = Workbook()
        self.sheet = self.wb.active

    def test_set_get_values(self):
        self.sheet.set(0, 0, 42)
        self.assertEqual(self.sheet.get_value(0, 0), 42)
        self.sheet.set_by_name("B2", "hello")
        self.assertEqual(self.sheet.get_value_by_name("B2"), "hello")
        self.assertIsNone(self.sheet.get_value(5, 5))

    def test_empty_string_clears(self):
        self.sheet.set(0, 0, 42)
        self.sheet.set(0, 0, "")
        self.assertIsNone(self.sheet.get_value(0, 0))

    def test_formula_evaluation_and_recalc(self):
        self.sheet.set_by_name("A1", 10)
        self.sheet.set_by_name("A2", 20)
        self.sheet.set_by_name("A3", "=A1+A2")
        self.assertEqual(self.sheet.get_value_by_name("A3"), 30.0)
        self.sheet.set_by_name("A2", 5)
        self.assertEqual(self.sheet.get_value_by_name("A3"), 15.0)

    def test_chained_formulas(self):
        self.sheet.set_by_name("A1", 2)
        self.sheet.set_by_name("A2", "=A1*3")
        self.sheet.set_by_name("A3", "=A2+1")
        self.assertEqual(self.sheet.get_value_by_name("A3"), 7.0)

    def test_circular_reference(self):
        self.sheet.set_by_name("A1", "=B1")
        self.sheet.set_by_name("B1", "=A1")
        self.assertEqual(self.sheet.get_value_by_name("A1"), "#CYCLE!")
        self.assertEqual(self.sheet.get_value_by_name("B1"), "#CYCLE!")

    def test_self_reference(self):
        self.sheet.set_by_name("A1", "=A1+1")
        self.assertEqual(self.sheet.get_value_by_name("A1"), "#CYCLE!")

    def test_error_propagation_string(self):
        self.sheet.set_by_name("A1", 1)
        self.sheet.set_by_name("B1", "=1/0")
        self.sheet.set_by_name("C1", "=B1+1")
        self.assertEqual(self.sheet.get_value_by_name("B1"), "#DIV/0!")
        self.assertEqual(self.sheet.get_value_by_name("C1"), "#DIV/0!")

    def test_unknown_function(self):
        self.sheet.set_by_name("A1", "=NOPE(1)")
        self.assertEqual(self.sheet.get_value_by_name("A1"), "#NAME?")

    def test_recalc_version_bump(self):
        v0 = self.wb.version
        self.sheet.set_by_name("A1", 1)
        self.wb.recalc()
        self.assertGreater(self.wb.version, v0)

    def test_used_bounds(self):
        self.sheet.set_by_name("C3", 1)
        self.sheet.set_by_name("A1", 2)
        self.assertEqual(self.sheet.used_bounds(), (0, 0, 2, 2))

    def test_grid(self):
        self.sheet.set_by_name("A1", 1)
        self.sheet.set_by_name("B1", "=A1*2")
        grid = self.sheet.grid(rows=2, cols=2)
        self.assertEqual(grid[0], [1, 2.0])
        self.assertEqual(grid[1], [None, None])

    def test_sheet_management(self):
        s2 = self.wb.add_sheet("Data")
        self.assertIs(self.wb.get_sheet("Data"), s2)
        with self.assertRaises(ValueError):
            self.wb.add_sheet("Data")
        self.wb.remove_sheet("Data")
        self.assertIsNone(self.wb.get_sheet("Data"))
        with self.assertRaises(ValueError):
            self.wb.remove_sheet("Sheet1")

    def test_serialization_roundtrip(self):
        self.sheet.set_by_name("A1", 10)
        self.sheet.set_by_name("A2", "=A1*2")
        self.sheet.set_by_name("B2", "text")
        self.wb.add_sheet("Second")
        data = self.wb.to_dict()
        wb2 = Workbook.from_dict(data)
        self.assertEqual(wb2.sheets[0].get_value_by_name("A2"), 20.0)
        self.assertEqual(wb2.sheets[1].name, "Second")
        self.assertEqual(wb2.sheets[0].get_raw_by_name("B2"), "text")

    def test_render_text(self):
        self.sheet.set_by_name("A1", 1)
        self.sheet.set_by_name("B1", "=A1+1")
        text = self.wb.render_text(rows=3, cols=2)
        self.assertIn("A", text)
        self.assertIn("1", text)
        self.assertIn("2", text)

    def test_formula_string_starts_with_equals_only(self):
        self.sheet.set_by_name("A1", "=SUM(1,2)")
        self.sheet.set_by_name("A2", "hello")  # no leading '=' -> literal text
        self.assertEqual(self.sheet.get_value_by_name("A1"), 3.0)
        self.assertEqual(self.sheet.get_value_by_name("A2"), "hello")


if __name__ == "__main__":
    unittest.main()
