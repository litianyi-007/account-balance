"""Pivot table tests: grouping, aggregations, totals, errors, structured output."""

import unittest

from excel_clone.pivot import PivotTable

SALES = [
    ["Region", "Product", "Sales", "Qty"],
    ["East", "Widget", 10, 2],
    ["East", "Gadget", 5, 1],
    ["West", "Widget", 8, 4],
    ["West", "Gadget", 7, 2],
    ["East", "Widget", 12, 3],
]


class PivotTableTests(unittest.TestCase):
    def test_row_groups_sum(self):
        pivot = PivotTable(SALES, rows=["Region"], values=[("Sales", "sum")])
        out = pivot.to_dict()
        self.assertEqual(out["rows"], ["Region"])
        self.assertEqual(out["totals"]["Sales"], 42.0)
        groups = {tuple(g["keys"]): g for g in out["groups"]}
        self.assertEqual(groups[("East",)]["columns"][()]["Sales"], 27.0)
        self.assertEqual(groups[("West",)]["columns"][()]["Sales"], 15.0)

    def test_row_and_column_grouping(self):
        pivot = PivotTable(SALES, rows=["Region"], columns=["Product"],
                           values=[("Sales", "sum")])
        out = pivot.to_dict()
        groups = {tuple(g["keys"]): g for g in out["groups"]}
        east = groups[("East",)]
        self.assertEqual(east["columns"][("Widget",)]["Sales"], 22.0)
        self.assertEqual(east["columns"][("Gadget",)]["Sales"], 5.0)
        west = groups[("West",)]
        self.assertEqual(west["columns"][("Widget",)]["Sales"], 8.0)
        self.assertEqual(west["columns"][("Gadget",)]["Sales"], 7.0)

    def test_multiple_value_fields_and_aggregations(self):
        pivot = PivotTable(SALES, rows=["Region"],
                           values=[("Sales", "sum"), ("Qty", "average")])
        out = pivot.to_dict()
        groups = {tuple(g["keys"]): g for g in out["groups"]}
        east = groups[("East",)]
        self.assertEqual(east["columns"][()]["Sales"], 27.0)
        self.assertEqual(east["columns"][()]["Qty"], 2.0)  # (2+1+3)/3
        self.assertEqual(out["totals"]["Sales"], 42.0)
        self.assertEqual(out["totals"]["Qty"], 2.4)  # 12/5

    def test_count_aggregations(self):
        pivot = PivotTable(SALES, rows=["Region"],
                           values=[("Sales", "count"), ("Product", "counta")])
        out = pivot.to_dict()
        groups = {tuple(g["keys"]): g for g in out["groups"]}
        self.assertEqual(groups[("East",)]["columns"][()]["Sales"], 3.0)
        self.assertEqual(groups[("East",)]["columns"][()]["Product"], 3.0)

    def test_min_max(self):
        pivot = PivotTable(SALES, rows=["Region"],
                           values=[("Sales", "min"), ("Sales", "max")])
        out = pivot.to_dict()
        groups = {tuple(g["keys"]): g for g in out["groups"]}
        self.assertEqual(groups[("East",)]["columns"][()]["Sales"], 5.0)
        self.assertEqual(groups[("West",)]["columns"][()]["Sales"], 7.0)

    def test_multi_row_fields(self):
        data = [
            ["Region", "Product", "Sales"],
            ["East", "Widget", 1],
            ["East", "Gadget", 2],
            ["West", "Widget", 3],
        ]
        pivot = PivotTable(data, rows=["Region", "Product"], values=[("Sales", "sum")])
        out = pivot.to_dict()
        groups = {tuple(g["keys"]): g for g in out["groups"]}
        self.assertEqual(groups[("East", "Widget")]["columns"][()]["Sales"], 1.0)
        self.assertEqual(groups[("East", "Gadget")]["columns"][()]["Sales"], 2.0)
        self.assertEqual(groups[("West", "Widget")]["columns"][()]["Sales"], 3.0)
        self.assertEqual(out["totals"]["Sales"], 6.0)

    def test_build_rendered_table(self):
        pivot = PivotTable(SALES, rows=["Region"], columns=["Product"],
                           values=[("Sales", "sum")])
        table = pivot.build()
        self.assertTrue(table)
        # grand total row is last; 总计 label at start
        self.assertEqual(table[-1][0], "总计")
        # body rows
        body = [r for r in table if r and r[0] in ("East", "West")]
        self.assertEqual(len(body), 2)
        # row total of East = 27 at the end of the row (after 2 product cols)
        east = [r for r in body if r[0] == "East"][0]
        self.assertEqual(east[-1], 27.0)

    def test_missing_field_raises(self):
        with self.assertRaises(KeyError):
            PivotTable(SALES, rows=["Nope"], values=[("Sales", "sum")])

    def test_unknown_aggregation_raises(self):
        pivot = PivotTable(SALES, rows=["Region"], values=[("Sales", "bogus")])
        with self.assertRaises(KeyError):
            pivot.to_dict()

    def test_no_header_mode(self):
        data = [["East", "Widget", 10], ["West", "Widget", 20]]
        pivot = PivotTable(data, rows=["col1"], values=[("col3", "sum")],
                           has_header=False)
        out = pivot.to_dict()
        self.assertEqual(out["totals"]["col3"], 30.0)

    def test_empty_data(self):
        pivot = PivotTable([["Region", "Sales"]], rows=["Region"], values=[("Sales", "sum")])
        out = pivot.to_dict()
        self.assertEqual(out["groups"], [])
        self.assertEqual(out["totals"]["Sales"], 0.0)

    def test_text_values_in_sum_are_ignored(self):
        data = [["R", "V"], ["A", "x"], ["A", 3]]
        pivot = PivotTable(data, rows=["R"], values=[("V", "sum")])
        self.assertEqual(pivot.to_dict()["totals"]["V"], 3.0)


if __name__ == "__main__":
    unittest.main()
