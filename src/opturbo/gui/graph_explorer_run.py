"""Sequential execution of Graph Explorer parameter-study plans."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import uuid
from tkinter import messagebox

from ..models import ProjectConfig
from ..objectives import objective_value
from ..paths import APPLICATION_ROOT as APP_ROOT
from ..storage import ProjectStore, atomic_json
from ..workflows import get_workflow
from ..workflows.axisymmetric_2d_open_turbine.geometry.parameters import OpenTurbineParameters


class GraphExplorerRunMixin:
    """Start and supervise serial candidate runs from a generated study plan."""

    def _run_graph_study(self) -> None:
        """Snapshot the current preview and dispatch its rows to one worker."""
        if self.worker and self.worker.is_alive():
            return
        if self.graph_source_mode_var.get() != "Study plan preview":
            messagebox.showinfo("Run study", "Switch to Study plan preview before starting a study.")
            return

        self._refresh_graph_plan_preview()
        plan = self.graph_plan
        if not isinstance(plan, dict):
            messagebox.showerror("Cannot start study", "Generate a valid plan preview first.")
            return
        rows = plan.get("rows")
        if not isinstance(rows, list) or not rows:
            messagebox.showerror("Cannot start study", "The selected plan contains no rows.")
            return

        try:
            config = self._read_model_from_fields()
            workflow = get_workflow(config.workflow_id, APP_ROOT)
            if (getattr(workflow, "run_only", False)
                    and plan.get("method") != "baseline"):
                supported = OpenTurbineParameters.__dataclass_fields__
                unsupported = [
                    key for key in plan.get("selected_keys", [])
                    if not isinstance(key, str)
                    or not key.startswith("geometry.")
                    or key.partition(".")[2] not in supported
                ]
                if unsupported:
                    raise ValueError(
                        "The selected open-turbine workflow can vary only existing "
                        "geometry.<field> VariableSpecs for its open-turbine geometry. "
                        "These selected variables do not affect that workflow: "
                        + ", ".join(unsupported)
                    )
        except Exception as error:
            messagebox.showerror("Cannot start study", str(error))
            return

        if not self._require_saved_project():
            return
        assert self.store is not None
        store = self.store
        config = deepcopy(self.config_model)
        plan_snapshot = deepcopy(plan)
        study_id = uuid.uuid4().hex
        row_count = len(rows)
        with self.history_lock:
            first_evaluation = len(self.history) + 1
        self.graph_study_progress.configure(maximum=row_count, value=0)
        self.graph_study_status_var.set(f"Starting {row_count} study row(s)…")
        self._start_worker(
            lambda: self._parameter_study_worker(
                plan_snapshot, config, store, study_id, first_evaluation),
            f"Running parameter study ({row_count} rows)",
            task="parameter_study",
        )

    def _parameter_study_worker(
        self,
        plan: dict[str, object],
        base_config: ProjectConfig,
        store: ProjectStore,
        study_id: str,
        first_evaluation: int,
    ) -> None:
        """Run each row serially and emit normal result events for persistence."""
        completed = 0
        failed = 0
        attempted = 0
        rows = plan.get("rows", [])
        selected_keys = [str(key) for key in plan.get("selected_keys", [])]
        method = str(plan.get("method", ""))
        seed = plan.get("seed")
        try:
            workflow = get_workflow(base_config.workflow_id, APP_ROOT)
            run_only = bool(getattr(workflow, "run_only", False))
            runner = workflow.create_runner(
                lambda line: self.events.put(("log", line)),
                self.terminate_requested.is_set,
            )
            total = len(rows)
            for position, raw_row in enumerate(rows, start=1):
                if self.stop_requested.is_set():
                    break
                if not isinstance(raw_row, dict):
                    failed += 1
                    self.events.put(("log", f"Study row {position} is malformed and was skipped."))
                    self.events.put(("parameter_study_progress", {
                        "completed": position, "total": total,
                        "row_id": f"row {position}", "status": "skipped: malformed row",
                    }))
                    continue

                row_index = int(raw_row.get("index", position))
                row_id = str(raw_row.get("row_id", f"row:{row_index}"))
                raw_values = raw_row.get("parameter_values", {})
                if not isinstance(raw_values, dict):
                    raw_values = {}
                parameter_values = {str(key): float(value)
                                    for key, value in raw_values.items()}
                candidate = store.candidate_dir(0, row_index)
                row_metadata = raw_row.get("metadata", {})
                study_metadata = {
                    "study_id": study_id,
                    "study_row_id": row_id,
                    "study_row_index": row_index,
                    "study_method": method,
                    "study_seed": seed,
                    "study_sample_count": plan.get("sample_count"),
                    "study_schema_version": plan.get("schema_version"),
                    "study_selected_keys": selected_keys,
                    "study_baseline_values": plan.get("baseline_values", {}),
                    "study_row_metadata": row_metadata,
                    "parameter_values": parameter_values,
                }
                self.events.put(("parameter_study_progress", {
                    "completed": position - 1, "total": total,
                    "row_id": row_id, "status": "running",
                }))
                self.events.put(("log", f"Study row {position}/{total}: {row_id}"))
                if not run_only:
                    self.events.put(("candidate", {
                        "generation": 0, "candidate": row_index,
                        "genome": parameter_values,
                    }))

                attempted += 1
                evaluation = first_evaluation + row_index - 1
                row_status = "failed"
                try:
                    if run_only:
                        row_config = self._open_turbine_study_config(
                            base_config, parameter_values, selected_keys,
                            method == "baseline")
                        study_metadata["applied_geometry"] = {
                            name: float(getattr(row_config.geometry, name))
                            for name in OpenTurbineParameters.__dataclass_fields__
                        }
                        result = runner.evaluate(row_config, candidate)
                    else:
                        row_config, genome = self._duct_study_inputs(
                            base_config, parameter_values, selected_keys)
                        result = runner.evaluate(row_config, genome, candidate)

                    event = {
                        **result,
                        **study_metadata,
                        "evaluation": evaluation,
                        "generation": 0,
                        "candidate": row_index,
                        "run_only": run_only,
                        "status": result.get("status", "completed"),
                    }
                    if not run_only:
                        event["objective"] = row_config.ga.objective
                        event["fitness"] = objective_value(result, row_config.ga.objective)
                    atomic_json(candidate / "study_result.json", event)
                    if event["status"] == "completed":
                        completed += 1
                        row_status = "completed"
                    else:
                        failed += 1
                        row_status = "failed"
                    self.events.put(("result", event))
                except Exception as error:
                    failed += 1
                    event = {
                        **study_metadata,
                        "evaluation": evaluation,
                        "generation": 0,
                        "candidate": row_index,
                        "run_only": run_only,
                        "workflow_id": base_config.workflow_id,
                        "status": "failed",
                        "error": str(error),
                        "candidate_dir": str(candidate),
                    }
                    if not run_only:
                        event["objective"] = base_config.ga.objective
                    atomic_json(candidate / "study_result.json", event)
                    self.events.put(("log", f"Study row {row_id} failed: {error}"))
                    self.events.put(("result", event))
                    if self.terminate_requested.is_set():
                        break
                finally:
                    self.events.put(("parameter_study_progress", {
                        "completed": position, "total": total,
                        "row_id": row_id,
                        "status": row_status,
                    }))

            stopped = self.stop_requested.is_set() or self.terminate_requested.is_set()
            state = "stopped" if stopped else "completed"
            self.events.put((
                "done",
                f"Parameter study {state}: {completed} completed, {failed} failed; "
                f"{attempted} of {len(rows)} row(s) attempted.",
            ))
        except Exception as error:
            self.events.put(("error", str(error)))

    @staticmethod
    def _duct_study_inputs(
        config: ProjectConfig,
        parameter_values: dict[str, float],
        selected_keys: list[str],
    ) -> tuple[ProjectConfig, dict[str, float]]:
        """Apply a row to a private config snapshot and the runner genome."""
        variables = []
        genome: dict[str, float] = {}
        selected = set(selected_keys)
        for spec in config.design_variables:
            if spec.key not in parameter_values:
                raise ValueError(f"Study row is missing design variable {spec.key!r}.")
            value = parameter_values[spec.key]
            is_selected = spec.key in selected
            variables.append(replace(spec, value=value, optimize=is_selected))
            if is_selected:
                genome[spec.key] = value
        return replace(config, design_variables=variables), genome

    @staticmethod
    def _open_turbine_study_config(
        config: ProjectConfig,
        parameter_values: dict[str, float],
        selected_keys: list[str],
        baseline: bool,
    ) -> ProjectConfig:
        """Apply only VariableSpecs that the open-turbine runner consumes."""
        supported = set(OpenTurbineParameters.__dataclass_fields__)
        overrides: dict[str, float] = {}
        if not baseline:
            for key in selected_keys:
                prefix, separator, field = key.partition(".")
                if prefix != "geometry" or not separator or field not in supported:
                    raise ValueError(
                        f"Study variable {key!r} does not map to open-turbine geometry."
                    )
                overrides[field] = parameter_values[key]
        geometry = replace(config.geometry, **overrides)
        return replace(config, geometry=geometry)
