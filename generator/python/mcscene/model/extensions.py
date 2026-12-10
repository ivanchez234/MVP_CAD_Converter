"""Расширения JINR_* в Scene IR: детектор у тела, температура газа у материала, команды источника,
сетки детекторов.

Формат — docs/spec-materials-detector.md (разделы 2, 2а, 2б); проверки содержимого —
в validate.py (E260–E266, E208, E270). Здесь — только разбор в записи. Незнакомые поля
внутри расширения пропускаются: validate.py о них уже предупредил (W266), а в
нестрогом режиме файл с ними законный.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, Optional

from .record import List, Lit, Nullable, Num, Obj, Record, Str, Vec

record = dataclass(frozen=True, kw_only=True)

ID = Str(pattern=r"^[A-Za-z_][A-Za-z0-9_-]*$", max_length=64)
PARTICLE = Str(pattern=r"^[A-Za-z0-9_+\-]+$")
QUANTITIES = ("energy_deposit", "dose", "spectrum", "effective_dose")
GEOMETRIES = ("AP", "PA", "LLAT", "RLAT", "ROT", "ISO", "WORST")
VEC3 = Vec(Num())
POS_VEC3 = Vec(Num(gt=0))
Vec3 = tuple[float, float, float]


def _clean_nested(d: dict, subs: dict) -> dict:
    """Копия d, где у вложенных объектов-расширений выброшены незнакомые поля (о них уже W266)."""
    d = dict(d)
    for key, sub in subs.items():
        if isinstance(d.get(key), dict):
            d[key] = {k: v for k, v in d[key].items() if k in sub._specs()}
    return d


class Extension(Record):
    """Запись расширения: разбирается из словаря, лишние поля пропускаются."""

    @classmethod
    def from_extension(cls, d: dict, where: str):
        known = cls._specs()
        return cls.from_dict({k: v for k, v in d.items() if k in known}, where)


@record
class Spectrum(Extension):
    min_MeV: float = Num().field()
    max_MeV: float = Num().field()
    bins: int = Num(ge=1, integer=True).field()
    scale: Literal["log", "linear"] = Lit("log", "linear").field()

    def edges(self) -> tuple[float, ...]:
        """Границы бинов, МэВ: n + 1 чисел, от min до max (log — равные отношения).

        Логарифмические — через показатель степени 10: так у 1e-9…1e3 на 60 бинов границы
        выходят ровными (1e-08, а не 9.999999999999997e-09). Так же считает g4scene::Bins::Edge.
        """
        n, lo, hi = self.bins, self.min_MeV, self.max_MeV
        if self.scale == "log":
            a, b = math.log10(lo), math.log10(hi)
            inner = [10 ** (a + (b - a) * i / n) for i in range(1, n)]
        else:
            inner = [lo + (hi - lo) * i / n for i in range(1, n)]
        return tuple([lo] + inner + [hi])


@record
class Conversion(Extension):
    """Пересчёт флюенса в эффективную дозу: стандарт и геометрия облучения."""
    standard: Literal["ICRP-116"] = Lit("ICRP-116").field(default="ICRP-116")
    geometry: str = Lit(*GEOMETRIES).field(default="WORST")


DEFAULT_CONVERSION = Conversion()


@record
class Detector(Extension):
    name: Optional[str] = Nullable(ID).field(default=None)
    quantities: tuple[str, ...] = List(Lit(*QUANTITIES), min_length=1).field()
    particles: tuple[str, ...] = List(PARTICLE, min_length=1).field(default=("all",))
    spectrum: Optional[Spectrum] = Nullable(Obj(Spectrum)).field(default=None)
    conversion: Optional[Conversion] = Nullable(Obj(Conversion)).field(default=None)

    @classmethod
    def from_extension(cls, d: dict, where: str):
        return super().from_extension(_clean_nested(d, {"spectrum": Spectrum, "conversion": Conversion}), where)


@record
class Gas(Extension):
    temperature_K: float = Num(gt=0).field()


@record
class SourceMacro(Extension):
    commands: tuple[str, ...] = List(Str(), min_length=1).field()


@record
class Region(Extension):
    """Область сетки: центр и полный размер, мм (в мировых координатах)."""
    center: Vec3 = VEC3.field(default=(0.0, 0.0, 0.0))
    size: Vec3 = POS_VEC3.field()


@record
class Grid(Extension):
    """Сетка детекторов (встроенная сетка Geant4): шаг по осям, область, что считать."""
    name: str = ID.field()
    step_mm: Vec3 = POS_VEC3.field()
    region: Optional[Region] = Nullable(Obj(Region)).field(default=None)   # None — весь мир
    quantities: tuple[str, ...] = List(Lit(*QUANTITIES), min_length=1).field()
    particles: tuple[str, ...] = List(PARTICLE, min_length=1).field(default=("all",))
    spectrum: Optional[Spectrum] = Nullable(Obj(Spectrum)).field(default=None)
    conversion: Optional[Conversion] = Nullable(Obj(Conversion)).field(default=None)

    @classmethod
    def from_extension(cls, d: dict, where: str, default_name: str = "grid1"):
        d = _clean_nested(d, {"region": Region, "spectrum": Spectrum, "conversion": Conversion})
        d.setdefault("name", default_name)
        return super().from_extension(d, where)


@record
class Scoring:
    """extensions.JINR_scoring: список сеток; имена по умолчанию — grid1, grid2…"""
    grids: tuple[Grid, ...]

    @classmethod
    def from_extension(cls, d: dict, where: str) -> "Scoring":
        return cls(grids=tuple(Grid.from_extension(g, "%s/grids/%d" % (where, i), "grid%d" % (i + 1))
                               for i, g in enumerate(d.get("grids") or ())))
