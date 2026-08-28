"""High-level Spreadsheet facade + CLI demo.

PocketSheets is a self-contained spreadsheet engine with:
    grid + formulas, pivot tables, charts (SVG), VBA-style macros,
    and realtime multi-client collaboration.

CLI demo:
    python3 -m excel_clone.app demo
"""

from __future__ import annotations

import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .model import Workbook, Sheet
from .formula import cell_name
from .pivot import PivotTable
from .charts import Chart, chart_from_sheet, render_svg
from .macros import MacroInterpreter
from .collab import CollabServer, CollabClient
from .values import CellValue


class Spreadsheet:
    """Excel-like facade over the engine modules."""

    def __init__(self) -> None:
        self.workbook = Workbook()

    # -- grid ------------------------------------------------------------------

    @property
    def sheet(self) -> Sheet:
        return self.workbook.active

    def add_sheet(self, name: str) -> Sheet:
        return self.workbook.add_sheet(name)

    def set(self, coord: str, value: Any) -> None:
        self.sheet.set_by_name(coord, value)

    def set_formula(self, coord: str, formula: str) -> None:
        self.sheet.set_by_name(coord, formula if formula.startswith("=") else "=" + formula)

    def get(self, coord: str) -> CellValue:
        return self.sheet.get_value_by_name(coord)

    def fill_range(self, c1: str, c2: str, value: Any) -> None:
        from .formula import parse_cell_ref
        cc1, rr1 = parse_cell_ref(c1)
        cc2, rr2 = parse_cell_ref(c2)
        for r in range(min(rr1, rr2), max(rr1, rr2) + 1):
            for c in range(min(cc1, cc2), max(cc1, cc2) + 1):
                self.sheet.set(c, r, value)

    # -- pivot -------------------------------------------------------------------

    def pivot(self, range_top_left: str, range_bottom_right: str,
              rows: Sequence[str], columns: Sequence[str] = (),
              values: Sequence[Tuple[str, str]] = (("value", "sum"),)) -> PivotTable:
        from .formula import parse_cell_ref
        c1, r1 = parse_cell_ref(range_top_left)
        c2, r2 = parse_cell_ref(range_bottom_right)
        data = [[self.sheet.get_value(c, r)
                 for c in range(min(c1, c2), max(c1, c2) + 1)]
                for r in range(min(r1, r2), max(r1, r2) + 1)]
        return PivotTable(data, rows=rows, columns=columns, values=values)

    # -- charts -------------------------------------------------------------------

    def chart(self, kind: str, range_top_left: str, range_bottom_right: str,
              title: str = "", categories_in_first_column: bool = False) -> Chart:
        from .formula import parse_cell_ref
        c1, r1 = parse_cell_ref(range_top_left)
        c2, r2 = parse_cell_ref(range_bottom_right)
        return chart_from_sheet(self.sheet, kind, min(r1, r2), min(c1, c2),
                                max(r1, r2), max(c1, c2), title,
                                categories_in_first_column=categories_in_first_column)

    def chart_svg(self, chart: Chart) -> str:
        return render_svg(chart)

    # -- macros --------------------------------------------------------------------

    def run_macro(self, source: str, sheet: Optional[Sheet] = None) -> List[str]:
        interpreter = MacroInterpreter(sheet or self.sheet)
        return interpreter.run(source)

    # -- collaboration ---------------------------------------------------------------

    def start_server(self, host: str = "127.0.0.1", port: int = 0) -> CollabServer:
        return CollabServer(self.workbook, host=host, port=port).start()

    def connect(self, host: str, port: int, client_id: str) -> CollabClient:
        return CollabClient(host, port, client_id).connect()

    # -- export -----------------------------------------------------------------------

    def render_text(self, rows: int = 12, cols: int = 8) -> str:
        return self.workbook.render_text(rows, cols)


# ---------------------------------------------------------------------------
# CLI demo
# ---------------------------------------------------------------------------

def _demo() -> int:
    app = Spreadsheet()
    print("=== PocketSheets demo ===")

    # grid + formulas
    app.fill_range("A1", "A5", None)
    app.set("A1", 10); app.set("A2", 20); app.set("A3", 30); app.set("A4", 40)
    app.set_formula("A6", "=SUM(A1:A4)")
    app.set_formula("A7", "=AVERAGE(A1:A4)")
    app.set_formula("B1", '=IF(A6>50,"big","small")')
    print(app.render_text(8, 4))

    # pivot
    data = [
        ["Region", "Product", "Sales"],
        ["East", "Widget", 10],
        ["East", "Gadget", 5],
        ["West", "Widget", 8],
        ["West", "Gadget", 7],
        ["East", "Widget", 12],
    ]
    app.fill_range("D1", "F6", None)
    for r, row in enumerate(data):
        for c, v in enumerate(row):
            app.set(cell_name(c, r), v)
    pivot = app.pivot("D1", "F6", rows=["Region"], columns=["Product"], values=[("Sales", "sum")])
    print("=== pivot ===")
    for row in pivot.build():
        print(row)

    # chart
    chart = app.chart("bar", "D1", "F6", title="Sales by Region/Product")
    svg = app.chart_svg(chart)
    print("=== chart svg (first 200 chars) ===")
    print(svg[:200])

    # macro
    macro = '''
    ' demo macro
    Dim total As Integer
    total = 0
    For i = 1 To 4
        total = total + Range("A" & i).Value
    Next i
    Range("B3").Value = total
    If total > 50 Then
        MsgBox "total is big"
    Else
        MsgBox "total is small"
    End If
    '''
    logs = app.run_macro(macro)
    print("=== macro logs ===")
    print(logs)
    print("B3 =", app.get("B3"))

    # collaboration
    server = app.start_server(port=0)
    print("=== collab server on port", server.port, "===")
    client = app.connect("127.0.0.1", server.port, "demo-client")
    import time
    deadline = time.time() + 3
    while client.workbook is None and time.time() < deadline:
        time.sleep(0.05)
    print("client snapshot version:", client.version)
    client.set_cell("C1", 99)
    time.sleep(0.3)
    print("server sees C1 =", server.workbook.active.get_value_by_name("C1"))
    print("client version:", client.version)
    client.disconnect()
    server.stop()
    print("=== done ===")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "demo":
        return _demo()
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
