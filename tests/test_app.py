"""Integration tests through the Spreadsheet facade (grid+formula+pivot+chart+macro+collab)."""

import time
import unittest

from excel_clone.app import Spreadsheet
from excel_clone.formula import cell_name


class SpreadsheetIntegrationTests(unittest.TestCase):
    def test_full_pipeline(self):
        app = Spreadsheet()
        # grid + formulas
        app.fill_range("A1", "A4", None)
        for i, v in enumerate([10, 20, 30, 40], start=1):
            app.set(f"A{i}", v)
        app.set_formula("A6", "SUM(A1:A4)")
        app.set_formula("B1", 'IF(A6>50,"big","small")')
        self.assertEqual(app.get("A6"), 100.0)
        self.assertEqual(app.get("B1"), "big")

        # pivot over a table
        data = [
            ["Region", "Product", "Sales"],
            ["East", "Widget", 10],
            ["West", "Gadget", 7],
            ["East", "Gadget", 5],
        ]
        for r, row in enumerate(data):
            for c, v in enumerate(row):
                app.set(cell_name(c, r), v)
        pivot = app.pivot("D1", "F4", rows=["Region"], values=[("Sales", "sum")])
        self.assertEqual(pivot.to_dict()["totals"]["Sales"], 22.0)

        # chart
        chart = app.chart("bar", "D1", "F4", title="Sales")
        svg = app.chart_svg(chart)
        self.assertIn("<rect", svg)

        # macro writes into the same sheet
        app.run_macro('Range("G1").Value = SUM(F2:F4)')
        self.assertEqual(app.get("G1"), 22.0)

        # collaboration on the same workbook
        server = app.start_server(port=0)
        self.addCleanup(server.stop)
        client = app.connect("127.0.0.1", server.port, "itest")
        self.addCleanup(client.disconnect)
        deadline = time.time() + 5
        while client.workbook is None and time.time() < deadline:
            time.sleep(0.02)
        self.assertIsNotNone(client.workbook)
        client.set_cell("H1", "=A6/2")
        deadline = time.time() + 5
        while time.time() < deadline:
            v = client.workbook.active.get_value_by_name("H1")
            if v == 50.0:
                break
            time.sleep(0.02)
        self.assertEqual(client.workbook.active.get_value_by_name("H1"), 50.0)
        self.assertEqual(server.workbook.active.get_value_by_name("H1"), 50.0)

    def test_facade_sheets(self):
        app = Spreadsheet()
        s2 = app.add_sheet("Report")
        s2.set_by_name("A1", 1)
        self.assertEqual(app.workbook.get_sheet("Report").get_value_by_name("A1"), 1)


if __name__ == "__main__":
    unittest.main()
