"""PocketSheets — a self-contained spreadsheet engine.

A production-minded, zero-dependency Python implementation of the core Excel
experience: grid + formulas, pivot tables, charts, a VBA-style macro engine,
and realtime multi-client collaboration over a small JSON/TCP protocol.

Modules:
    values  — cell value model & coercion helpers
    formula — formula tokenizer / parser / evaluator / function library
    model   — Sheet & Workbook with recalculation & (de)serialization
    pivot   — pivot table builder
    charts  — chart model + SVG renderer
    macros  — VBA-subset macro interpreter
    collab  — realtime collaboration server & client
    app     — high-level Spreadsheet facade + CLI demo
"""

from .model import Workbook, Sheet
from .app import Spreadsheet

__version__ = "1.0.0"
__all__ = ["Workbook", "Sheet", "Spreadsheet", "__version__"]
