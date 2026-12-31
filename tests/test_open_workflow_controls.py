"""Workflow-specific tab and source-initialization controls."""

import unittest
from pathlib import Path

from opturbo.gui.optimization_controls import OptimizationControlsMixin
from opturbo.gui.project_view import ProjectViewMixin
from opturbo.models import ToolPaths
from opturbo.paths import APPLICATION_ROOT
from opturbo.workflows import get_workflow


class _Value:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class _Control:
    def __init__(self):
        self.visible = True

    def grid_remove(self):
        self.visible = False

    def grid(self):
        self.visible = True


class _Notebook:
    def __init__(self):
        self.calls = []

    def tab(self, tab, **options):
        self.calls.append((tab, options))


class OpenWorkflowControlTests(unittest.TestCase):
    """Open workflow hides duct-only controls and restores them when switched."""

    def _app(self, workflow_id):
        source = _Value("previous_candidate")
        design = object()
        initialization = _Control()
        weight = _Control()
        class FakeApp(OptimizationControlsMixin):
            """Minimal app shell with the workflow controls under test."""

        app = FakeApp()
        app.workflow_id_var = _Value(workflow_id)
        app.notebook = _Notebook()
        app.design_tab = design
        app.optimization_tab = object()
        app.setting_controls = {
            ("cfd", "source_initialization"): [initialization],
            ("cfd", "previous_source_weight"): [weight],
        }
        app.field_vars = {("cfd", "source_initialization"): source}
        app._refresh_source_weight_control = lambda: None
        return app, source, design, initialization, weight

    def test_open_workflow_hides_design_and_forces_conservative_initialization(self):
        app, source, design, initialization, weight = self._app("axisymmetric_2d_open_turbine")

        OptimizationControlsMixin._apply_workflow_mode(app)

        self.assertIn((design, {"state": "hidden"}), app.notebook.calls)
        self.assertEqual(source.get(), "conservative")
        self.assertFalse(initialization.visible)
        self.assertFalse(weight.visible)

    def test_switching_back_restores_design_and_source_initialization(self):
        app, source, design, initialization, weight = self._app("axisymmetric_2d_open_turbine")
        OptimizationControlsMixin._apply_workflow_mode(app)
        app.workflow_id_var.set("axisymmetric_2d")

        OptimizationControlsMixin._apply_workflow_mode(app)

        self.assertIn((design, {"state": "normal"}), app.notebook.calls)
        self.assertEqual(source.get(), "previous_candidate")
        self.assertTrue(initialization.visible)
        self.assertTrue(weight.visible)


class WorkflowToolPathTests(unittest.TestCase):
    """Keep complete Project-tab tool rows aligned with each workflow."""

    def test_ansys_paths_are_shared_by_both_ansys_workflows(self):
        ansys_tools = {"freecad", "spaceclaim", "workbench", "fluent"}
        for workflow_id in ("axisymmetric_2d", "axisymmetric_2d_open_turbine"):
            with self.subTest(workflow_id=workflow_id):
                fields = set(get_workflow(workflow_id, Path(APPLICATION_ROOT)).tool_path_fields)
                self.assertTrue(ansys_tools.issubset(fields))
        ducted = set(get_workflow("axisymmetric_2d", Path(APPLICATION_ROOT)).tool_path_fields)
        open_turbine = set(get_workflow(
            "axisymmetric_2d_open_turbine", Path(APPLICATION_ROOT)).tool_path_fields)
        self.assertIn("handoff_dir", ducted)
        self.assertNotIn("handoff_dir", open_turbine)

    def test_openfoam_refresh_destroys_old_rows_and_builds_only_wsl_tools(self):
        class _Form:
            def __init__(self):
                self.children = [self._Child(), self._Child()]

            class _Child:
                destroyed = False

                def destroy(self):
                    self.destroyed = True

            def winfo_children(self):
                return self.children

        app = ProjectViewMixin()
        app.workflow_id_var = _Value("axisymmetric_2d_open_turbine_openfoam")
        app.tool_paths_form = _Form()
        app.setting_controls = {
            ("tools", name): [object()] for name in ToolPaths.__dataclass_fields__
        }
        app.created_fields = None

        def add_form(_parent, _section, _cls, **kwargs):
            app.created_fields = kwargs["include"]

        app._add_dataclass_form = add_form
        ProjectViewMixin._refresh_tool_path_form(app)

        openfoam_fields = {
            "freecad", "wsl_executable", "wsl_distribution", "openfoam_bashrc",
            "wsl_mount_root", "wsl_work_root",
        }
        self.assertEqual(app.created_fields, openfoam_fields)
        self.assertTrue(all(child.destroyed for child in app.tool_paths_form.children))
        self.assertEqual(set(app.setting_controls), set())

        previous_children = app.tool_paths_form.children
        app.workflow_id_var.set("axisymmetric_2d_open_turbine")
        ProjectViewMixin._refresh_tool_path_form(app)

        self.assertEqual(app.created_fields, {"freecad", "spaceclaim", "workbench", "fluent"})
        self.assertTrue(all(child.destroyed for child in previous_children))


if __name__ == "__main__":
    unittest.main()
