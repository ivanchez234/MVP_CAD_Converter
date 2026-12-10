"""Материалы: какие нужны и можно ли их построить.

В код попадают только материалы, на которые кто-то ссылается (мир или тело),
в порядке массива materials.

  - есть nist                  -> берём материал из базы NIST Geant4;
                                  имени нет в каталоге NIST -> E311;
  - есть и nist, и composition -> всё равно nist, пометка I410;
  - нет nist (только состав)   -> свой материал; если цель не умеет свои составы
                                  (allow_custom=False) -> E310;
      символа элемента нет среди элементов Geant4 (H…Cf) -> E312;
      сумма долей не ровно 1 (validate.py пропускает до 1e-3) -> I411: доли нормируются;
      температура газа (extensions.JINR_gas) -> temperature в плане;
  - температура у материала NIST -> I412: не используется (нужен свой состав);
  - материал никем не используется -> I402, в код не попадает.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ..diagnostics import Diagnostics
from ..paths import NIST_CATALOG_V0_1
from .base import Pass

# Элементы, которые строит G4NistManager::FindOrBuildElement: Z = 1…98 (H…Cf)
ELEMENTS = tuple("""
H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn
Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce
Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn
Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf""".split())
assert len(ELEMENTS) == 98

SUM_TOL = 1e-9       # сумма долей «ровно 1» (иначе — пометка о нормировке)


class NistCatalog:
    """Имена материалов NIST Geant4 из каталога (тот же файл, что в панели аддона)."""

    _cache: dict[Path, Optional[frozenset[str]]] = {}

    @classmethod
    def names(cls, path: Path = NIST_CATALOG_V0_1) -> Optional[frozenset[str]]:
        """Множество имён; None — каталога нет (тогда имя не проверяется)."""
        if path not in cls._cache:
            try:
                with open(path, encoding="utf-8") as f:
                    cls._cache[path] = frozenset(json.load(f)["names"])
            except (OSError, ValueError, KeyError):
                cls._cache[path] = None
        return cls._cache[path]


@dataclass(frozen=True)
class MaterialPlan:
    id: str
    name: Optional[str]
    nist: Optional[str]            # G4_Fe ... ; None — свой состав
    density: Optional[float]       # g/cm3, для своего состава
    state: Optional[str]
    composition: object            # model.Composition или None
    used_by: tuple[str, ...]       # "world" и/или id тел
    provenance: Optional[str] = None
    temperature: Optional[float] = None   # К, из extensions.JINR_gas; None — по умолчанию Geant4


class MaterialPass(Pass):
    """Сцена -> список нужных материалов.

    allow_custom — умеет ли цель свои составы; catalog — имена NIST для проверки
    (по умолчанию — каталог из контракта; пустое множество не проверяет ничего)."""

    def __init__(self, allow_custom: bool = False, catalog: Optional[frozenset[str]] = None) -> None:
        self.allow_custom = allow_custom
        self.catalog = NistCatalog.names() if catalog is None else (catalog or None)

    def run(self, scene, diags: Diagnostics) -> list[MaterialPlan]:
        users: dict[str, list[str]] = {}
        users.setdefault(scene.world.material, []).append("world")
        for b in scene.bodies:
            users.setdefault(b.material, []).append(b.id)

        plans: list[MaterialPlan] = []
        for m in scene.materials:
            where = "materials/%s" % m.id
            if m.id not in users:
                diags.info("I402", where, "материал никем не используется, в код не попадёт")
                continue
            if m.nist:
                self._check_nist(m.nist, where, diags)
                if m.composition is not None:
                    diags.info("I410", where, "заданы и nist, и composition: для Geant4 берётся %s" % m.nist)
                if m.gas is not None:
                    diags.info("I412", where + "/extensions/JINR_gas",
                               "температура у материала NIST не используется: Geant4 берёт %s как есть; "
                               "для своей температуры задайте свой состав" % m.nist)
            elif not self.allow_custom:
                diags.error("E310", where, "материал задан своим составом без nist: "
                                           "эта цель свои составы не умеет")
            else:
                self._check_composition(m.composition, where, diags)
            temperature = m.gas.temperature_K if m.gas is not None and not m.nist else None
            plans.append(MaterialPlan(m.id, m.name, m.nist, m.density, m.state, m.composition,
                                      tuple(users[m.id]), m.provenance, temperature))
        return plans

    def _check_nist(self, name: str, where: str, diags: Diagnostics) -> None:
        if self.catalog is not None and name not in self.catalog:
            diags.error("E311", where, "материала %s нет в базе NIST Geant4 (каталог %s, %d имён); "
                                       "проверьте написание, регистр важен: G4_Fe, G4_lAr"
                        % (name, NIST_CATALOG_V0_1.name, len(self.catalog)))

    @staticmethod
    def _check_composition(comp, where: str, diags: Diagnostics) -> None:
        for c in comp.components:
            if c.element not in ELEMENTS:
                diags.error("E312", where + "/composition",
                            "нет элемента %r среди элементов Geant4 (H…Cf, Z = 1…98)" % c.element)
        total = math.fsum(c.fraction for c in comp.components)
        if abs(total - 1.0) > SUM_TOL:
            diags.info("I411", where + "/composition",
                       "сумма долей %.6g: Geant4 получит доли, нормированные на 1" % total)
