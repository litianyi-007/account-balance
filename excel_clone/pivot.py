"""Pivot tables: group a source range by row/column fields and aggregate values.

Usage:
    data = [["Region","Product","Sales","Qty"],
            ["East","Widget",10,2], ["East","Gadget",5,1], ...]
    pivot = PivotTable(data, rows=["Region"], columns=["Product"],
                       values=[("Sales","sum"), ("Qty","average")])
    table = pivot.build()          # list-of-rows incl. headers & totals
    pivot.to_dict()                # structured result (for tests/UI)

Supported aggregations: sum, count, counta, average, min, max.
Multiple row fields nest; multiple column fields nest; grand totals included.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .values import CellValue, is_empty, to_number, to_string


AGGREGATORS: Dict[str, Callable[[List[CellValue]], CellValue]] = {}


def _register_agg(name: str):
    def deco(fn):
        AGGREGATORS[name] = fn
        return fn
    return deco


@_register_agg("sum")
def _agg_sum(values: List[CellValue]) -> CellValue:
    total = 0.0
    for v in values:
        n = to_number(v)
        if n is not None:
            total += n
    return total


@_register_agg("count")
def _agg_count(values: List[CellValue]) -> CellValue:
    return float(sum(1 for v in values if to_number(v) is not None))


@_register_agg("counta")
def _agg_counta(values: List[CellValue]) -> CellValue:
    return float(sum(1 for v in values if not is_empty(v)))


@_register_agg("average")
def _agg_average(values: List[CellValue]) -> CellValue:
    nums = [to_number(v) for v in values if to_number(v) is not None]
    if not nums:
        return None
    return sum(nums) / len(nums)


@_register_agg("min")
def _agg_min(values: List[CellValue]) -> CellValue:
    nums = [to_number(v) for v in values if to_number(v) is not None]
    return min(nums) if nums else None


@_register_agg("max")
def _agg_max(values: List[CellValue]) -> CellValue:
    nums = [to_number(v) for v in values if to_number(v) is not None]
    return max(nums) if nums else None


class PivotTable:
    def __init__(
        self,
        data: Sequence[Sequence[Any]],
        rows: Sequence[str],
        columns: Sequence[str] = (),
        values: Sequence[Tuple[str, str]] = (("value", "sum"),),
        has_header: bool = True,
    ) -> None:
        self.rows = list(rows)
        self.columns = list(columns)
        self.values = list(values)
        self.has_header = has_header
        self._records = self._normalize(data)

    # -- data normalization --------------------------------------------------

    def _normalize(self, data: Sequence[Sequence[Any]]) -> List[Dict[str, CellValue]]:
        rows = [list(r) for r in data]
        if not rows:
            return []
        header = [to_string(h) for h in rows[0]] if self.has_header else [
            f"col{i + 1}" for i in range(len(rows[0]))
        ]
        body = rows[1:] if self.has_header else rows
        records: List[Dict[str, CellValue]] = []
        for row in body:
            rec: Dict[str, CellValue] = {}
            for i, name in enumerate(header):
                rec[name] = row[i] if i < len(row) else None
            records.append(rec)
        for field in set(self.rows) | set(self.columns) | {v[0] for v in self.values}:
            if field not in header:
                raise KeyError(f"field {field!r} not found in source header {header}")
        return records

    # -- aggregation -----------------------------------------------------------

    def _agg(self, agg_name: str, values: List[CellValue]) -> CellValue:
        fn = AGGREGATORS.get(agg_name)
        if fn is None:
            raise KeyError(f"unknown aggregation {agg_name!r} (use {sorted(AGGREGATORS)})")
        return fn(values)

    def _cell_key(self, rec: Dict[str, CellValue], fields: Sequence[str]) -> Tuple:
        return tuple(to_string(rec[f]) for f in fields)

    # -- build ------------------------------------------------------------------

    def build(self) -> List[List[CellValue]]:
        """Render the pivot table as a list of rows: header block (column-field
        levels + value names), body rows with per-cell aggregates, row totals,
        and a grand-total row."""
        value_fields = [v[0] for v in self.values]
        agg_names = [v[1] for v in self.values]

        groups: Dict[Tuple, Dict[Tuple, List[Dict[str, CellValue]]]] = {}
        row_keys_ordered: List[Tuple] = []
        col_keys_ordered: List[Tuple] = []
        seen_rows: set = set()
        seen_cols: set = set()
        for rec in self._records:
            rk = self._cell_key(rec, self.rows)
            ck = self._cell_key(rec, self.columns)
            if rk not in seen_rows:
                seen_rows.add(rk)
                row_keys_ordered.append(rk)
            if ck not in seen_cols:
                seen_cols.add(ck)
                col_keys_ordered.append(ck)
            groups.setdefault(rk, {}).setdefault(ck, []).append(rec)

        def agg_all(recs: List[Dict[str, CellValue]]) -> List[CellValue]:
            return [self._agg(agg_names[i], [r[value_fields[i]] for r in recs])
                    for i in range(len(self.values))]

        col_block = len(col_keys_ordered) * len(self.values)

        # -- header block ----------------------------------------------------
        header_rows: List[List[CellValue]] = []
        for level in range(max(len(self.columns), 1)):
            row: List[CellValue] = [""] * (len(self.rows) + 1)
            for ck in col_keys_ordered:
                merged = ck[level] if level < len(ck) else ""
                row.extend([merged] * len(self.values))
            row.extend([""] * len(self.values))  # grand-total cells
            header_rows.append(row)
        vrow: List[CellValue] = [""] * (len(self.rows) + 1)
        for ck in col_keys_ordered:
            vrow.extend(value_fields)
        vrow.extend([""] * len(self.values))
        header_rows.append(vrow)

        # -- body + row totals -----------------------------------------------
        body: List[List[CellValue]] = []
        for rk in row_keys_ordered:
            row: List[CellValue] = list(rk) + [""]
            row_recs: List[Dict[str, CellValue]] = []
            for ck in col_keys_ordered:
                recs = groups.get(rk, {}).get(ck, [])
                row_recs.extend(recs)
                row.extend(agg_all(recs))
            row.extend(agg_all(row_recs))
            body.append(row)

        # -- grand total -----------------------------------------------------
        grand_row: List[CellValue] = ["总计"] + [""] * len(self.rows) + [""]
        grand_row.extend([None] * col_block)
        grand_row.extend(agg_all(self._records))

        result: List[List[CellValue]] = []
        result.extend(header_rows)
        result.extend(body)
        result.append(grand_row)
        return result

    # -- structured output -------------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        """Machine-readable pivot result: groups and totals (for UI/tests)."""
        value_fields = [v[0] for v in self.values]
        agg_names = [v[1] for v in self.values]
        groups: Dict[str, Any] = {}
        col_keys: List[Tuple] = []
        seen: set = set()
        for rec in self._records:
            ck = self._cell_key(rec, self.columns)
            if ck not in seen:
                seen.add(ck)
                col_keys.append(ck)
        for rec in self._records:
            rk = self._cell_key(rec, self.rows)
            bucket = groups.setdefault(tuple(rk), {})
            ck = self._cell_key(rec, self.columns)
            bucket.setdefault(list(ck), []).append(rec)
        out_groups = []
        for rk, cols in groups.items():
            row = {"keys": list(rk), "columns": {}}
            for ck, recs in cols.items():
                row["columns"][tuple(ck)] = {
                    value_fields[i]: self._agg(agg_names[i], [r[value_fields[i]] for r in recs])
                    for i in range(len(self.values))
                }
            out_groups.append(row)
        totals = {
            value_fields[i]: self._agg(agg_names[i], [r[value_fields[i]] for r in self._records])
            for i in range(len(self.values))
        }
        return {
            "rows": self.rows,
            "columns": self.columns,
            "values": list(self.values),
            "groups": out_groups,
            "totals": totals,
        }
