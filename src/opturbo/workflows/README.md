# Workflow implementations

Each child package is a selectable engineering workflow. A workflow chooses
its geometry worker, CAD/meshing/solver adapters, and resource root. This keeps
workflow-specific assumptions out of the shared GUI, domain models, and
process helpers.

```text
workflows/
├── selection.py                         # Workflow protocol, registry and ID lookup
├── axisymmetric_2d/                    # Ducted FreeCAD + SpaceClaim + ANSYS + Fluent
├── axisymmetric_2d_open_turbine/       # Open FreeCAD + SpaceClaim + ANSYS + Fluent
│   └── base.py                          # Shared open-turbine runner setup and geometry checks
└── axisymmetric_2d_open_turbine_openfoam/ # Open FreeCAD + WSL OpenFOAM
    ├── case.py                          # OpenFOAM dictionary and mesh-zone writers
    ├── runner.py                        # Candidate stages and WSL orchestration
    └── README.md                        # Local setup and result layout
```

The `workflow_id` stored in a project is resolved explicitly by
`selection.py`; this is intentionally a small registry rather than dynamic
plugin discovery. The `Workflow` protocol documents the interface a workflow
must provide. Current workflow settings remain in the shared project model;
future workflow-only settings can be stored under
`ProjectConfig.workflow_settings[workflow_id]`. Bundle new workflow assets in
`resources/workflows/<workflow_id>/` and have that workflow select the folder.
Each workflow declares its required `tool_path_fields`. The Project tab uses
that declaration to build complete tool rows, including descriptions and browse
controls, only for tools used by the selected workflow.

`axisymmetric_2d_open_turbine/` runs open-turbine geometry, CAD, meshing, and
Fluent/BEM performance evaluation. It uses its own SpaceClaim script and
baseline case, shares the existing actuator-disk UDF and BEM tables, and stores
all four stages under each selected-project candidate without writing run
folders under `C:\OpTurbo\Temp Files`. Its Run panel has no genetic optimization
controls; mesh study remains available.

`axisymmetric_2d_open_turbine_openfoam/` starts from the same duct-free FreeCAD
geometry and workflow-local BEM tables, then builds a wedge mesh and runs
OpenFOAM inside the configured WSL distribution. It is a separate run-only
workflow so the existing Fluent-based open-turbine workflow keeps its original
stages and project files. The OpenFOAM Foundation 14 case writer and candidate
runner are described in that workflow's README.

The ducted and open-turbine ANSYS workflows both expose FreeCAD, SpaceClaim,
Workbench, and Fluent paths. Only the ducted workflow exposes its protected
SpaceClaim handoff folder. The OpenFOAM workflow exposes FreeCAD and its
WSL/OpenFOAM settings instead.
