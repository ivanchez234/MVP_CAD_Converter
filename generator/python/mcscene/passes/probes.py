"""Пробные точки каждого тела — в его собственной системе. Общее для всех целей.

Пробная точка — место, где заведомо лежит это тело: стенд спрашивает у Geant4, какое
тело в этой точке, и сверяет ответ. Так ловятся перепутанные повороты и сдвиги.

Тело без детей: точки его формы (Shape.probe_points).

Тело с детьми: внутри лежат дети, и точка формы может попасть в ребёнка (у трубы
с вакуумом все точки сплошного цилиндра — в вакууме). Поэтому у такого тела:
  1. точки формы, которые не попали ни в одного ребёнка;
  2. по точке на каждом из шести лучей от центра тела (±x, ±y, ±z): на луче ищется
     самый длинный отрезок, где есть тело и нет детей, и берётся его середина.
     Так у трубы с вакуумом точки попадают в середину стенки и в середины торцов.
Булево тело — так же, как тело с детьми: у него тоже есть места внутри габарита, где
тела нет (отверстие). Кандидаты — точки обоих операндов (Boolean.probe_points).
Каждая точка отстоит от поверхности тела и от поверхностей детей хотя бы на MARGIN.
Внуки лежат внутри детей (это проверяет validate.py), поэтому смотреть надо только детей.

Вырезанные места (voids) — у булевых тел: точки операндов, которые в результат не вошли
(отверстие в стене, срезанные углы). Там должно найтись то, что вокруг тела: мир,
родитель или соседнее тело — это ищет Locator, как G4Navigator. Так стенд видит,
что отверстие вообще есть и что оно на месте, а не только что объём сошёлся.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..diagnostics import Diagnostics
from ..geometry import AABB, Rigid, Vec3
from .base import Pass


@dataclass(frozen=True)
class Void:
    """Точка, где тела быть не должно (в системе тела), и кто там должен найтись."""
    point: Vec3
    occupant: str | None  # id тела или None — мир


@dataclass(frozen=True)
class Child:
    """Ребёнок глазами родителя: как перейти в его систему и где его габарит."""
    to_child: Rigid      # система родителя -> система ребёнка
    shape: object        # форма ребёнка (Scene IR)
    box: AABB            # габарит ребёнка в системе родителя


class ProbePass(Pass):
    """Сцена -> {id тела: пробные точки в системе тела}."""

    STEPS = 2000         # шагов на луче при поиске свободного отрезка
    MARGIN = 0.01        # мм: точка не ближе этого к любой поверхности
    BISECT = 60          # уточнений границы отрезка (делением пополам)

    def run(self, scene, diags: Diagnostics) -> dict[str, tuple[Vec3, ...]]:
        kids: dict[str, list] = {}
        for b in scene.bodies:
            if b.parent is not None:
                kids.setdefault(b.parent, []).append(b)
        out: dict[str, tuple[Vec3, ...]] = {}
        for b in scene.bodies:
            try:
                out[b.id] = self.body_points(b.shape, kids.get(b.id, []))
            except NotImplementedError:                     # меши — этап 5
                out[b.id] = ()
            if not out[b.id]:
                diags.warn("W340", "bodies/%s" % b.id,
                           "в теле не нашлось места для пробных точек (его занимают дети или "
                           "вырезы): стенд проверит у него только объём", body_id=b.id)
        return out

    def voids(self, scene, world_half_size: Vec3) -> dict[str, tuple[Void, ...]]:
        """У булевых тел — вырезанные места внутри мира и кто в них должен найтись."""
        locator = Locator(scene)
        to_world = scene.world_transforms()
        out: dict[str, tuple[Void, ...]] = {}
        for b in scene.bodies:
            if b.shape.type != "boolean":
                continue
            found: list[Void] = []
            for p in b.shape.probe_points():
                if b.shape.contains(p, -self.MARGIN):       # в результате или у его поверхности
                    continue
                world_point = to_world[b.id].apply(p)
                if any(abs(x) > half - self.MARGIN for x, half in zip(world_point, world_half_size)):
                    continue
                ok, who = locator.occupant(world_point, self.MARGIN)
                if ok and who != b.id and all(max(abs(p[i] - v.point[i]) for i in range(3)) > 1e-9
                                             for v in found):
                    found.append(Void(tuple(p), who))       # type: ignore[arg-type]
            out[b.id] = tuple(found)
        return out

    def body_points(self, shape, kids) -> tuple[Vec3, ...]:
        """Точки формы, которые в теле и не в детях; у тела с детьми и у булева — ещё точки на лучах."""
        children = []
        for k in kids:
            place = Rigid.from_transform(k.transform)
            children.append(Child(place.inverse(), k.shape, k.shape.local_bbox().transformed(place)))
        pts = [tuple(p) for p in shape.probe_points() if self.free(shape, children, p, self.MARGIN)]
        if not children and shape.type != "boolean":
            return tuple(pts)
        box = shape.local_bbox()
        for axis in range(3):
            for sign in (1.0, -1.0):
                q = self.ray_point(shape, children, box, axis, sign)
                if q is not None and all(max(abs(q[i] - p[i]) for i in range(3)) > 1e-9 for p in pts):
                    pts.append(q)
        return tuple(pts)

    @staticmethod
    def free(shape, children, p, margin: float) -> bool:
        """Точка в теле и ни в одном ребёнке — с запасом margin от всех поверхностей."""
        return shape.contains(p, margin) and not any(c.shape.contains(c.to_child.apply(p), -margin)
                                                     for c in children)

    def ray_point(self, shape, children, box: AABB, axis: int, sign: float) -> Vec3 | None:
        """Середина самого длинного свободного отрезка на луче от центра вдоль ±оси."""
        length = box.hi[axis] if sign > 0 else -box.lo[axis]
        if length <= 0:
            return None
        lo = [0.0, 0.0, 0.0]
        hi = [0.0, 0.0, 0.0]
        lo[axis], hi[axis] = sorted((0.0, sign * length))
        seg = AABB(tuple(x - self.MARGIN for x in lo), tuple(x + self.MARGIN for x in hi))  # type: ignore[arg-type]
        near = [c for c in children if c.box.intersection(seg) is not None]   # остальные луч не задевает

        def point(t: float) -> Vec3:
            p = [0.0, 0.0, 0.0]
            p[axis] = sign * t
            return (p[0], p[1], p[2])

        def ok(t: float) -> bool:
            return self.free(shape, near, point(t), 0.0)

        step = length / self.STEPS
        ts = [(k + 0.5) * step for k in range(self.STEPS)]
        flags = [ok(t) for t in ts]
        best: tuple[float, float] | None = None
        k = 0
        while k < self.STEPS:
            if not flags[k]:
                k += 1
                continue
            a = k
            while k + 1 < self.STEPS and flags[k + 1]:
                k += 1
            start = self.edge(ok, ts[a - 1] if a > 0 else 0.0, ts[a])
            end = self.edge(ok, ts[k + 1] if k + 1 < self.STEPS else length, ts[k])
            if best is None or end - start >= best[1] - best[0]:   # при равенстве — дальний от центра
                best = (start, end)
            k += 1
        if best is None:
            return None
        q = point((best[0] + best[1]) / 2)
        return q if self.free(shape, near, q, self.MARGIN) else None

    def edge(self, ok, outside: float, inside: float) -> float:
        """Граница свободного отрезка между точкой снаружи и точкой внутри (делением пополам).
        Если «снаружи» на самом деле тоже свободно (центр тела или конец луча), граница — она."""
        if ok(outside):
            return outside
        for _ in range(self.BISECT):
            mid = (outside + inside) / 2
            if ok(mid):
                inside = mid
            else:
                outside = mid
        return inside


class Locator:
    """Какое тело сцены стоит в мировой точке — так же, как ответит G4Navigator:
    самое глубокое из тел, в которых точка лежит (братья друг с другом не пересекаются)."""

    def __init__(self, scene):
        to_world = scene.world_transforms()
        parent = {b.id: b.parent for b in scene.bodies}
        self.items = []
        for b in scene.bodies:
            depth, up = 0, b.parent
            while up is not None:
                depth, up = depth + 1, parent[up]
            self.items.append((b.id, to_world[b.id].inverse(), b.shape, depth))

    def occupant(self, p: Vec3, margin: float) -> tuple[bool, str | None]:
        """(однозначно ли, id тела или None — мир). Неоднозначно — точка ближе margin
        к поверхности какого-то тела: такую в стенд не берём."""
        best: tuple[str, int] | None = None
        for body_id, to_local, shape, depth in self.items:
            q = to_local.apply(p)
            inside = shape.contains(q, margin)
            if inside != shape.contains(q, -margin):
                return False, None
            if inside and (best is None or depth > best[1]):
                best = (body_id, depth)
        return True, (best[0] if best else None)
