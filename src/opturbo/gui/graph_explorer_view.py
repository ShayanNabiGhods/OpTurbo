"""Graph Explorer tab for parameter plans and saved project histories."""

from __future__ import annotations

from pathlib import Path
import tkinter as tk
from tkinter import ttk

from ..domain.parameter_study import generate_parameter_study
from ..models import VariableSpec
from .graph_explorer_data import finite_number, read_saved_history
from .plot import LinePlot
from .widgets import ScrollableFrame


_SOURCE_MODES = ("Study plan preview", "Saved results")
_ORDERED_HISTORY_FIELDS = {"evaluation", "generation", "candidate", "study_row_index"}
_METHOD_LABELS = {
    "Baseline": "baseline",
    "One-at-a-time": "one_at_a_time",
    "Latin hypercube": "latin_hypercube",
}
_FIELD_LABELS = {
    "evaluation": "Evaluation",
    "generation": "Generation",
    "candidate": "Candidate",
    "study_row_index": "Study row",
    "fitness": "Fitness",
    "tsr": "TSR",
    "cp": "Cp",
    "ct": "Ct",
    "cp_normalized": "Cp normalized",
    "ct_normalized": "Ct normalized",
}


class GraphExplorerViewMixin:
    """Build the plan-preview and saved-history graph interface."""

    def _build_graph_explorer_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=10)
        self.graph_explorer_tab = tab
        self.notebook.add(tab, text="  Graph Explorer  ")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(2, weight=1)

        ttk.Label(tab, text="Graph Explorer", style="Title.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 4))
        self.graph_explorer_description_var = tk.StringVar(
            value="Preview parameter-study designs or explore numeric fields from saved project histories.")
        ttk.Label(tab, textvariable=self.graph_explorer_description_var,
                  style="Subtitle.TLabel", wraplength=1150, justify="left").grid(
            row=1, column=0, sticky="ew", pady=(0, 8))

        content = ttk.Panedwindow(tab, orient="horizontal")
        content.grid(row=2, column=0, sticky="nsew")
        controls = ttk.Frame(content, padding=(0, 0, 8, 0))
        review = ttk.Frame(content)
        content.add(controls, weight=1)
        content.add(review, weight=3)
        controls.columnconfigure(0, weight=1)
        controls.rowconfigure(1, weight=1)
        review.columnconfigure(0, weight=1)
        review.rowconfigure(2, weight=3)
        review.rowconfigure(3, weight=2)

        source_frame = ttk.LabelFrame(controls, text="Data source", padding=8)
        source_frame.grid(row=0, column=0, sticky="new")
        self.graph_source_mode_var = tk.StringVar(value="Study plan preview")
        ttk.Label(source_frame, text="Mode").grid(row=0, column=0, sticky="w", pady=3)
        source_combo = ttk.Combobox(
            source_frame, textvariable=self.graph_source_mode_var,
            values=_SOURCE_MODES, state="readonly", width=23)
        source_combo.grid(row=0, column=1, sticky="ew", padx=(6, 0), pady=3)
        source_combo.bind("<<ComboboxSelected>>", self._graph_source_mode_changed)
        source_frame.columnconfigure(1, weight=1)

        self.graph_plan_controls = ttk.LabelFrame(controls, text="Study plan preview", padding=8)
        self.graph_plan_controls.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        self.graph_plan_controls.columnconfigure(1, weight=1)
        self.graph_plan_controls.rowconfigure(3, weight=1)
        ttk.Label(self.graph_plan_controls, text="Method").grid(row=0, column=0, sticky="w", pady=3)
        self.graph_method_var = tk.StringVar(value="One-at-a-time")
        method_combo = ttk.Combobox(
            self.graph_plan_controls, textvariable=self.graph_method_var,
            values=tuple(_METHOD_LABELS), state="readonly", width=18)
        method_combo.grid(row=0, column=1, sticky="ew", padx=(6, 0), pady=3)
        method_combo.bind("<<ComboboxSelected>>", self._graph_plan_method_changed)

        self.graph_seed_label = ttk.Label(self.graph_plan_controls, text="Seed")
        self.graph_seed_label.grid(row=1, column=0, sticky="w", pady=3)
        self.graph_seed_var = tk.StringVar(value="0")
        self.graph_seed_entry = ttk.Entry(
            self.graph_plan_controls, textvariable=self.graph_seed_var, width=12)
        self.graph_seed_entry.grid(row=1, column=1, sticky="w", padx=(6, 0), pady=3)
        self.graph_seed_entry.bind("<Return>", self._refresh_graph_plan_preview)
        self.graph_seed_entry.bind("<FocusOut>", self._refresh_graph_plan_preview)

        self.graph_sample_count_label = ttk.Label(
            self.graph_plan_controls, text="LHS sample count")
        self.graph_sample_count_label.grid(row=2, column=0, sticky="w", pady=3)
        self.graph_sample_count_var = tk.StringVar(value="16")
        self.graph_sample_count_entry = ttk.Entry(
            self.graph_plan_controls, textvariable=self.graph_sample_count_var, width=12)
        self.graph_sample_count_entry.grid(row=2, column=1, sticky="w", padx=(6, 0), pady=3)
        self.graph_sample_count_entry.bind("<Return>", self._refresh_graph_plan_preview)
        self.graph_sample_count_entry.bind("<FocusOut>", self._refresh_graph_plan_preview)

        variables_box = ttk.LabelFrame(self.graph_plan_controls, text="Study variables", padding=4)
        variables_box.grid(row=3, column=0, columnspan=2, sticky="nsew", pady=(7, 4))
        variables_box.columnconfigure(0, weight=1)
        variables_box.rowconfigure(0, weight=1)
        self.graph_variable_scroll = ScrollableFrame(variables_box)
        self.graph_variable_scroll.grid(row=0, column=0, sticky="nsew")
        self.graph_variable_vars: dict[str, tk.BooleanVar] = {}
        self.graph_variable_labels: dict[str, str] = {}
        self.graph_variable_keys: tuple[str, ...] = ()

        ttk.Label(
            self.graph_plan_controls,
            text=("Study selections are independent of GA settings. Unchecked "
                  "variables stay at their current value; each run saves its row ID and values."),
            style="Subtitle.TLabel", wraplength=300, justify="left",
        ).grid(row=4, column=0, columnspan=2, sticky="ew", pady=(2, 5))
        ttk.Button(self.graph_plan_controls, text="Generate plan preview",
                   command=self._refresh_graph_plan_preview).grid(
            row=5, column=0, columnspan=2, sticky="ew", pady=(2, 3))
        self.graph_run_study_button = ttk.Button(
            self.graph_plan_controls, text="Run Study",
            command=self._run_graph_study,
        )
        self.graph_run_study_button.grid(
            row=6, column=0, columnspan=2, sticky="ew", pady=(3, 3))
        self.graph_study_progress = ttk.Progressbar(
            self.graph_plan_controls, mode="determinate", maximum=1, value=0)
        self.graph_study_progress.grid(
            row=7, column=0, columnspan=2, sticky="ew", pady=(3, 2))
        self.graph_study_status_var = tk.StringVar(
            value="Generate a plan preview before starting a study.")
        ttk.Label(
            self.graph_plan_controls, textvariable=self.graph_study_status_var,
            style="Subtitle.TLabel", wraplength=300, justify="left",
        ).grid(row=8, column=0, columnspan=2, sticky="ew", pady=(2, 3))
        self.graph_stop_study_button = ttk.Button(
            self.graph_plan_controls, text="Stop after current row",
            command=self._stop, state="disabled",
        )
        self.graph_stop_study_button.grid(
            row=9, column=0, columnspan=2, sticky="ew", pady=(2, 0))

        self.graph_saved_controls = ttk.LabelFrame(controls, text="Saved project history", padding=8)
        self.graph_saved_controls.grid(row=1, column=0, sticky="new", pady=(8, 0))
        self.graph_saved_controls.columnconfigure(1, weight=1)
        default_history = self._history_filename(self.config_model.workflow_id)
        self.graph_history_file_var = tk.StringVar(value=default_history)
        ttk.Label(self.graph_saved_controls, text="History file").grid(
            row=0, column=0, sticky="w", pady=3)
        history_combo = ttk.Combobox(
            self.graph_saved_controls, textvariable=self.graph_history_file_var,
            values=("optimization_history.json", "run_history.json"),
            state="readonly", width=25)
        history_combo.grid(row=0, column=1, sticky="ew", padx=(6, 0), pady=3)
        history_combo.bind("<<ComboboxSelected>>", self._refresh_graph_saved_results)
        self.graph_status_filter_var = tk.StringVar(value="All statuses")
        ttk.Label(self.graph_saved_controls, text="Status filter").grid(
            row=1, column=0, sticky="w", pady=3)
        status_combo = ttk.Combobox(
            self.graph_saved_controls, textvariable=self.graph_status_filter_var,
            values=("All statuses", "Completed", "Failed"), state="readonly", width=18)
        status_combo.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=3)
        status_combo.bind("<<ComboboxSelected>>", self._refresh_graph_saved_results)
        self.graph_history_note_var = tk.StringVar(value="Open or save a project to read its history files.")
        ttk.Label(self.graph_saved_controls, textvariable=self.graph_history_note_var,
                  style="Subtitle.TLabel", wraplength=300, justify="left").grid(
            row=2, column=0, columnspan=2, sticky="ew", pady=(7, 2))

        axes = ttk.LabelFrame(review, text="Plot", padding=7)
        axes.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        for column in (1, 3, 5):
            axes.columnconfigure(column, weight=1)
        ttk.Label(axes, text="X").grid(row=0, column=0, sticky="w", padx=(0, 3))
        self.graph_x_var = tk.StringVar(value="Study row")
        self.graph_x_combo = ttk.Combobox(axes, textvariable=self.graph_x_var, state="readonly", width=20)
        self.graph_x_combo.grid(row=0, column=1, sticky="ew", padx=(0, 10))
        ttk.Label(axes, text="Y").grid(row=0, column=2, sticky="w", padx=(0, 3))
        self.graph_y_var = tk.StringVar()
        self.graph_y_combo = ttk.Combobox(axes, textvariable=self.graph_y_var, state="readonly", width=25)
        self.graph_y_combo.grid(row=0, column=3, sticky="ew", padx=(0, 10))
        ttk.Label(axes, text="Plot mode").grid(row=0, column=4, sticky="w", padx=(0, 3))
        self.graph_plot_mode_var = tk.StringVar(value="Line")
        mode_combo = ttk.Combobox(
            axes, textvariable=self.graph_plot_mode_var,
            values=("Line", "Scatter"), state="readonly", width=10)
        mode_combo.grid(row=0, column=5, sticky="ew")
        self.graph_x_combo.bind("<<ComboboxSelected>>", self._graph_x_axis_changed)
        self.graph_y_combo.bind("<<ComboboxSelected>>", self._refresh_graph_explorer)
        mode_combo.bind("<<ComboboxSelected>>", self._refresh_graph_explorer)

        self.graph_plot_status_var = tk.StringVar(value="Select a data source to begin.")
        ttk.Label(review, textvariable=self.graph_plot_status_var,
                  style="Subtitle.TLabel", wraplength=900, justify="left").grid(
            row=1, column=0, sticky="ew", pady=(0, 5))
        self.graph_plot = LinePlot(
            review, "Parameter study", "Study row (-)", "Parameter value",
            markers=True, smooth=False, height=310)
        self.graph_plot.grid(row=2, column=0, sticky="nsew")
        table_frame = ttk.LabelFrame(review, text="Rows", padding=4)
        table_frame.grid(row=3, column=0, sticky="nsew", pady=(7, 0))
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)
        table_columns = ("order", "record", "detail", "x_value", "y_value")
        self.graph_rows_tree = ttk.Treeview(
            table_frame, columns=table_columns, show="headings", height=7)
        for name, heading, width in (
            ("order", "Row", 55), ("record", "ID / Evaluation", 130),
            ("detail", "Method / Status", 150), ("x_value", "X value", 110),
            ("y_value", "Y value", 110),
        ):
            self.graph_rows_tree.heading(name, text=heading)
            self.graph_rows_tree.column(name, width=width, minwidth=55, anchor="center", stretch=True)
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.graph_rows_tree.yview)
        self.graph_rows_tree.configure(yscrollcommand=scrollbar.set)
        self.graph_rows_tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        self.graph_plan: dict[str, object] | None = None
        self.graph_saved_records: list[dict[str, object]] = []
        self.graph_saved_fields: list[str] = []
        self.graph_saved_diagnostics = ""
        self.graph_saved_source_path: Path | None = None
        self.graph_x_option_fields: dict[str, str] = {}
        self.graph_y_option_fields: dict[str, str] = {}
        self.notebook.bind("<<NotebookTabChanged>>", self._graph_notebook_tab_changed, add="+")
        self._update_graph_plan_sampling_controls()
        self._show_graph_source_controls()

    def _graph_notebook_tab_changed(self, _event: object | None = None) -> None:
        """Refresh the Explorer after the user opens its tab or changes projects."""
        if str(self.notebook.select()) == str(self.graph_explorer_tab):
            if self.graph_source_mode_var.get() == "Study plan preview":
                self._refresh_graph_plan_preview()
            else:
                self._refresh_graph_saved_results()

    def _graph_source_mode_changed(self, _event: object | None = None) -> None:
        self._show_graph_source_controls()
        self._refresh_graph_explorer()

    def _graph_x_axis_changed(self, _event: object | None = None) -> None:
        """Choose line for ordered histories and scatter for relationships."""
        x_field = self._graph_selected_axis("x")
        if self.graph_source_mode_var.get() == "Saved results" and x_field:
            self.graph_plot_mode_var.set(
                "Line" if x_field in _ORDERED_HISTORY_FIELDS else "Scatter")
        self._refresh_graph_explorer()

    def _graph_plan_method_changed(self, _event: object | None = None) -> None:
        self._update_graph_plan_sampling_controls()
        self._refresh_graph_plan_preview()

    def _update_graph_plan_sampling_controls(self) -> None:
        """Show seed and sample count only for randomized LHS plans."""
        visible = _METHOD_LABELS.get(self.graph_method_var.get()) == "latin_hypercube"
        widgets = (self.graph_seed_label, self.graph_seed_entry,
                   self.graph_sample_count_label, self.graph_sample_count_entry)
        for widget in widgets:
            if visible:
                widget.grid()
            else:
                widget.grid_remove()

    def _show_graph_source_controls(self) -> None:
        preview = self.graph_source_mode_var.get() == "Study plan preview"
        if preview:
            self.graph_saved_controls.grid_remove()
            self.graph_plan_controls.grid()
            self.graph_explorer_description_var.set(
                "Preview the planned parameter values, then run each row as an independent candidate through the selected workflow.")
        else:
            self.graph_plan_controls.grid_remove()
            self.graph_saved_controls.grid()
            self.graph_explorer_description_var.set(
                "Explore numeric fields from the selected project's saved optimization or run history.")

    def _refresh_graph_explorer(self, _event: object | None = None) -> None:
        if self.graph_source_mode_var.get() == "Study plan preview":
            if self.graph_plan is None:
                self._refresh_graph_plan_preview()
            else:
                self._plot_graph_plan()
        else:
            self._refresh_graph_saved_results()

    def _graph_current_variable_specs(self) -> list[VariableSpec]:
        """Read the current Design-tab values without mutating project config."""
        rows = getattr(self, "parsec_rows", [])
        if not rows:
            return list(self.config_model.design_variables)
        specs: list[VariableSpec] = []
        for spec, selected, value, minimum, maximum in rows:
            try:
                specs.append(VariableSpec(
                    spec.key, spec.label, float(value.get()), float(minimum.get()),
                    float(maximum.get()), bool(selected.get())))
            except (TypeError, ValueError) as error:
                raise ValueError(f"Enter numeric values and bounds for {spec.label}.") from error
        return specs

    def _sync_graph_variable_controls(self, specs: list[VariableSpec]) -> None:
        """Rebuild selection checkboxes only when the active design keys change."""
        signature = tuple((spec.key, spec.label) for spec in specs)
        if signature == self.graph_variable_keys and self.graph_variable_vars:
            self.graph_variable_labels = {spec.key: spec.label for spec in specs}
            return
        previous = {key: variable.get() for key, variable in self.graph_variable_vars.items()}
        body = self.graph_variable_scroll.body
        for child in body.winfo_children():
            child.destroy()
        self.graph_variable_vars = {}
        self.graph_variable_labels = {}
        for row, spec in enumerate(specs):
            selected = tk.BooleanVar(value=previous.get(spec.key, spec.optimize))
            label = f"{spec.label}  [{spec.key}]"
            ttk.Checkbutton(
                body, text=label, variable=selected,
                command=self._refresh_graph_plan_preview,
            ).grid(row=row, column=0, sticky="w", padx=3, pady=2)
            self.graph_variable_vars[spec.key] = selected
            self.graph_variable_labels[spec.key] = spec.label
        self.graph_variable_keys = signature

    def _refresh_graph_plan_preview(self, _event: object | None = None) -> None:
        """Generate the selected plan and plot its chosen parameter field."""
        try:
            specs = self._graph_current_variable_specs()
            self._sync_graph_variable_controls(specs)
            selected_keys = [key for key, variable in self.graph_variable_vars.items()
                             if variable.get()]
            method = _METHOD_LABELS.get(self.graph_method_var.get())
            if method is None:
                raise ValueError("Choose a parameter-study method.")
            seed = 0
            sample_count = None
            if method == "latin_hypercube":
                try:
                    seed = int(self.graph_seed_var.get().strip())
                except ValueError as error:
                    raise ValueError("Seed must be an integer.") from error
                try:
                    sample_count = int(self.graph_sample_count_var.get().strip())
                except ValueError as error:
                    raise ValueError("LHS sample count must be a positive integer.") from error
            self.graph_plan = generate_parameter_study(
                specs, method, selected_keys=selected_keys,
                sample_count=sample_count, seed=seed)
            fields = selected_keys or [spec.key for spec in specs]
            current_y = self._graph_selected_axis("y")
            self._set_graph_axis_choices(
                ("__study_row__",), fields, preferred_x="__study_row__",
                preferred_y=current_y)
            self.graph_x_combo.configure(state="disabled")
            self.graph_y_combo.configure(state="readonly")
            self.graph_plot_mode_var.set("Line")
            self.graph_study_progress.configure(
                maximum=int(self.graph_plan.get("row_count", 1)), value=0)
            if not (self.worker and self.worker.is_alive()):
                self.graph_study_status_var.set(
                    f"Plan ready: {self.graph_plan.get('row_count', 0)} row(s).")
            self._plot_graph_plan()
        except (ValueError, TypeError) as error:
            self.graph_plan = None
            self.graph_plot.title = "Parameter study plan preview"
            self.graph_x_option_fields = {}
            self.graph_y_option_fields = {}
            self.graph_x_combo.configure(state="disabled", values=())
            self.graph_y_combo.configure(state="disabled", values=())
            self._clear_graph_rows()
            self.graph_plot.set_series([])
            self.graph_plot_status_var.set(f"Plan preview unavailable: {error}")
            if not (self.worker and self.worker.is_alive()):
                self.graph_study_status_var.set(f"Plan preview unavailable: {error}")

    def _set_graph_axis_choices(
        self, x_fields: list[str] | tuple[str, ...], y_fields: list[str] | tuple[str, ...],
        preferred_x: str | None = None, preferred_y: str | None = None,
    ) -> None:
        """Show readable axis choices while retaining their source field keys."""
        def options(fields: list[str] | tuple[str, ...]) -> dict[str, str]:
            result: dict[str, str] = {}
            used: set[str] = set()
            for field in fields:
                label = self._graph_field_label(field)
                option = label if label not in used else f"{label} [{field}]"
                used.add(option)
                result[option] = field
            return result

        self.graph_x_option_fields = options(x_fields)
        self.graph_y_option_fields = options(y_fields)
        self.graph_x_combo.configure(values=tuple(self.graph_x_option_fields))
        self.graph_y_combo.configure(values=tuple(self.graph_y_option_fields))
        x_choice = next((option for option, field in self.graph_x_option_fields.items()
                         if field == preferred_x), next(iter(self.graph_x_option_fields), ""))
        y_choice = next((option for option, field in self.graph_y_option_fields.items()
                         if field == preferred_y), next(iter(self.graph_y_option_fields), ""))
        self.graph_x_var.set(x_choice)
        self.graph_y_var.set(y_choice)

    def _graph_field_label(self, field: str) -> str:
        if field == "__study_row__":
            return "Study row"
        if field.startswith(("genome.", "parameters.")):
            key = field.split(".", 1)[1]
            return self.graph_variable_labels.get(key, key.replace("_", " ").replace(".", " / ").title())
        if field.startswith("applied_geometry."):
            key = field.removeprefix("applied_geometry.")
            variable_key = f"geometry.{key}"
            return self.graph_variable_labels.get(
                variable_key, key.replace("_", " ").replace(".", " / ").title())
        return _FIELD_LABELS.get(field, field.replace("_", " ").replace(".", " / ").title())

    def _graph_selected_axis(self, axis: str) -> str | None:
        option = self.graph_x_var.get() if axis == "x" else self.graph_y_var.get()
        mapping = self.graph_x_option_fields if axis == "x" else self.graph_y_option_fields
        return mapping.get(option)

    def _plot_graph_plan(self) -> None:
        plan = self.graph_plan
        y_field = self._graph_selected_axis("y")
        if plan is None or y_field is None:
            self.graph_plot.set_series([])
            self.graph_plot_status_var.set("Select a parameter to plot the study plan.")
            self._clear_graph_rows()
            return
        rows = plan.get("rows", [])
        y_values: list[float] = []
        for row in rows:
            values = row.get("parameter_values", {})
            if y_field in values:
                y_values.append(float(values[y_field]))
        self.graph_plot.title = "Parameter study plan preview"
        self.graph_plot.x_label = "Study row (-)"
        self.graph_plot.y_label = self._graph_field_label(y_field)
        self.graph_plot.scatter = False
        self.graph_plot.markers = True
        # Plan rows are consecutive ordinals; the plot's index axis keeps their
        # labels integral instead of inventing fractional study-row positions.
        self.graph_plot.set_series([(self._graph_field_label(y_field), y_values)])
        self.graph_plot_status_var.set(
            f"Plan preview: {plan.get('row_count', 0)} row(s), {plan.get('method', '')}. "
            "Planned parameter values only; no CFD/BEM outputs are available.")
        self._populate_graph_plan_table(rows, y_field)

    def _populate_graph_plan_table(self, rows: list[dict[str, object]], y_field: str) -> None:
        self._set_graph_table_headings("Row", "Row ID", "Method / change", "Study row", self._graph_field_label(y_field))
        self._clear_graph_rows()
        for row in rows:
            metadata = row.get("metadata", {})
            detail = row.get("method", "")
            if isinstance(metadata, dict) and metadata.get("changed_key"):
                key = str(metadata["changed_key"])
                detail = f"{self.graph_variable_labels.get(key, key)}: {metadata.get('bound', '')}"
            value = row.get("parameter_values", {}).get(y_field, "")
            self.graph_rows_tree.insert("", "end", values=(
                row.get("index", ""), row.get("row_id", ""), detail,
                row.get("index", ""), self._graph_format_number(value),
            ))

    def _refresh_graph_saved_results(self, _event: object | None = None) -> None:
        """Load the selected existing history file and refresh its graph."""
        try:
            specs = self._graph_current_variable_specs()
            self.graph_variable_labels = {spec.key: spec.label for spec in specs}
        except (TypeError, ValueError):
            self.graph_variable_labels = {
                spec.key: spec.label for spec in self.config_model.design_variables
            }
        self.graph_saved_records, self.graph_saved_fields, self.graph_saved_diagnostics = (
            self._read_graph_history())
        self.graph_history_note_var.set(self.graph_saved_diagnostics)
        if not self.graph_saved_fields:
            self.graph_plot.title = f"Saved results: {self.graph_history_file_var.get()}"
            self.graph_plot.x_label = "Numeric field"
            self.graph_plot.y_label = "Numeric value"
            self.graph_x_combo.configure(state="disabled", values=())
            self.graph_y_combo.configure(state="disabled", values=())
            self.graph_x_var.set("")
            self.graph_y_var.set("")
            self.graph_plot.set_series([])
            self._clear_graph_rows()
            self.graph_plot_status_var.set(self.graph_saved_diagnostics or "No usable numeric history data.")
            return
        fields = self.graph_saved_fields
        preferred_x = "evaluation" if "evaluation" in fields else fields[0]
        preferred_y = ("cp" if "cp" in fields and preferred_x != "cp" else
                       next((field for field in fields if field != preferred_x), fields[0]))
        current_x = self._graph_selected_axis("x")
        current_y = self._graph_selected_axis("y")
        keep_x = current_x in fields
        if not keep_x:
            self.graph_plot_mode_var.set(
                "Line" if preferred_x in _ORDERED_HISTORY_FIELDS else "Scatter")
        self._set_graph_axis_choices(
            fields, fields,
            preferred_x=current_x if keep_x else preferred_x,
            preferred_y=current_y if current_y in fields else preferred_y,
        )
        self.graph_x_combo.configure(state="readonly")
        self.graph_y_combo.configure(state="readonly")
        self._plot_graph_saved_results()

    def _read_graph_history(self) -> tuple[list[dict[str, object]], list[str], str]:
        """Read one standard ProjectStore history without changing its contents."""
        if self.store is None:
            self.graph_saved_source_path = None
            return [], [], "Open or save a project to read its history files."
        filename = self.graph_history_file_var.get()
        path = self.store.root / filename
        self.graph_saved_source_path = path
        return read_saved_history(path)

    def _plot_graph_saved_results(self) -> None:
        x_field = self._graph_selected_axis("x")
        y_field = self._graph_selected_axis("y")
        if x_field is None or y_field is None:
            self.graph_plot.set_series([])
            self.graph_plot_status_var.set(self.graph_saved_diagnostics or "Select numeric fields to plot.")
            self._clear_graph_rows()
            return

        status_filter = self.graph_status_filter_var.get()
        filtered = [record for record in self.graph_saved_records
                    if status_filter == "All statuses" or
                    (status_filter == "Completed" and record["status"].lower() == "completed") or
                    (status_filter == "Failed" and record["status"].lower() == "failed")]
        status_excluded = len(self.graph_saved_records) - len(filtered)
        points: list[tuple[int, float, float, dict[str, object]]] = []
        missing_axis_rows = 0
        for record in filtered:
            numeric = record["numeric"]
            x_value = numeric.get(x_field)
            y_value = numeric.get(y_field)
            if x_value is None or y_value is None:
                missing_axis_rows += 1
                continue
            points.append((int(record["order"]), float(x_value), float(y_value), record))
        if x_field.startswith(("genome.", "parameters.", "applied_geometry.")):
            points.sort(key=lambda point: (point[1], point[0]))

        x_values = [point[1] for point in points]
        y_values = [point[2] for point in points]
        self.graph_plot.title = f"Saved results: {self.graph_history_file_var.get()}"
        self.graph_plot.x_label = self._graph_field_label(x_field)
        self.graph_plot.y_label = self._graph_field_label(y_field)
        self.graph_plot.scatter = self.graph_plot_mode_var.get() == "Scatter"
        self.graph_plot.markers = True
        self.graph_plot.set_series([("Saved results", y_values)], x_values=x_values if x_values else None)
        self._set_graph_table_headings(
            "Row", "Evaluation", "Status", self._graph_field_label(x_field), self._graph_field_label(y_field))
        self._clear_graph_rows()
        for index, (_order, x_value, y_value, record) in enumerate(points, start=1):
            self.graph_rows_tree.insert("", "end", values=(
                index, record["evaluation"], record["status"],
                self._graph_format_number(x_value), self._graph_format_number(y_value),
            ))
        plotted = len(points)
        suffix = (f" Skipped {missing_axis_rows} row(s) with a missing selected value."
                  if missing_axis_rows else "")
        source_path = self.graph_saved_source_path
        source_name = str(source_path) if source_path else self.graph_history_file_var.get()
        self.graph_plot_status_var.set(
            f"{source_name} — status filter: {status_filter} "
            f"({status_excluded} row(s) filtered out); plotted {plotted} of "
            f"{len(filtered)} matching row(s). {self.graph_saved_diagnostics}{suffix}")

    def _set_graph_table_headings(self, *headings: str) -> None:
        for name, heading in zip(("order", "record", "detail", "x_value", "y_value"), headings):
            self.graph_rows_tree.heading(name, text=heading)

    def _clear_graph_rows(self) -> None:
        for item in self.graph_rows_tree.get_children():
            self.graph_rows_tree.delete(item)

    @staticmethod
    def _graph_format_number(value: object) -> str:
        number = finite_number(value)
        return f"{number:.7g}" if number is not None else "—"
