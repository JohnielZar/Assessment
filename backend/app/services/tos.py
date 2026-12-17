"""Table of Specifications computations.

Allocation method
-----------------
1. Weight of each competency = its instructional time / total instructional time x 100
   (or teacher-entered weights when mode = "manual").
2. Items per competency = total items x weight, rounded with the largest-remainder method so
   the counts always add up to the requested total.
3. Items per cognitive level (overall) = total items x level weight, largest remainder.
4. The competency x level matrix is filled by controlled rounding: start from the floor of each
   expected cell value, then add the remaining items to cells with the largest fractional parts
   while respecting both the row totals (step 2) and the column totals (step 3).
"""
from __future__ import annotations

import math
from typing import Any

LEVELS = ["remember", "understand", "apply", "analyze", "evaluate", "create"]
DEFAULT_COGNITIVE_WEIGHTS = {"remember": 20, "understand": 25, "apply": 25, "analyze": 15, "evaluate": 10, "create": 5}


def largest_remainder(total: int, weights: list[float]) -> list[int]:
    if total <= 0 or not weights:
        return [0] * len(weights)
    s = sum(weights)
    if s <= 0:
        base = [total // len(weights)] * len(weights)
        for i in range(total - sum(base)):
            base[i] += 1
        return base
    exact = [total * w / s for w in weights]
    floors = [math.floor(x) for x in exact]
    remainder = total - sum(floors)
    order = sorted(range(len(weights)), key=lambda i: (exact[i] - floors[i], weights[i]), reverse=True)
    for i in order[:remainder]:
        floors[i] += 1
    return floors


def controlled_round(rows: list[int], cols: list[int], weights: list[float]) -> list[list[int]]:
    s = sum(weights) or 1
    exact = [[r * w / s for w in weights] for r in rows]
    matrix = [[math.floor(v) for v in row] for row in exact]
    row_def = [rows[i] - sum(matrix[i]) for i in range(len(rows))]
    col_def = [cols[j] - sum(matrix[i][j] for i in range(len(rows))) for j in range(len(cols))]
    cells = sorted(
        ((exact[i][j] - matrix[i][j], i, j) for i in range(len(rows)) for j in range(len(cols))),
        reverse=True,
    )
    for _, i, j in cells:
        if row_def[i] > 0 and col_def[j] > 0:
            matrix[i][j] += 1
            row_def[i] -= 1
            col_def[j] -= 1
    for i in range(len(rows)):
        j = 0
        while row_def[i] > 0 and j < len(cols):
            if col_def[j] > 0:
                take = min(row_def[i], col_def[j])
                matrix[i][j] += take
                row_def[i] -= take
                col_def[j] -= take
            j += 1
    return matrix


def compute_tos(
    entries: list[dict[str, Any]],
    total_items: int,
    cognitive_weights: dict[str, float] | None = None,
    mode: str = "hours",
) -> dict[str, Any]:
    weights_cfg = {lvl: float((cognitive_weights or DEFAULT_COGNITIVE_WEIGHTS).get(lvl, 0)) for lvl in LEVELS}
    level_weights = [weights_cfg[lvl] for lvl in LEVELS]
    if mode == "manual":
        raw = [float(e.get("weight_percent") or 0) for e in entries]
    else:
        raw = [float(e.get("instructional_hours") or 0) for e in entries]
    total_raw = sum(raw)
    weights = [round(r / total_raw * 100, 2) if total_raw else 0.0 for r in raw]
    items = largest_remainder(total_items, raw)
    level_totals = largest_remainder(total_items, level_weights)
    matrix = controlled_round(items, level_totals, level_weights)

    rows = []
    start = 1
    for idx, e in enumerate(entries):
        n = items[idx]
        row = {
            "competency_id": e.get("competency_id"),
            "competency_text": e.get("competency_text", ""),
            "instructional_hours": float(e.get("instructional_hours") or 0),
            "weight_percent": weights[idx],
            "total_items": n,
            **{lvl: matrix[idx][j] for j, lvl in enumerate(LEVELS)},
            "item_placement": (f"{start}-{start + n - 1}" if n > 1 else str(start)) if n else "",
            "sort_order": idx,
        }
        start += n
        rows.append(row)
    result = {
        "total_items": total_items,
        "cognitive_weights": weights_cfg,
        "entries": rows,
        "level_totals": dict(zip(LEVELS, level_totals)),
        "total_hours": sum(float(e.get("instructional_hours") or 0) for e in entries),
    }
    result["errors"] = validate_tos(result)
    return result


def validate_tos(tos: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    entries = tos.get("entries", [])
    total = int(tos.get("total_items") or 0)
    if not entries:
        errors.append("Add at least one learning competency.")
        return errors
    if total <= 0:
        errors.append("Total number of items must be greater than zero.")
    weight_sum = sum(float(e.get("weight_percent") or 0) for e in entries)
    if abs(weight_sum - 100) > 0.1:
        errors.append(f"Competency weights add up to {weight_sum:.2f}% instead of 100%.")
    cw = tos.get("cognitive_weights") or {}
    cw_sum = sum(float(cw.get(lvl, 0)) for lvl in LEVELS)
    if abs(cw_sum - 100) > 0.1:
        errors.append(f"Cognitive level weights add up to {cw_sum:.2f}% instead of 100%.")
    item_sum = sum(int(e.get("total_items") or 0) for e in entries)
    if item_sum != total:
        errors.append(f"Items per competency add up to {item_sum}, but the test has {total} items.")
    for i, e in enumerate(entries, 1):
        lvl_sum = sum(int(e.get(lvl) or 0) for lvl in LEVELS)
        if lvl_sum != int(e.get("total_items") or 0):
            errors.append(
                f"Row {i}: cognitive levels add up to {lvl_sum} but the competency has {e.get('total_items')} items."
            )
        if any(int(e.get(lvl) or 0) < 0 for lvl in LEVELS):
            errors.append(f"Row {i}: item counts cannot be negative.")
        if not str(e.get("competency_text", "")).strip():
            errors.append(f"Row {i}: competency description is required.")
    return errors


def summarize(entries: list[dict[str, Any]]) -> dict[str, int]:
    return {lvl: sum(int(e.get(lvl) or 0) for e in entries) for lvl in LEVELS}
