"""Chart tests: data extraction from sheet ranges and SVG rendering."""

import unittest

from excel_clone.model import Workbook
from excel_clone.charts import chart_from_sheet, render_svg, Chart


def sales_workbook():
    wb = Workbook()
    s = wb.active
    data = [
        ["", "Widget", "Gadget"],
        ["East", 10, 5],
        ["West", 8, 7],
        ["North", 12, 3],
    ]
    for r, row in enumerate(data):
        for c, v in enumerate(row):
            s.set(c, r, v)
    return wb


class ChartTests(unittest.TestCase):
    def setUp(self):
        self.wb = sales_workbook()

    def test_bar_chart_extraction(self):
        chart = chart_from_sheet(self.wb.active, "bar", 0, 0, 3, 2, title="Sales")
        self.assertEqual(chart.kind, "bar")
        self.assertEqual(chart.categories, ["Widget", "Gadget"])
        self.assertEqual([s["name"] for s in chart.series], ["East", "West", "North"])
        self.assertEqual(chart.series[0]["values"], [10, 5])
        self.assertEqual(chart.series[2]["values"], [12, 3])

    def test_categories_in_first_column(self):
        chart = chart_from_sheet(self.wb.active, "line", 0, 0, 3, 2,
                                 categories_in_first_column=True)
        self.assertEqual(chart.categories, ["East", "West", "North"])
        self.assertEqual([s["name"] for s in chart.series], ["Widget", "Gadget"])
        self.assertEqual(chart.series[0]["values"], [10, 8, 12])

    def test_unsupported_kind(self):
        with self.assertRaises(ValueError):
            chart_from_sheet(self.wb.active, "radar", 0, 0, 3, 2)

    def test_empty_range(self):
        with self.assertRaises(ValueError):
            chart_from_sheet(self.wb.active, "bar", 0, 0, 0, 0)

    def test_bar_svg_structure(self):
        chart = chart_from_sheet(self.wb.active, "bar", 0, 0, 3, 2, title="Sales")
        svg = render_svg(chart)
        self.assertTrue(svg.startswith("<svg"))
        self.assertTrue(svg.endswith("</svg>"))
        self.assertIn("<rect", svg)
        self.assertIn("Widget", svg)
        self.assertIn("East", svg)
        self.assertIn("Sales", svg)

    def test_line_svg_structure(self):
        chart = chart_from_sheet(self.wb.active, "line", 0, 0, 3, 2, title="Trend")
        svg = render_svg(chart)
        self.assertIn("<polyline", svg)
        self.assertIn("<circle", svg)

    def test_pie_svg_structure(self):
        chart = chart_from_sheet(self.wb.active, "pie", 0, 0, 3, 1, title="Pie")
        svg = render_svg(chart)
        self.assertIn("<path", svg)
        self.assertIn("%", svg)  # percentages in legend

    def test_pie_zero_total_raises(self):
        wb = Workbook()
        wb.active.set(0, 0, "cat")
        wb.active.set(0, 1, 0)
        chart = chart_from_sheet(wb.active, "pie", 0, 0, 1, 0)
        with self.assertRaises(ValueError):
            render_svg(chart)

    def test_chart_to_dict(self):
        chart = Chart("bar", title="t", categories=["a", "b"],
                      series=[{"name": "s1", "values": [1.0, 2.0]}])
        d = chart.to_dict()
        self.assertEqual(d["kind"], "bar")
        self.assertEqual(d["series"][0]["values"], [1.0, 2.0])

    def test_missing_values_rendered_as_zero(self):
        wb = Workbook()
        s = wb.active
        s.set(0, 0, "")
        s.set(1, 0, "A")
        s.set(2, 0, "B")
        s.set(0, 1, "S")
        s.set(1, 1, 5)
        s.set(2, 1, None)
        chart = chart_from_sheet(s, "bar", 0, 0, 1, 2)
        self.assertEqual(chart.series[0]["values"], [5.0, None])
        svg = render_svg(chart)  # must not raise
        self.assertIn("<rect", svg)


if __name__ == "__main__":
    unittest.main()
