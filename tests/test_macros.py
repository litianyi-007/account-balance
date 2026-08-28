"""Macro engine tests: VBA-subset statements, expressions, cell I/O, loops."""

import unittest

from excel_clone.model import Workbook
from excel_clone.macros import MacroInterpreter, MacroError


class MacroTests(unittest.TestCase):
    def setUp(self):
        self.wb = Workbook()
        self.sheet = self.wb.active

    def exec_macro(self, source, sheet=None):
        interp = MacroInterpreter(sheet or self.sheet)
        return interp.run(source)

    def test_dim_and_assignment(self):
        self.exec_macro("Dim x As Integer\nx = 42")
        interp = MacroInterpreter(self.sheet)
        interp.run("x = 7")
        self.assertEqual(interp.vars["x"], 7.0)

    def test_arithmetic_with_variables(self):
        self.exec_macro("Dim a\nDim b\na = 2\nb = a * 3 + 1")
        interp = MacroInterpreter(self.sheet)
        interp.run("Dim a\na = 2 * 3 ^ 2")
        self.assertEqual(interp.vars["a"], 18.0)

    def test_cell_write_read(self):
        self.exec_macro('Range("A1").Value = 100')
        self.assertEqual(self.sheet.get_value_by_name("A1"), 100)
        self.exec_macro('Cells(2, 1) = "hello"')
        self.assertEqual(self.sheet.get_value_by_name("A2"), "hello")

    def test_range_fill(self):
        self.exec_macro('Range("A1:B3").Value = 0')
        for coord in ("A1", "A2", "A3", "B1", "B2", "B3"):
            self.assertEqual(self.sheet.get_value_by_name(coord), 0)

    def test_read_cell_into_variable(self):
        self.sheet.set_by_name("A1", 10)
        self.sheet.set_by_name("A2", 32)
        self.exec_macro("Dim t\n"
                 "t = Range(\"A1\").Value + Range(\"A2\").Value\n"
                 'Range("B1").Value = t')
        self.assertEqual(self.sheet.get_value_by_name("B1"), 42.0)

    def test_read_cells_function(self):
        self.sheet.set_by_name("A1", 5)
        self.sheet.set_by_name("A2", 6)
        self.exec_macro('Range("B1").Value = Cells(1, 1) + Cells(2, 1)')
        self.assertEqual(self.sheet.get_value_by_name("B1"), 11.0)

    def test_if_else(self):
        self.exec_macro("Dim r\n"
                 "x = 5\n"
                 "If x > 3 Then\n"
                 '    r = "big"\n'
                 "Else\n"
                 '    r = "small"\n'
                 "End If")
        interp = MacroInterpreter(self.sheet)
        interp.run("x = 2\n"
                   "If x > 3 Then\n"
                   '    r = "big"\n'
                   "Else\n"
                   '    r = "small"\n'
                   "End If")
        self.assertEqual(interp.vars["r"], "small")

    def test_if_elseif(self):
        interp = MacroInterpreter(self.sheet)
        interp.run("x = 2\n"
                   "If x = 1 Then\n"
                   '    r = "one"\n'
                   "ElseIf x = 2 Then\n"
                   '    r = "two"\n'
                   "Else\n"
                   '    r = "other"\n'
                   "End If")
        self.assertEqual(interp.vars["r"], "two")

    def test_inline_if(self):
        interp = MacroInterpreter(self.sheet)
        interp.run('If 1 > 0 Then r = "yes"')
        self.assertEqual(interp.vars["r"], "yes")

    def test_for_loop(self):
        self.exec_macro("Dim total\n"
                 "total = 0\n"
                 "For i = 1 To 4\n"
                 "    total = total + i\n"
                 "Next i\n"
                 'Range("B1").Value = total')
        self.assertEqual(self.sheet.get_value_by_name("B1"), 10.0)

    def test_for_loop_step(self):
        interp = MacroInterpreter(self.sheet)
        interp.run("s = 0\nFor i = 10 To 2 Step -2\ns = s + i\nNext i")
        self.assertEqual(interp.vars["s"], 30.0)  # 10+8+6+4+2

    def test_for_loop_writes_cells(self):
        self.exec_macro("For i = 1 To 3\n"
                 'Cells(i, 1) = i * 10\n'
                 "Next i")
        self.assertEqual(self.sheet.get_value_by_name("A1"), 10.0)
        self.assertEqual(self.sheet.get_value_by_name("A2"), 20.0)
        self.assertEqual(self.sheet.get_value_by_name("A3"), 30.0)

    def test_while_loop(self):
        interp = MacroInterpreter(self.sheet)
        interp.run("i = 0\n"
                   "While i < 5\n"
                   "    i = i + 1\n"
                   "Wend")
        self.assertEqual(interp.vars["i"], 5.0)

    def test_msgbox_logs(self):
        logs = self.exec_macro('MsgBox "hello"\nMsgBox 1 + 1')
        self.assertEqual(logs, ["hello", "2"])

    def test_comments_and_blank_lines(self):
        logs = self.exec_macro("' comment\n\n' another\nMsgBox \"x\"")
        self.assertEqual(logs, ["x"])

    def test_sub_wrapper(self):
        self.exec_macro("Sub Demo()\n"
                 'Range("A1").Value = 5\n'
                 "End Sub")
        self.assertEqual(self.sheet.get_value_by_name("A1"), 5)

    def test_string_concatenation_in_macro(self):
        interp = MacroInterpreter(self.sheet)
        interp.run('s = "a" & "b" & Range("A1")')
        self.assertEqual(interp.vars["s"], "ab")

    def test_parse_error_raises(self):
        with self.assertRaises(MacroError):
            self.exec_macro("This is not vba")

    def test_missing_end_if_raises(self):
        with self.assertRaises(MacroError):
            self.exec_macro("If 1 Then\nx = 1")

    def test_missing_next_raises(self):
        with self.assertRaises(MacroError):
            self.exec_macro("For i = 1 To 3\nx = i")

    def test_zero_step_raises(self):
        with self.assertRaises(MacroError):
            self.exec_macro("For i = 1 To 3 Step 0\nx = i\nNext i")

    def test_no_sheet_range_write_raises(self):
        interp = MacroInterpreter(sheet=None)
        with self.assertRaises(MacroError):
            interp.run('Range("A1").Value = 1')

    def test_macro_with_sheet_formulas_interop(self):
        self.sheet.set_by_name("A1", 2)
        self.sheet.set_by_name("A2", "=A1*10")
        self.exec_macro('Range("B1").Value = Range("A2").Value + 5')
        self.assertEqual(self.sheet.get_value_by_name("B1"), 25.0)


if __name__ == "__main__":
    unittest.main()
