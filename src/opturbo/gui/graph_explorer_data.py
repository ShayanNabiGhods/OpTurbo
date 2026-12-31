"""Small, Tk-free reader for existing OpTurbo result-history files."""

from __future__ import annotations

import json
import math
from pathlib import Path


def finite_number(value: object) -> float | None:
    """Return a finite JSON number, excluding booleans and invalid values."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (OverflowError, TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def read_saved_history(
    path: Path,
) -> tuple[list[dict[str, object]], list[str], str]:
    """Read ``evaluations`` rows and report malformed or unusable data.

    Numeric top-level values retain their field names. Numeric entries from a
    ``genome``, study ``parameter_values``, or ``applied_geometry`` mapping
    are exposed under qualified names so they cannot collide with result
    fields. The input file is never modified.
    """
    filename = path.name
    try:
        if not path.is_file():
            return [], [], f"No {filename} file exists in the active project."
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        return [], [], f"Could not read {filename}: {error}"
    if not isinstance(payload, dict) or not isinstance(payload.get("evaluations"), list):
        return [], [], f"{filename} does not contain an evaluations list."

    records: list[dict[str, object]] = []
    fields: list[str] = []
    seen_fields: set[str] = set()
    malformed_rows = 0
    rows_without_numeric_fields = 0
    non_finite_values = 0
    malformed_genomes = 0
    malformed_parameters = 0
    for order, row in enumerate(payload["evaluations"], start=1):
        if not isinstance(row, dict):
            malformed_rows += 1
            continue
        numeric: dict[str, float] = {}
        for name, value in row.items():
            if name == "genome" or not isinstance(name, str):
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            number = finite_number(value)
            if number is None:
                non_finite_values += 1
                continue
            numeric[name] = number
        genome = row.get("genome")
        if isinstance(genome, dict):
            for name, value in genome.items():
                if not isinstance(name, str) or isinstance(value, bool):
                    continue
                if not isinstance(value, (int, float)):
                    continue
                number = finite_number(value)
                if number is None:
                    non_finite_values += 1
                    continue
                numeric[f"genome.{name}"] = number
        elif genome is not None:
            malformed_genomes += 1
        parameters = row.get("parameter_values")
        if isinstance(parameters, dict):
            for name, value in parameters.items():
                if not isinstance(name, str) or isinstance(value, bool):
                    continue
                if not isinstance(value, (int, float)):
                    continue
                number = finite_number(value)
                if number is None:
                    non_finite_values += 1
                    continue
                numeric[f"parameters.{name}"] = number
        elif parameters is not None:
            malformed_parameters += 1
        applied_geometry = row.get("applied_geometry")
        if isinstance(applied_geometry, dict):
            for name, value in applied_geometry.items():
                if not isinstance(name, str) or isinstance(value, bool):
                    continue
                if not isinstance(value, (int, float)):
                    continue
                number = finite_number(value)
                if number is None:
                    non_finite_values += 1
                    continue
                numeric[f"applied_geometry.{name}"] = number
        elif applied_geometry is not None:
            malformed_parameters += 1
        if not numeric:
            rows_without_numeric_fields += 1
            continue
        for name in numeric:
            if name not in seen_fields:
                fields.append(name)
                seen_fields.add(name)
        status = row.get("status", "completed")
        records.append({
            "order": order,
            "status": status if isinstance(status, str) else "unknown",
            "evaluation": row.get("evaluation", order),
            "numeric": numeric,
        })

    diagnostics = (
        f"Loaded {len(records)} usable row(s); omitted {malformed_rows} malformed row(s), "
        f"{rows_without_numeric_fields} row(s) without finite numeric fields, and "
        f"{malformed_genomes} malformed genome value(s), "
        f"{malformed_parameters} malformed parameter value(s); ignored {non_finite_values} "
        "non-finite numeric value(s)."
    )
    return records, fields, diagnostics
