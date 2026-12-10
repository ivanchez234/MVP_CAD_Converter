"""План генерации для Geant4: Geant4Planner превращает сцену в G4Plan.

Шаблоны не видят ни сырой JSON, ни Scene IR: им передаётся готовый G4Plan, где всё
уже посчитано — порядок тел, имена, матрицы, половины размеров, материалы, размер мира,
пробные точки. C++ здесь нет: как это записать, решают шаблоны в templates/
(решение 001). Тогда шаблоны не ломаются, когда меняется схема.

Пробные точки — главная автоматическая проверка поворотов. Точки каждого тела в его
локальной системе считает общий проход ProbePass (passes/probes.py; у тела с детьми —
только там, где детей нет). Здесь они переводятся в мировые координаты через всю цепочку
родителей, и стенд в Geant4 проверяет, что в этой точке находится именно это тело с этим
материалом. Если перепутана ось или матрица, у несимметричной коробки угловые точки
окажутся снаружи.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
from dataclasses import dataclass, replace
from pathlib import Path

from ... import __version__
from ...diagnostics import Diagnostics
from ...geometry import IDENTITY, Mat3, Rigid, Rotation, Vec3
from ...model.extensions import DEFAULT_CONVERSION
from ...passes import MaterialPass, MaterialPlan, ProbePass, WorldPass, WorldPlan
from ..base import PlanResult, check_shapes
from .capabilities import SHAPES
from .filters import axes, bins_word, comment, num
from .naming import WORLD, BodyNames, Geant4Naming
from .solids import SOLIDS, SolidData


@dataclass(frozen=True)
class Probe:
    point: Vec3          # мировые координаты, мм
    volume: str          # какой физический объём должен там найтись
    material: str        # имя G4Material, которое должно там найтись


@dataclass(frozen=True)
class Part:
    element: str         # символ элемента: Fe
    fraction: float      # доля, как в JSON
    expected: float      # она же, нормированная на сумму 1 — её проверяет стенд


@dataclass(frozen=True)
class MaterialEntry:
    id: str              # id из JSON — ключ в реестре материалов
    g4_name: str         # имя G4Material (для NIST — G4_Fe, для своего — id)
    nist: str | None     # имя в базе NIST Geant4: G4_Fe; None — свой состав
    comment: str         # Железо
    # --- только у своего состава (g4scene::Custom) ---
    density: float | None = None     # г/см3
    state: str = "kStateUndefined"   # kStateSolid / kStateLiquid / kStateGas
    by_atoms: bool = False           # доли по числу атомов (иначе по массе)
    parts: tuple[Part, ...] = ()
    rows: tuple[str, ...] = ()       # состав для C++ по несколько элементов в строке
    note: str = ""                   # подпись: «свой состав: 1.8 г/см3, твёрдое, доли по массе»
    temperature: float | None = None  # К (JINR_gas); None — по умолчанию Geant4

    @property
    def temperature_k(self) -> float:
        """Температура, которую должен показать Geant4 (для стенда): заданная или комнатная."""
        return NTP_TEMPERATURE_K if self.temperature is None else self.temperature

    @property
    def custom(self) -> bool:
        return self.nist is None

    @property
    def basis(self) -> str:
        return "kAtomFractions" if self.by_atoms else "kMassFractions"


@dataclass(frozen=True)
class Counter:
    """Один счётчик детектора: величина для одной частицы."""
    quantity: str        # energy_deposit / dose / spectrum
    particle: str        # all / gamma / neutron ...
    primitive: str       # имя счётчика в Geant4: edep_all, dose_gamma, spectrum_neutron
    unit: str            # в чём пишется в detectors.csv: MeV, Gy, 1/cm2


@dataclass(frozen=True)
class DetectorPlan:
    """Тело-детектор (extensions.JINR_detector) для таблицы счётчиков."""
    name: str            # имя G4MultiFunctionalDetector; коллекции — «name/primitive»
    body_id: str
    volume: str          # логический объём, к которому подключается детектор
    counters: tuple[Counter, ...]
    spectrum: object = None          # model.Spectrum или None
    title: str = ""                  # подпись в коде: «Детектор R50 — тело Sphere»
    geometry: str | None = None      # геометрия облучения для эффективной дозы: AP … WORST

    @property
    def summary(self) -> str:
        """Что считает: «доза, спектр (60 бинов 1e-09…1000 МэВ, log); частицы: gamma, neutron»."""
        quantities, particles = [], []
        for c in self.counters:
            if c.quantity not in quantities:
                quantities.append(c.quantity)
            if c.particle not in particles:
                particles.append(c.particle)
        words = [QUANTITY_WORDS[q] for q in quantities]
        if self.spectrum is not None:
            s = self.spectrum
            words[quantities.index("spectrum")] += " (%s %s…%s МэВ, %s)" % (
                bins_word(s.bins), num(s.min_MeV), num(s.max_MeV), s.scale)
        if self.geometry is not None:
            words[quantities.index("effective_dose")] += " (ICRP-116, %s)" % self.geometry
        who = "все частицы" if particles == ["all"] else "частицы: " + ", ".join(particles)
        return "%s; %s" % (", ".join(words), who)


@dataclass(frozen=True)
class GridQuantity:
    """Одна величина сетки в Geant4 (/score/quantity/…); у спектра — по величине на каждый бин."""
    primitive: str               # имя величины в Geant4 и в файлах: dose_all, spectrum_gamma_03
    quantity: str                # energy_deposit / dose / spectrum
    particle: str                # all / gamma / neutron ...
    unit: str                    # в чём записано: MeV, Gy, 1/cm2
    bin: int | None = None       # номер бина спектра
    e_low: float | None = None   # МэВ, границы бина
    e_high: float | None = None
    geometry: str | None = None  # эффективная доза: геометрия облучения AP … WORST


@dataclass(frozen=True)
class GridPlan:
    """Сетка детекторов (extensions.JINR_scoring): встроенная сетка Geant4, команды — в run.mac."""
    name: str
    center: Vec3                 # мм, центр сетки в мире
    step: Vec3                   # мм, шаг ячейки — ровно как в scene.json
    n: tuple[int, int, int]      # ячеек по x, y, z: целое число шагов, покрывает область
    quantities: tuple[GridQuantity, ...]
    whole_world: bool            # область не задана — сетка покрывает весь мир
    spectrum: object = None      # model.Spectrum или None

    @property
    def half(self) -> Vec3:
        """Половины размеров сетки, мм (так их ждёт /score/mesh/boxSize)."""
        return _clean(self.n[i] * self.step[i] / 2 for i in range(3))

    @property
    def cells(self) -> int:
        return self.n[0] * self.n[1] * self.n[2]

    @property
    def summary(self) -> str:
        """«7 × 5 × 5 = 175 ячеек по 120 × 100 × 100 мм, весь мир; энерговыделение; все частицы»."""
        quantities, particles = [], []
        for q in self.quantities:
            if q.quantity not in quantities:
                quantities.append(q.quantity)
            if q.particle not in particles:
                particles.append(q.particle)
        words = [QUANTITY_WORDS[q] for q in quantities]
        if self.spectrum is not None:
            s = self.spectrum
            words[quantities.index("spectrum")] += " (%s %s…%s МэВ, %s)" % (
                bins_word(s.bins), num(s.min_MeV), num(s.max_MeV), s.scale)
        geometry = next((q.geometry for q in self.quantities if q.geometry), None)
        if geometry is not None:
            words[quantities.index("effective_dose")] += " (ICRP-116, %s)" % geometry
        who = "все частицы" if particles == ["all"] else "частицы: " + ", ".join(particles)
        where = "весь мир" if self.whole_world else "центр (%s) мм" % ", ".join(num(c) for c in self.center)
        return "%s = %d ячеек по %s мм, %s; %s; %s" % (
            " × ".join(str(k) for k in self.n), self.cells, " × ".join(num(s) for s in self.step), where,
            ", ".join(words), who)


@dataclass(frozen=True)
class BodyPlan:
    id: str
    volume: str          # имя объёма в Geant4
    func: str            # BuildBody_Body
    title: str           # Тело "Body" — «Тело»; материал: Железо, G4_Fe
    solid: SolidData     # данные фигуры для _solids.j2 (SolidPlan, TubsPlan…)
    material_id: str
    mother: str          # имя объёма-матери: "world" или объём родителя
    matrix: Mat3         # поворот «тело -> родитель», по строкам
    rotation_note: str   # откуда поворот: «углы X, Y, Z = 0°, 0°, 90° ...»; "" — без поворота
    axes_note: str       # куда смотрят оси тела: «x -> +y, y -> -x, z -> +z»; "" — без поворота
    translation: Vec3    # центр тела в системе родителя, мм
    cad_volume: float    # мм3
    volume_tol: float    # относительный допуск объёма в стенде
    probes: tuple[Probe, ...]
    voids: tuple[Probe, ...] = ()   # у булевых: вырезанные места и кто там должен найтись

    @property
    def steps(self) -> tuple:
        """Что создать до самой фигуры: операнды и операции булева дерева (иначе пусто)."""
        return getattr(self.solid, "steps", ())

    @property
    def rotated(self) -> bool:
        """Есть ли поворот: без него шаблон пишет g4scene::kIdentity."""
        return self.matrix != IDENTITY


@dataclass(frozen=True)
class G4Plan:
    scene_name: str      # имя сцены для CMake-проекта: kub, 02_box_20x40x70
    namespace: str       # пространство имён C++ классов сцены: kub, scene_02_box_20x40x70
    input_name: str      # имя входного файла (без пути: в коде не должно быть абсолютных путей)
    input_sha256: str
    format_version: str
    generator_version: str
    world: WorldPlan
    materials: tuple[MaterialEntry, ...]
    bodies: tuple[BodyPlan, ...]           # родители раньше детей
    detectors: tuple[DetectorPlan, ...] = ()   # в порядке тел в файле
    grids: tuple[GridPlan, ...] = ()           # сетки детекторов (extensions.JINR_scoring)
    source_commands: tuple[str, ...] = ()      # команды источника для run.mac (JINR_source_macro)
    unsafe: bool = False                   # сгенерировано с --unsafe-skip-checks (отладка)


class Geant4Planner:
    """Сцена -> G4Plan.

    Шаги — проходы с общим входом run(scene, diags): фигуры, мир, имена, материалы.
    Ошибки всех шагов собираются вместе (человек сразу видит все); если они есть,
    плана нет.
    """

    def __init__(self, scene, source: str | os.PathLike, unsafe: bool = False) -> None:
        self.scene = scene
        self.source = Path(source)
        self.unsafe = unsafe

    def build(self) -> PlanResult:
        diags = Diagnostics()
        rows, found = check_shapes(self.scene, SHAPES, "geant4")
        diags.extend(found)
        world = WorldPass().run(self.scene, diags)
        names = Geant4Naming().run(self.scene, diags)
        mats = MaterialPass(allow_custom=True).run(self.scene, diags)
        if diags.has_errors or world is None:
            return PlanResult(None, rows, list(diags))
        probes = ProbePass().run(self.scene, diags)
        if diags.has_errors:
            return PlanResult(None, rows, list(diags))

        materials = self._materials(mats)
        grids, world = self._grids(world, diags)
        voids = ProbePass().voids(self.scene, world.half_size)
        plan = G4Plan(
            scene_name=scene_name(self.source),
            namespace=Geant4Naming.cpp_namespace(scene_name(self.source)),
            input_name=self.source.name,
            input_sha256=hashlib.sha256(self.source.read_bytes()).hexdigest(),
            format_version=self.scene.format_version,
            generator_version=__version__,
            world=world,
            materials=materials,
            bodies=self._bodies(names, materials, probes, voids),
            detectors=self._detectors(names),
            grids=grids,
            source_commands=self.scene.source_macro.commands if self.scene.source_macro else (),
            unsafe=self.unsafe,
        )
        return PlanResult(plan, rows, list(diags))

    def _grids(self, world: WorldPlan, diags: Diagnostics) -> tuple[tuple[GridPlan, ...], WorldPlan]:
        """Сетки: целое число шагов на область (по умолчанию — мир); мир расширяется, чтобы сетки
        лежали внутри него с зазором GRID_GAP_MM (сетка вровень со стенкой мира — плохо для навигации)."""
        scoring = self.scene.scoring
        if scoring is None:
            return (), world
        half = list(world.half_size)
        grown: list[str] = []
        out = []
        for g in scoring.grids:
            if g.region is None:
                center, size = (0.0, 0.0, 0.0), tuple(2 * h for h in world.half_size)
            else:
                center, size = g.region.center, g.region.size
            n = tuple(max(1, math.ceil(round(size[i] / g.step_mm[i], 9))) for i in range(3))
            plan = GridPlan(name=g.name, center=_clean(center), step=tuple(g.step_mm), n=n,  # type: ignore[arg-type]
                            quantities=self._grid_quantities(g), whole_world=g.region is None,
                            spectrum=g.spectrum if "spectrum" in g.quantities else None)
            out.append(plan)
            values = plan.cells * len(plan.quantities)
            if values > GRID_VALUES_WARN:
                diags.warn("W370", "extensions/JINR_scoring/grids/%s" % g.name,
                           "сетка %s: %d ячеек × %d величин = %.3g значений в каждом потоке — может не хватить "
                           "памяти; укрупните шаг, задайте область или уменьшите число бинов спектра"
                           % (g.name, plan.cells, len(plan.quantities), values))
            need = [abs(plan.center[i]) + plan.half[i] + GRID_GAP_MM for i in range(3)]
            if any(need[i] > half[i] for i in range(3)):
                half = [max(half[i], need[i]) for i in range(3)]
                grown.append(g.name)
        if not grown:
            return tuple(out), world
        new_half = _clean(half)
        note = "расширен под сетк%s %s" % ("у" if len(grown) == 1 else "и", ", ".join(grown))
        diags.info("I420", "world", "мир %s: полуразмеры %s мм (по телам было %s)" % (
            note, " × ".join(num(h) for h in new_half), " × ".join(num(h) for h in world.half_size)))
        return tuple(out), replace(world, half_size=new_half, note=note)

    @staticmethod
    def _grid_quantities(g) -> tuple[GridQuantity, ...]:
        """Величины сетки по порядку «для каждой величины — для каждой частицы (— для каждого бина)»."""
        out = []
        geometry = (g.conversion or DEFAULT_CONVERSION).geometry
        for q in g.quantities:
            for p in g.particles:
                if q == "effective_dose":
                    out.append(GridQuantity("%s_%s" % (QUANTITY_SHORT[q], p), q, p, UNITS[q], geometry=geometry))
                    continue
                if q != "spectrum":
                    out.append(GridQuantity("%s_%s" % (QUANTITY_SHORT[q], p), q, p, UNITS[q]))
                    continue
                e = g.spectrum.edges()
                width = len(str(g.spectrum.bins - 1))
                out.extend(GridQuantity("spectrum_%s_%0*d" % (p, width, k), q, p, UNITS[q], k, e[k], e[k + 1])
                           for k in range(g.spectrum.bins))
        return tuple(out)

    def _detectors(self, names: dict[str, BodyNames]) -> tuple[DetectorPlan, ...]:
        out = []
        for b in self.scene.bodies:
            det = b.detector
            if det is None:
                continue
            counters = tuple(Counter(q, p, "%s_%s" % (QUANTITY_SHORT[q], p), UNITS[q])
                             for q in det.quantities for p in det.particles)
            name = det.name or b.id
            geometry = (det.conversion or DEFAULT_CONVERSION).geometry if "effective_dose" in det.quantities else None
            out.append(DetectorPlan(name=name, body_id=b.id, volume=names[b.id].volume, counters=counters,
                                    spectrum=det.spectrum if "spectrum" in det.quantities else None,
                                    title="Детектор %s — тело %s" % (name, b.id), geometry=geometry))
        return tuple(out)

    def _materials(self, mats: list[MaterialPlan]) -> tuple[MaterialEntry, ...]:
        return tuple(_material(m) for m in mats)

    def _bodies(self, names: dict[str, BodyNames], materials: tuple[MaterialEntry, ...],
                local_probes: dict[str, tuple[Vec3, ...]], voids: dict) -> tuple[BodyPlan, ...]:
        g4_name = {m.id: m.g4_name for m in materials}
        mat_title = {m.id: m.comment for m in materials}
        to_world = self.scene.world_transforms()
        material_of = {b.id: b.material for b in self.scene.bodies}

        def occupant(who: str | None) -> tuple[str, str]:
            """Кто должен найтись в точке: (имя объёма, имя материала); None — мир."""
            if who is None:
                return WORLD, g4_name[self.scene.world.material]
            return names[who].volume, g4_name[material_of[who]]

        out = []
        for b in self.scene.parents_first():
            n = names[b.id]
            emitter = SOLIDS[b.shape.type]          # check_shapes пропустил только умеющие фигуры
            local = Rigid.from_transform(b.transform)
            probes = tuple(Probe(_clean(to_world[b.id].apply(p)), n.volume, g4_name[b.material])
                           for p in local_probes[b.id])
            holes = tuple(Probe(_clean(to_world[b.id].apply(v.point)), *occupant(v.occupant))
                          for v in voids.get(b.id, ()))
            out.append(BodyPlan(
                id=b.id,
                volume=n.volume,
                func=n.func,
                title=_title(b, mat_title[b.material], g4_name[b.material]),
                solid=emitter.solid(b.shape, n.volume),
                material_id=b.material,
                mother=names[b.parent].volume if b.parent is not None else WORLD,
                matrix=local.rotation.matrix,
                rotation_note=_rotation_note(b.transform.rotation, local.rotation),
                axes_note=_axes_note(local.rotation),
                translation=_clean(local.t),
                cad_volume=b.verification.cad_volume,
                volume_tol=emitter.volume_tol,
                probes=probes,
                voids=holes,
            ))
        assert len(out) == len(self.scene.bodies)
        return tuple(out)


# --- мелкие помощники (без состояния) ----------------------------------------------
QUANTITY_SHORT = {"energy_deposit": "edep", "dose": "dose", "spectrum": "spectrum", "effective_dose": "edose"}
UNITS = {"energy_deposit": "MeV", "dose": "Gy", "spectrum": "1/cm2", "effective_dose": "pSv"}
GRID_GAP_MM = 1.0             # мир больше сетки хотя бы на 1 мм с каждой стороны
GRID_VALUES_WARN = 20_000_000  # ячеек × величин: больше — предупреждение о памяти (W370)
QUANTITY_WORDS = {"energy_deposit": "энерговыделение", "dose": "доза", "spectrum": "спектр флюенса",
                  "effective_dose": "эффективная доза"}
STATES = {"solid": ("kStateSolid", "твёрдое"), "liquid": ("kStateLiquid", "жидкость"),
          "gas": ("kStateGas", "газ"), None: ("kStateUndefined", "состояние не задано")}
PARTS_PER_ROW = 4
NTP_TEMPERATURE_K = 293.15   # температура материала по умолчанию в Geant4 (NTP_Temperature)


def _material(m: MaterialPlan) -> MaterialEntry:
    """Материал для шаблонов: NIST — одной строкой; свой состав — всё для g4scene::Custom."""
    title = comment(m.name or m.id)
    if m.nist:
        return MaterialEntry(m.id, m.nist, m.nist, title)
    comp = m.composition
    # fsum — точная сумма, одинаковая в любой версии Python (sum в 3.12+ считает иначе, чем в 3.11);
    # 10 значащих цифр — стенду хватает (допуск 1e-6), и код читается
    total = math.fsum(c.fraction for c in comp.components)
    parts = tuple(Part(c.element, c.fraction, float("%.10g" % (c.fraction / total))) for c in comp.components)
    cells = ["{%s, %s}," % ('"%s"' % p.element, num(p.fraction)) for p in parts]
    rows = tuple(" ".join(cells[i:i + PARTS_PER_ROW]) for i in range(0, len(cells), PARTS_PER_ROW))
    state, state_ru = STATES[m.state]
    by_atoms = comp.basis == "atom"
    note = "%s — свой состав: %s г/см3, %s, доли по %s" % (
        title, num(m.density), state_ru, "числу атомов" if by_atoms else "массе")
    if m.temperature is not None:
        note += "; %s К" % num(m.temperature)
    if m.provenance:
        note += "; источник: %s" % comment(m.provenance)
    return MaterialEntry(m.id, m.id, None, title, density=m.density, state=state,
                         by_atoms=by_atoms, parts=parts, rows=rows, note=note, temperature=m.temperature)


def scene_name(path: Path) -> str:
    """kub.json -> kub; tests/fixtures/freecad/02_box/scene.json -> 02_box."""
    stem = path.parent.name if path.stem == "scene" and path.parent.name else path.stem
    name = re.sub(r"[^A-Za-z0-9_]", "_", stem)
    return name if re.search(r"[A-Za-z0-9]", name) else "scene"


def _title(b, mat_name: str, g4_name: str) -> str:
    parts = ['Тело "%s"' % b.id]
    if b.name:
        parts.append("«%s»" % comment(b.name))
    mat = mat_name if mat_name == g4_name else "%s, %s" % (mat_name, g4_name)
    return "%s; материал: %s" % (" — ".join(parts), mat)


def _rotation_note(rot, rotation: Rotation) -> str:
    if rotation.is_identity:
        return ""
    if rot.convention == "euler_xyz_extrinsic_deg":
        return "из JSON: углы X, Y, Z = %s (сначала X, потом Y, потом Z)" % ", ".join(
            num(a) + "°" for a in rot.angles)
    return "из JSON: матрица, столбцы — оси тела в системе родителя"


def _axes_note(rotation: Rotation) -> str:
    """Куда смотрят оси тела в системе родителя (столбцы матрицы); "" — без поворота."""
    return "" if rotation.is_identity else axes(rotation.matrix)


def _clean(v) -> Vec3:
    return tuple(round(float(x), 9) + 0.0 for x in v)  # type: ignore[return-value]
