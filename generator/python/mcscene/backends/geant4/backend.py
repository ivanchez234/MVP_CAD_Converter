"""Цель geant4: CMake-проект Geant4 с геометрией сцены, стендом проверки и окном с моделью.

Здесь только то, что отличает Geant4 от других целей:
  - какие фигуры он умеет (capabilities.py);
  - как из сцены получаются данные для шаблонов (Geant4Planner в plan.py -> G4Plan);
  - что видят шаблоны (context) — в том числе цвета для vis.mac;
  - где лежит пакет шаблонов (templates/) и фильтры записи (filters.py);
  - report.json и копия g4scene.
Порядок шагов (план -> шаблоны -> запись) — общий, в Backend.generate (base.py).

C++ здесь нет: весь текст файлов — в templates/, правила записи значений — в filters.py.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ...diagnostics import Diagnostic
from ...paths import G4SCENE_SRC
from ..base import Backend, PlanResult
from .capabilities import SHAPES
from .filters import FILTERS
from .plan import G4Plan, Geant4Planner

TEMPLATES = Path(__file__).resolve().parent / "templates"
REPORT = "report.json"        # пишется json.dumps, а не шаблоном (правило 5 решения 001)
GRIDS_JSON = "app/grids.json"  # параметры сеток для grids.py — тоже json.dumps

# Цвета тел по материалам (r, g, b): различимые и стабильные от запуска к запуску.
PALETTE = [(0.12, 0.47, 0.71), (1.0, 0.5, 0.05), (0.17, 0.63, 0.17), (0.84, 0.15, 0.16),
           (0.58, 0.4, 0.74), (0.55, 0.34, 0.29), (0.89, 0.47, 0.76), (0.5, 0.5, 0.5),
           (0.74, 0.74, 0.13), (0.09, 0.75, 0.81)]
PARENT_OPACITY = 0.3     # тела, внутри которых есть другие тела, — полупрозрачные


@dataclass(frozen=True)
class VisColour:
    """Строка /vis/geometry/set/colour в vis.mac."""
    volume: str
    material_id: str
    material_name: str
    first_of_material: bool  # перед первым телом материала печатается строка-подпись
    rgb: tuple[float, float, float]
    alpha: float


@dataclass(frozen=True)
class ExampleDetector:
    """Пример чувствительного объёма в user/DetectorConstruction.hh (задача Д, шаг 1)."""
    volume: str          # имя объёма в Geant4: LV("M")
    name: str            # имя детектора в G4SDManager: dose_M
    title: str           # подпись тела: Тело "M" — «…»; материал: …


class Geant4Backend(Backend):
    name = "geant4"
    description = "CMake-проект Geant4: геометрия сцены, стенд check_geometry, окно scene_app"
    capabilities = SHAPES
    templates_dir = TEMPLATES
    filters = FILTERS

    def plan(self, scene, source: Path, unsafe: bool = False) -> PlanResult:
        return Geant4Planner(scene, source, unsafe=unsafe).build()

    def context(self, plan: G4Plan) -> dict[str, Any]:
        """Всё, что видят шаблоны. Считается здесь, в шаблонах — только печать."""
        return {
            "plan": plan,
            "world": plan.world,
            "materials": plan.materials,
            "custom_materials": [m for m in plan.materials if m.custom],
            "bodies": plan.bodies,
            # какие заголовки фигур подключить; мир — G4Box, поэтому "box" нужен всегда
            "solid_kinds": sorted({b.solid.kind for b in plan.bodies}
                                  | {st.solid.kind for b in plan.bodies for st in b.steps} | {"box"}),
            "colours": self.vis_colours(plan),
            "example_detector": self.example_detector(plan),
            "detectors": plan.detectors,
            "grids": plan.grids,
            # есть ли спектры по отдельным частицам — из них effective_dose.py считает эффективную дозу
            "spectra_by_particle": any(c.quantity == "spectrum" and c.particle != "all"
                                       for d in plan.detectors for c in d.counters)
                                   or any(q.quantity == "spectrum" and q.particle != "all"
                                          for g in plan.grids for q in g.quantities),
            "source_commands": plan.source_commands,
            "has_beam_on": any(c.split()[:1] == ["/run/beamOn"] for c in plan.source_commands),
        }

    def extra_files(self, plan: G4Plan, diagnostics: list[Diagnostic]) -> dict[str, str]:
        return {REPORT: self.report(plan, diagnostics), GRIDS_JSON: self.grids_json(plan)}

    def resources(self) -> dict[str, Path]:
        return {"g4scene": G4SCENE_SRC}

    def next_steps(self, out_dir: str) -> list[str]:
        return ["source $HOME/geant4/install/bin/geant4.sh      # или g4env",
                "cmake -S %s -B %s/build" % (out_dir, out_dir),
                "cmake --build %s/build -j$(nproc)" % out_dir,
                "%s/build/check_geometry                 # стенд проверки" % out_dir,
                "cd %s/build && ./scene_app             # окно Geant4 с моделью" % out_dir]

    # --- помощники цели ------------------------------------------------------------
    @staticmethod
    def example_detector(plan: G4Plan) -> ExampleDetector:
        """Для примера детектора — первое тело без детей (внутри него ничего не лежит)."""
        mothers = {b.mother for b in plan.bodies}
        b = next(b for b in plan.bodies if b.volume not in mothers)
        return ExampleDetector(volume=b.volume, name="dose_" + b.volume, title=b.title)

    @staticmethod
    def vis_colours(plan: G4Plan) -> list[VisColour]:
        """Цвет по материалу (по порядку появления), родители — полупрозрачные."""
        names = {m.id: m.comment for m in plan.materials}
        parents = {b.mother for b in plan.bodies}
        colour: dict[str, tuple[float, float, float]] = {}
        out = []
        for b in plan.bodies:
            first = b.material_id not in colour
            if first:
                colour[b.material_id] = PALETTE[len(colour) % len(PALETTE)]
            out.append(VisColour(b.volume, b.material_id, names.get(b.material_id, ""), first,
                                 colour[b.material_id], PARENT_OPACITY if b.volume in parents else 1))
        return out

    @staticmethod
    def grids_json(plan: G4Plan) -> str:
        """app/grids.json: что знает grids.py о сетках — размеры, порядок ячеек, величины и единицы."""
        grids = []
        for g in plan.grids:
            qs = []
            for q in g.quantities:
                item = {"primitive": q.primitive, "quantity": q.quantity, "particle": q.particle, "unit": q.unit}
                if q.bin is not None:
                    item.update(bin=q.bin, e_low_MeV=q.e_low, e_high_MeV=q.e_high)
                if q.geometry is not None:
                    item.update(standard="ICRP-116", geometry=q.geometry)
                qs.append(item)
            grids.append({"name": g.name, "raw_file": "%s.raw.csv" % g.name, "center_mm": list(g.center),
                          "step_mm": list(g.step), "n": list(g.n), "half_mm": list(g.half), "quantities": qs})
        doc = {"generator": "mcscene %s" % plan.generator_version, "scene": plan.input_name,
               "order": "x*ny*nz + y*nz + z", "grids": grids}
        return json.dumps(doc, ensure_ascii=False, indent=1) + "\n"

    @staticmethod
    def report(plan: G4Plan, diagnostics: list[Diagnostic]) -> str:
        """report.json: что сгенерировано, из чего и с какими сообщениями."""
        report = {
            "generator": {"name": "mcscene", "version": plan.generator_version},
            "target": "geant4",
            "namespace": plan.namespace,
            "flags": {"unsafe_skip_checks": plan.unsafe},
            "input": {"file": plan.input_name, "sha256": plan.input_sha256,
                      "format_version": plan.format_version},
            "world": {"material": plan.world.material, "half_size_mm": list(plan.world.half_size),
                      "margin_percent": plan.world.margin_percent},
            "materials": [{"id": m.id, "geant4": m.g4_name} for m in plan.materials],
            **({"detectors": [{"name": d.name, "body": d.body_id, "volume": d.volume,
                               "counters": [c.primitive for c in d.counters],
                               **({"spectrum": {"min_MeV": d.spectrum.min_MeV, "max_MeV": d.spectrum.max_MeV,
                                                "bins": d.spectrum.bins, "scale": d.spectrum.scale}}
                                  if d.spectrum else {})}
                              for d in plan.detectors]} if plan.detectors else {}),
            **({"source_commands": len(plan.source_commands)} if plan.source_commands else {}),
            **({"grids": [{"name": g.name, "n": list(g.n), "step_mm": list(g.step), "center_mm": list(g.center),
                           "quantities": len(g.quantities)} for g in plan.grids]} if plan.grids else {}),
            "bodies": [{"id": b.id, "volume": b.volume, "mother": b.mother, "material": b.material_id,
                        "cad_volume_mm3": b.cad_volume, "probes": len(b.probes),
                        **({"voids": len(b.voids)} if b.voids else {})} for b in plan.bodies],
            "diagnostics": [{k: v for k, v in asdict(d).items() if v is not None} for d in diagnostics],
        }
        return json.dumps(report, ensure_ascii=False, indent=2) + "\n"
