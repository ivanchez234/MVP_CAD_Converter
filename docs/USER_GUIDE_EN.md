# User Guide

This guide describes what CADGeometryConverter can export from FreeCAD, which solid shapes and boolean operations are recognized, and how to run the generated Geant4 project.

## 1. Installation

1. Copy the `CADGeometryConverter` folder into the FreeCAD `Mod` directory (create the `Mod` folder if it does not exist).
   Open the Python console in FreeCAD: **View -> Panels -> Python console**. Then run:

   ```python
   print(App.getUserAppDataDir() + "Mod")
   ```

2. Restart FreeCAD and select the **CADGeometryConverter** workbench.
3. Click **Build recognizer** -> **Build** (OpenCASCADE dependencies are fetched via Conan).

**Conan / CMake paths**
- Auto-detect: if `conan` and `cmake` are available in your `PATH` when FreeCAD starts, the Build dialog pre-fills them automatically.
- Manual: open **Build recognizer**, paste full paths into the `Conan` / `CMake` fields (or use **Browse...**). The selected paths are saved.

How to find paths manually:

```bash
# Linux / macOS
which conan
which cmake
# example:
# /home/user/.local/bin/conan
# /usr/bin/cmake
```

```powershell
# Windows (PowerShell)
where.exe conan
where.exe cmake
# example:
# C:\Users\user\AppData\Local\Programs\Python\Python311\Scripts\conan.exe
# C:\Program Files\CMake\bin\cmake.exe
```

If auto-detect does not work, paste the full executable path into the dialog (e.g. `C:\Program Files\CMake\bin\cmake.exe`).

---

## 2. Workflow

```text
FreeCAD model
  -> select bodies/groups
  -> assign materials / detector / source / grid (optional)
  -> Export geometry
      -> exchange/ + geant4_scene.json (jinr-mc-scene v0.1)
  -> recognizer (OpenCASCADE / optional GEOUNED)
      -> normalized geant4_scene.json
  -> mcscene generator
      -> geant4/ (C++17/CMake project)
  -> build + check_geometry + scene_app
```

**Export output:**
- `exchange/` — intermediate BREP/scene data used by the recognizer.
- `geant4_scene.json` — normalized scene description (`format: jinr-mc-scene`, `format_version: 0.1`).
- `geant4/` — generated C++/CMake Geant4 project.

Scene contract units are fixed: `mm`, `deg`, `g/cm3`.

---

## 3. Supported bodies

The converter works with solid bodies selected in FreeCAD. The recognizer tries to represent each body as an analytic primitive or as a boolean tree of analytic primitives. If a shape cannot be represented analytically, it may be exported as a tessellated mesh (depending on backend; see §4).

### 2.1 Analytic primitives

| Shape (`type`) | Parameters | Notes |
|---|---|---|
| `box` | `size: [x, y, z]` | Full sizes in mm. Centered in local primitive coordinates. |
| `cylinder` | `radius`, `height`, optional `inner_radius` | Axis along local Z, centered. `inner_radius > 0` creates a tube. |
| `cone` | `radius_bottom`, `radius_top`, `height`, optional `inner_radius_bottom`, `inner_radius_top` | Truncated cone/frustum along local Z, centered. Bottom at `-height/2`, top at `+height/2`. Inner radii create a conical tube. |
| `sphere` | `radius`, optional `inner_radius` | Centered at local origin. `inner_radius > 0` creates a spherical shell. |
| `torus` | `major_radius`, `minor_radius` | Main axis is local Z. |

Recognition is geometric: the C++ recognizer compares candidate OCCT primitives against the original shape (volume/area difference tolerances). The body placement in the scene is stored as `transform` (`translation` + `rotation`).

### 2.2 Not recognized as an analytic primitive

- Partial primitives (e.g. cylinder/cone/sphere/torus sectors with angle < 360°) — not supported by schema v0.1.
- Freeform/spline surfaces and shapes that do not match supported primitives.
- Shapes whose primitive fit fails geometric tolerance checks.

---

## 4. Boolean operations

Boolean solids are supported as a tree of operations over primitives/boolean nodes.

| Input operation | JSON op | Meaning |
|---|---|---|
| Union / Fuse | `union` | Combine volumes. |
| Difference / Cut | `subtract` | `left` minus `right` (base minus tool). |
| Intersection / Common | `intersect` | Common volume. |

Notes:
- In JSON, `subtract` means `left - right` (same semantics as FreeCAD Part Cut: Base - Tool).
- Operands can be primitives or nested `boolean` shapes.
- `Part::MultiFuse` / `Part::MultiCommon` should be decomposed into a binary boolean tree.
- A boolean node may carry a `transform` for the operand in the body's local context (see schema).

---

## 5. Mesh fallback

The scene schema supports mesh shapes:

