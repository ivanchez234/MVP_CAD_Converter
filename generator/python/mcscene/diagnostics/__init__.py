"""Диагностики: один тип сообщений на весь генератор.

Коды:
  E0xx, E1xx, E2xx, W0xx, W1xx, W2xx, I0xx, I2xx — из validate.py, без изменений;
  E3xx        — цель не умеет (фигура, материал) или не хватает данных:
      E301 — фигура ещё не реализована в генераторе этой цели;
      E310 — материал задан своим составом, а цель свои составы не умеет (Geant4 умеет с 4.1);
      E311 — имени материала нет в каталоге NIST (contracts/scene/v0.1/nist_materials.json);
      E312 — символа элемента нет среди элементов Geant4 (H…Cf);
      E330 — у тела-меша нет verification.bbox, размер мира не оценить;
      W340 — в теле с детьми не нашлось места без детей для пробных точек (проверится только объём);
  W4xx, I4xx  — смена представления и имён:
      I401 — имя объёма или C++ функции изменено (занято или совпало после замены '-');
      I402 — материал никем не используется, в код не попадает;
      I410 — у материала и nist, и composition: для Geant4 берётся nist;
      I411 — сумма долей состава не ровно 1: Geant4 получит нормированные доли;
  W5xx        — проверка не сошлась;
  E6xx        — сборка или стенд упали;
  E9xx        — mcscene разошёлся с контрактом (ошибка в mcscene или в контракте,
                а не во входном файле):
      E901 — (больше не выдаётся) jsonschema нашёл ошибку, которую пропустил validate.py;
             с шага 2.8 эта перепроверка только в тестах: tests/contract/test_schema_crosscheck.py;
      E902 — файл прошёл проверку, но не разобрался в модели Scene IR.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Iterable, Literal, TextIO

Level = Literal["ERROR", "WARN", "INFO"]


@dataclass(frozen=True)
class Diagnostic:
    level: Level
    code: str             # E202, W241, E301 ...
    where: str            # /bodies/0/material
    message: str
    body_id: str | None = None
    target: str | None = None

    @classmethod
    def from_issue(cls, issue) -> "Diagnostic":
        """Сообщение validate.py (Issue: level, code, where, msg) -> Diagnostic."""
        return cls(issue.level, issue.code, issue.where, issue.msg)


class Diagnostics(list):
    """Сборщик сообщений: все проходы пишут в один список.

        diags = Diagnostics()
        diags.error("E330", "bodies/yoke/verification/bbox", "у тела-меша нет bbox", body_id="yoke")
        if diags.has_errors: ...

    Это обычный список Diagnostic, поэтому его можно перебирать, складывать и сравнивать.
    """

    def error(self, code: str, where: str, message: str, **kw) -> None:
        self.append(Diagnostic("ERROR", code, where, message, **kw))

    def warn(self, code: str, where: str, message: str, **kw) -> None:
        self.append(Diagnostic("WARN", code, where, message, **kw))

    def info(self, code: str, where: str, message: str, **kw) -> None:
        self.append(Diagnostic("INFO", code, where, message, **kw))

    @property
    def has_errors(self) -> bool:
        return has_errors(self)


def has_errors(diags: Iterable[Diagnostic]) -> bool:
    return any(d.level == "ERROR" for d in diags)


_ORDER = {"ERROR": 0, "WARN": 1, "INFO": 2}


def print_diagnostics(diags: list[Diagnostic], stream: TextIO | None = None,
                      verbose: bool = False, summary: bool = True) -> None:
    """Печать в том же виде, что у validate.py: ошибки, предупреждения, итог."""
    stream = stream or sys.stdout
    for d in sorted(diags, key=lambda x: _ORDER[x.level]):
        if d.level == "INFO" and not verbose:
            continue
        stream.write("%-5s %s  %s: %s\n" % (d.level, d.code, d.where, d.message))
    if not summary:
        return
    ne = sum(1 for d in diags if d.level == "ERROR")
    nw = sum(1 for d in diags if d.level == "WARN")
    stream.write("Итог: ошибок %d, предупреждений %d -> %s\n"
                 % (ne, nw, "НЕ ПРОШЁЛ" if ne else "OK"))
