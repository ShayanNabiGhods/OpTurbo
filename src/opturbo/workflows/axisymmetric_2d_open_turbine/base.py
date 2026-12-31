"""Shared setup for the two open-turbine candidate workflows."""

from pathlib import Path
from typing import Callable

from ...models import ProjectConfig
from .geometry.parameters import OpenTurbineParameters
from .geometry.validation import validate_parameters


class OpenTurbineWorkflowBase:
    """Common process context and geometry checks for open-turbine runners."""

    def __init__(self, application_root: Path, emit: Callable[[str], None] = print,
                 cancel: Callable[[], bool] | None = None):
        self.root = Path(application_root)
        self.emit = emit
        self.cancel = cancel

    @staticmethod
    def _geometry_parameters(config: ProjectConfig) -> OpenTurbineParameters:
        """Read and validate the shared domain, hub, and rotor geometry."""
        parameters = OpenTurbineParameters(**{
            name: getattr(config.geometry, name)
            for name in OpenTurbineParameters.__dataclass_fields__
        })
        validate_parameters(parameters)
        return parameters

    @staticmethod
    def _require_empty_candidate(candidate_dir: Path) -> None:
        """Prevent a workflow from overwriting existing candidate results."""
        if candidate_dir.exists() and any(candidate_dir.iterdir()):
            raise FileExistsError(f"Refusing to overwrite candidate results: {candidate_dir}")
