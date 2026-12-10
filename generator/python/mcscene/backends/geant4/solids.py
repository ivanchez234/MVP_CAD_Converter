"""Фигуры в Geant4: по классу на каждый тип формы из scene.json.

Класс фигуры говорит, умеет ли Geant4 её строить (capability), какой у неё допуск
объёма в стенде и какие данные нужны шаблону _solids.j2, чтобы её записать (solid).
Геометрия самой формы (габариты, точки внутри) — у формы в model/scene.py:
она общая для всех целей.

Новая фигура (этап 3) = класс здесь + запись в SOLIDS + макросы в templates/_solids.j2.
Таблица возможностей (capabilities.py) и план (plan.py) подхватят её сами.

Размеры округляются до 1e-9 мм (как и сдвиги в plan.py): FreeCAD иногда отдаёт
40.000000000000014, а в C++ должно быть 40.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import ClassVar, Union

from ...geometry import IDENTITY, Mat3, Rigid, Vec3
from ..base import Action, Capability


def _r(x: float) -> float:
    """Размер, мм: шум последних разрядов убран (точность 1e-9 мм)."""
    return round(float(x), 9) + 0.0


@dataclass(frozen=True)
class SolidPlan:
    """Коробка для G4Box. Что шаблону нужно, чтобы записать форму (_solids.j2): только числа и имена.

    У каждой фигуры свой вид данных (SolidPlan, TubsPlan…), общее у всех — kind и name:
    по kind шаблон выбирает макросы <kind> и <kind>_note.
    """
    kind: str            # вид solid: "box" -> макросы box и box_note в _solids.j2
    name: str            # имя solid в Geant4
    size: Vec3           # полные размеры, мм (для комментария)
    half: Vec3           # половины размеров, мм (их берёт G4Box)


@dataclass(frozen=True)
class TubsPlan:
    """Цилиндр или труба для G4Tubs: радиусы — как есть, высота — половина."""
    kind: str            # "tubs" -> макросы tubs и tubs_note
    name: str
    rmin: float          # внутренний радиус, мм (0 — сплошной цилиндр)
    rmax: float          # внешний радиус, мм
    height: float        # полная высота, мм (для комментария)
    half_z: float        # половина высоты, мм (её берёт G4Tubs)


@dataclass(frozen=True)
class OrbPlan:
    """Сплошной шар для G4Orb: только радиус."""
    kind: str            # "orb" -> макросы orb и orb_note
    name: str
    radius: float        # мм


@dataclass(frozen=True)
class SpherePlan:
    """Полый шар для G4Sphere: внутренний и внешний радиус, полный круг по обоим углам."""
    kind: str            # "sphere" -> макросы sphere и sphere_note
    name: str
    rmin: float          # мм
    rmax: float          # мм


@dataclass(frozen=True)
class ConsPlan:
    """Конус для G4Cons. Низ — край при z = -H/2 (в G4Cons он первый: rmin1, rmax1), верх — при +H/2."""
    kind: str            # "cons" -> макросы cons и cons_note
    name: str
    rmin_bottom: float   # мм
    rmax_bottom: float
    rmin_top: float
    rmax_top: float
    height: float        # мм, для подписи
    half_z: float        # G4Cons берёт половину высоты


@dataclass(frozen=True)
class TorusPlan:
    """Тор для G4Torus: радиусы трубки (внутренний всегда 0 — в контракте его нет) и радиус от оси до центра трубки."""
    kind: str            # "torus" -> макросы torus и torus_note
    name: str
    rmin: float          # мм, внутренний радиус трубки
    rmax: float          # мм, радиус трубки (minor_radius)
    rtor: float          # мм, от оси до центра трубки (major_radius)


@dataclass(frozen=True)
class Placement:
    """Поворот и сдвиг операнда — в системе того, к кому его приставляют (g4scene::Transform)."""
    matrix: Mat3         # по строкам, столбцы — оси операнда
    translation: Vec3    # мм

    @property
    def rotated(self) -> bool:
        return self.matrix != IDENTITY

    @property
    def placed(self) -> bool:
        """Есть ли что передавать: иначе операнд стоит как есть."""
        return self.rotated or any(self.translation)


@dataclass(frozen=True)
class DisplacedPlan:
    """Левый операнд со своим transform -> G4DisplacedSolid: та же форма, сдвинутая в систему узла.
    (Правый операнд Geant4 ставит в систему левого сам, а левому сдвиг надо задать отдельно.)"""
    kind: str            # "displaced" -> макросы displaced и displaced_note
    name: str
    solid: str           # переменная C++ с исходной формой: s1
    solid_name: str      # её имя в Geant4 (для подписи)
    frame: str           # в чью систему ставится: имя узла дерева (у корня — имя тела)
    at: Placement


@dataclass(frozen=True)
class BoolPlan:
    """Одна булева операция: G4UnionSolid / G4SubtractionSolid / G4IntersectionSolid.
    Правый операнд ставится в систему левого (= системы этого узла) через G4Transform3D."""
    kind: str            # "union" | "subtraction" | "intersection" -> макросы с этим именем
    name: str
    left: str            # переменная C++ левого операнда
    right: str           # переменная C++ правого операнда
    left_name: str       # имена в Geant4 (для подписи)
    right_name: str
    at: Placement        # где правый операнд в системе узла
    steps: tuple["SolidStep", ...] = ()   # у корня дерева: что создать до него, по порядку


@dataclass(frozen=True)
class SolidStep:
    """Один шаг сборки булева тела: auto* <var> = <фигура>;"""
    var: str             # s1, s2… — переменная внутри BuildBody_*
    solid: "SolidData"


SolidData = Union[SolidPlan, TubsPlan, OrbPlan, SpherePlan, ConsPlan, TorusPlan, DisplacedPlan, BoolPlan]


class SolidEmitter(ABC):
    """Одна фигура в Geant4."""

    shape_type: ClassVar[str]                                   # тип формы в JSON: "box"
    capability: ClassVar[Capability] = Capability(Action.LEGAL)
    volume_tol: ClassVar[float] = 1e-6                          # объём примитивов Geant4 считает точно

    @abstractmethod
    def solid(self, shape, name: str) -> SolidData:
        """Форма из Scene IR -> данные для шаблона."""


class BoxSolid(SolidEmitter):
    """Коробка -> G4Box (берёт половины размеров)."""
    shape_type = "box"

    def solid(self, shape, name: str) -> SolidPlan:
        return SolidPlan("box", name, tuple(_r(s) for s in shape.size), tuple(_r(s / 2) for s in shape.size))


class TubeSolid(SolidEmitter):
    """Цилиндр (и труба с inner_radius) -> G4Tubs: радиусы как есть, половина высоты."""
    shape_type = "cylinder"

    def solid(self, shape, name: str) -> TubsPlan:
        return TubsPlan("tubs", name, _r(shape.inner_radius), _r(shape.radius), _r(shape.height), _r(shape.height / 2))


class SphereSolid(SolidEmitter):
    """Шар -> G4Orb (сплошной) или G4Sphere (полый, с inner_radius)."""
    shape_type = "sphere"

    def solid(self, shape, name: str) -> OrbPlan | SpherePlan:
        if shape.inner_radius == 0:
            return OrbPlan("orb", name, _r(shape.radius))
        return SpherePlan("sphere", name, _r(shape.inner_radius), _r(shape.radius))


class ConeSolid(SolidEmitter):
    """Конус (в том числе острый и полый) -> G4Cons: радиусы как есть, половина высоты."""
    shape_type = "cone"

    def solid(self, shape, name: str) -> ConsPlan:
        return ConsPlan("cons", name, _r(shape.inner_radius_bottom), _r(shape.radius_bottom),
                        _r(shape.inner_radius_top), _r(shape.radius_top), _r(shape.height), _r(shape.height / 2))


class TorusSolid(SolidEmitter):
    """Тор -> G4Torus: сплошная трубка (rmin = 0), полный круг."""
    shape_type = "torus"

    def solid(self, shape, name: str) -> TorusPlan:
        return TorusPlan("torus", name, 0.0, _r(shape.minor_radius), _r(shape.major_radius))


class BooleanSolid(SolidEmitter):
    """Булево дерево -> список шагов: по одной фигуре или операции на шаг, корень — последним.

    Дерево разворачивается здесь, в Python: шаблон только печатает шаги по порядку.
    Имена фигур в Geant4 — по пути в дереве: тело «wall», его операнды «wall__l» и «wall__r»,
    у вложенной операции слева — «wall__l_l», «wall__l_r».
    """
    shape_type = "boolean"
    volume_tol = 1e-2              # объём булевых тел Geant4 оценивает методом Монте-Карло
    OPS: ClassVar[dict[str, str]] = {"union": "union", "subtract": "subtraction", "intersect": "intersection"}

    def solid(self, shape, name: str) -> BoolPlan:
        steps: list[SolidStep] = []
        root = self._node(shape, name, [], steps)
        assert isinstance(root, BoolPlan)
        return BoolPlan(root.kind, root.name, root.left, root.right, root.left_name, root.right_name,
                        root.at, tuple(steps))

    def _node(self, node, base: str, path: list[str], steps: list[SolidStep]):
        """Узел в его собственной системе. Корень возвращается планом (BoolPlan); остальные узлы
        уходят в steps, а возвращается (переменная C++, имя в Geant4)."""
        name = base if not path else base + "__" + "_".join(path)
        if node.type != "boolean":
            return self._add(steps, SOLIDS[node.type].solid(node, name))
        left_var, left_name = self._node(node.left, base, path + ["l"], steps)
        at_left = self._placement(node.left)
        if at_left.placed:
            left_var, left_name = self._add(steps, DisplacedPlan("displaced", left_name + "_moved",
                                                                 left_var, left_name, name, at_left))
        right_var, right_name = self._node(node.right, base, path + ["r"], steps)
        plan = BoolPlan(self.OPS[node.op], name, left_var, right_var, left_name, right_name,
                        self._placement(node.right))
        return plan if not path else self._add(steps, plan)

    @staticmethod
    def _add(steps: list[SolidStep], solid) -> tuple[str, str]:
        var = "s%d" % (len(steps) + 1)
        steps.append(SolidStep(var, solid))
        return var, solid.name

    @staticmethod
    def _placement(operand) -> Placement:
        rig = Rigid.from_transform(getattr(operand, "transform", None))
        return Placement(rig.rotation.matrix, tuple(_r(x) for x in rig.t))  # type: ignore[arg-type]


# Фигуры, которые Geant4-цель уже умеет: тип формы -> её класс.
SOLIDS: dict[str, SolidEmitter] = {e.shape_type: e for e in
                                   (BoxSolid(), TubeSolid(), ConeSolid(), SphereSolid(), TorusSolid(),
                                    BooleanSolid())}
