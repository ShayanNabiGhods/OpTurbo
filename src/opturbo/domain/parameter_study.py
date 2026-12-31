"""Workflow-independent design-matrix generation for parameter studies.

The generator consumes the project's existing :class:`VariableSpec` objects
and returns dictionaries containing only JSON-serializable values. It plans
design points; workflow runners and project persistence are owned by later
integration layers.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from typing import Literal

from .design import VariableSpec


StudyMethod = Literal["baseline", "one_at_a_time", "latin_hypercube"]
_METHODS = ("baseline", "one_at_a_time", "latin_hypercube")


def generate_parameter_study(
    variables: Sequence[VariableSpec],
    method: StudyMethod,
    *,
    selected_keys: Sequence[str] | None = None,
    sample_count: int | None = None,
    seed: int = 0,
) -> dict[str, object]:
    """Build a reproducible, serializable parameter-study plan.

    ``variables`` must be the project's current design-variable specs, so the
    generator keeps their keys, units, values, and bounds as supplied. If
    ``selected_keys`` is omitted, specs with ``optimize=True`` are selected,
    matching the existing Design-tab default. An explicit key list is a
    study-specific selection and may include any known spec; every unselected
    spec remains at its current value in every row.

    ``baseline`` returns one current-design row. ``one_at_a_time`` returns the
    baseline plus a minimum and maximum row for each selected key. For
    ``latin_hypercube``, ``sample_count`` is the number of sampled rows and
    ``seed`` controls a dependency-free, reproducible stratified sampler.
    The returned plan and rows contain only JSON-serializable dictionaries,
    lists, strings, numbers, booleans, and ``None``.
    """
    if method not in _METHODS:
        choices = ", ".join(_METHODS)
        raise ValueError(f"Unknown parameter-study method {method!r}; choose one of {choices}.")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed must be an integer.")

    specs = list(variables)
    by_key: dict[str, VariableSpec] = {}
    variable_rows: list[dict[str, object]] = []
    baseline_values: dict[str, float] = {}
    for spec in specs:
        if not isinstance(spec.key, str) or not spec.key.strip():
            raise ValueError("Every design variable must have a non-empty string key.")
        if spec.key in by_key:
            raise ValueError(f"Duplicate design-variable key: {spec.key!r}.")
        values = (spec.value, spec.minimum, spec.maximum)
        if not all(math.isfinite(value) for value in values):
            raise ValueError(f"{spec.label}: value and bounds must be finite.")
        if spec.minimum >= spec.maximum:
            raise ValueError(f"{spec.label}: minimum must be less than maximum.")
        if not spec.minimum <= spec.value <= spec.maximum:
            raise ValueError(f"{spec.label}: baseline value must be inside its bounds.")

        by_key[spec.key] = spec
        baseline_values[spec.key] = spec.value
        variable_rows.append({
            "key": spec.key,
            "label": spec.label,
            "baseline_value": spec.value,
            "minimum": spec.minimum,
            "maximum": spec.maximum,
            "optimize": spec.optimize,
        })

    if selected_keys is None:
        selected = [spec.key for spec in specs if spec.optimize]
    else:
        if isinstance(selected_keys, str):
            raise ValueError("selected_keys must be a sequence of variable keys, not one string.")
        selected = list(selected_keys)
        if any(not isinstance(key, str) or not key.strip() for key in selected):
            raise ValueError("selected_keys must contain non-empty string variable keys.")
        if len(set(selected)) != len(selected):
            raise ValueError("selected_keys must not contain duplicates.")
        unknown = [key for key in selected if key not in by_key]
        if unknown:
            raise ValueError(f"Unknown selected design-variable key(s): {', '.join(map(str, unknown))}.")

    if method in {"one_at_a_time", "latin_hypercube"} and not selected:
        raise ValueError(f"Select at least one design variable for {method.replace('_', ' ')}.")
    if method == "latin_hypercube":
        if isinstance(sample_count, bool) or not isinstance(sample_count, int) or sample_count < 1:
            raise ValueError("sample_count must be a positive integer for Latin-hypercube sampling.")
    elif sample_count is not None:
        raise ValueError("sample_count is only used for Latin-hypercube sampling.")

    rows: list[dict[str, object]] = []

    def add_row(row_id: str, row_method: str, values: dict[str, float],
                metadata: dict[str, object]) -> None:
        rows.append({
            "row_id": row_id,
            "index": len(rows) + 1,
            "method": row_method,
            "seed": seed,
            "parameter_values": values,
            "metadata": metadata,
        })

    if method == "baseline":
        add_row("baseline", "baseline", dict(baseline_values), {"kind": "current_design"})
    elif method == "one_at_a_time":
        add_row("baseline", "baseline", dict(baseline_values), {"kind": "current_design"})
        for key in selected:
            spec = by_key[key]
            for bound_name, value in (("minimum", spec.minimum), ("maximum", spec.maximum)):
                values = dict(baseline_values)
                values[key] = value
                add_row(
                    f"oat:{key}:{bound_name}",
                    "one_at_a_time",
                    values,
                    {"changed_key": key, "bound": bound_name, "value": value},
                )
    else:
        assert sample_count is not None
        rng = random.Random(seed)
        columns: dict[str, list[tuple[float, int]]] = {}
        for key in selected:
            spec = by_key[key]
            strata = list(range(sample_count))
            rng.shuffle(strata)
            span = spec.maximum - spec.minimum
            columns[key] = [
                (spec.minimum + ((stratum + rng.random()) / sample_count) * span, stratum)
                for stratum in strata
            ]
        for index in range(sample_count):
            values = dict(baseline_values)
            strata_for_row: dict[str, int] = {}
            for key in selected:
                values[key], strata_for_row[key] = columns[key][index]
            add_row(
                f"lhs:{index + 1:04d}",
                "latin_hypercube",
                values,
                {"sample_index": index + 1, "strata": strata_for_row},
            )

    return {
        "schema_version": 1,
        "method": method,
        "seed": seed,
        "sample_count": sample_count,
        "selected_keys": selected,
        "baseline_values": baseline_values,
        "variables": variable_rows,
        "row_count": len(rows),
        "rows": rows,
    }