```json
{
  "type": "mesh",
  "uri": "meshes/part.stl",
  "encoding": "stl-binary",
  "sha256": "...",
  "n_facets": 1234,
  "fallback_reason": "PRIMITIVE_FIT_FAILED"
}
```

Allowed fallback reasons:
- `SPLINE_SURFACE` — freeform/spline surface cannot be represented analytically.
- `PRIMITIVE_FIT_FAILED` — no supported primitive matches.
- `BOOLEAN_TOO_COMPLEX` — boolean shape is too complex to decompose safely.
- `USER_FORCED` — user explicitly requested mesh.

Important backend note:
- The **C++ OpenCASCADE recognizer** recognizes analytic primitives/boolean trees; when a primitive cannot be recognized it raises an error (mesh export is disabled in this path).
- The **GEOUNED Python backend** is used for tessellation/fallback workflows (see `recognizer/GEOUNED.md`).

---

## 6. Materials

Materials are assigned in FreeCAD before export.

Supported options:
- NIST Geant4 material by name (e.g. `G4_AIR`, `G4_WATER`, `G4_CONCRETE`).
- Custom material with `density` (`g/cm3`), `state` (`solid`/`liquid`/`gas`), and composition (`mass` or `atom` fractions, sum = 1).
- Optional metadata: name, ID, provenance.

Rules:
- Every body references a material ID.
- Custom materials require density and composition.
- Composition fractions must be positive and sum to 1.
- Gas temperature can be provided via the `JINR_gas.temperature_K` extension.

Details: [GEANT4_METADATA.md](../GEANT4_METADATA.md).

---

## 7. Source, detectors, scoring grid

These are optional scene settings exported into JSON and then generated into Geant4 macros/code.

### Particle source
- Configured via the **Scene and source** dialog.
- Stored as Geant4 macro commands (`JINR_source_macro.commands`, typically `/gps/...`).
- If no source is defined, generation still works, but simulation requires a macro/source configuration.

### Detectors
- Assigned via **Assign detector**.
- Quantities: `energy_deposit`, `dose`, `spectrum`, `effective_dose`.
- Particle filter: `all`, `gamma`, `neutron`, `e-`, `e+`, `proton`, `alpha` (or a concrete Geant4 particle name).
- `spectrum` requires histogram settings (`min_MeV`, `max_MeV`, `bins`, `scale=log|linear`).
- `effective_dose` requires conversion metadata (`ICRP-116`, geometry such as `AP/PA/ISO/...`).

### Scoring grid
- Configured via **Grid**.
- Stored as `JINR_scoring.grids` extension: name, region (`center`, `size`), `step_mm [x,y,z]`, quantities/particles/spectrum.
- The grid is independent from body-attached detectors.

Details: [GEANT4_METADATA.md](../GEANT4_METADATA.md), [SCORING_GRID.md](../recognizer/standard/SCORING_GRID.md).

---

## 8. Validation and run

Before simulation:

```bash
# validate scene contract (generator env)
mcscene validate --strict geant4_scene.json
mcscene check geant4_scene.json --plan

# build generated project
cmake -S geant4 -B geant4/build -DCMAKE_BUILD_TYPE=Release
cmake --build geant4/build --parallel 2

# geometry sanity check (must pass before run)
./geant4/build/check_geometry

# run
cd geant4/build
./scene_app            # interactive
./scene_app run.mac    # batch
```

If CMake cannot find Geant4, pass `-DGeant4_DIR=/path/to/install/lib/cmake/Geant4`.

---

## 9. Limitations and common issues

- The C++ recognizer is guaranteed to recognize only supported analytic primitives and boolean trees.
- Freeform/spline bodies may require the GEOUNED tessellation path; otherwise recognition can fail.
- Partial primitives (angle < 360°) are not part of the v0.1 primitive contract.
- `check_geometry` errors (overlaps/invalid placements) must be fixed before simulation.
- Overlaps between sibling bodies are treated as errors by the validator.
- The bundled effective-dose coefficient table is demo-only and must be replaced with certified coefficients for real physics calculations.
- Units are fixed to `mm/deg/g/cm3`.

Common issues:
- Body not recognized — simplify geometry to supported primitives/boolean operations or use the GEOUNED path.
- Material validation error — check density, composition, and that fractions sum to 1.
- Boolean/geometry error — ensure bodies are valid solids with positive volume.
- CMake cannot find Geant4 — set `Geant4_DIR`.

---

## 10. Related docs

- [Project README](../README.md)
- [Recognizer README](../recognizer/README.md)
- [Generator README](../generator/README.md)
- [Materials / detectors / source metadata](../GEANT4_METADATA.md)
- [Scene format details](../recognizer/docs/scene-format.md)
- [GEOUNED notes](../recognizer/GEOUNED.md)
- [Scoring grid](../recognizer/standard/SCORING_GRID.md)
- [Scene contract (schema + notes)](../generator/contracts/scene/v0.1/��������.md)
