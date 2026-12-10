"""Фильтры пакета geant4: как значения выглядят в сгенерированном C++ и в макросах Geant4.

В шаблоне фильтр пишется через черту: {{ b.volume|cpp_str }}, {{ world.half_size|map("mm")|join(", ") }}.

Правила записи чисел: целое значение -> 25, иначе кратчайшая точная запись (repr),
-0.0 -> 0; единицы всегда явные: *mm.
"""
from __future__ import annotations

from typing import Sequence


def num(x: float) -> str:
    x = float(x)
    if x == 0:
        return "0"                       # и 0.0, и -0.0
    if x.is_integer() and abs(x) < 1e15:
        return str(int(x))
    return repr(x)


def mm(x: float) -> str:
    return num(x) + "*mm"


def vec_mm(v: Sequence[float]) -> str:
    return "G4ThreeVector(%s)" % ", ".join(mm(x) for x in v)


def sizes(v: Sequence[float]) -> str:
    """Размеры для комментария: 20 × 40 × 70."""
    return " × ".join(num(x) for x in v)


def cpp_str(s: str) -> str:
    """Строковый литерал C++. id из контракта состоят из [A-Za-z0-9_-], но экранируем на всякий случай."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def comment(s: str) -> str:
    """Текст для однострочного комментария // (имена из FreeCAD могут быть любыми)."""
    return " ".join(str(s).split())


def bins(spectrum) -> str:
    """g4scene::Bins для таблицы детекторов: {min, max, n, log}; {} — у детектора нет спектра."""
    if spectrum is None:
        return "{}"
    return "{%s, %s, %d, %s}" % (num(spectrum.min_MeV), num(spectrum.max_MeV), spectrum.bins,
                                 "true" if spectrum.scale == "log" else "false")


def bins_word(n: int) -> str:
    """Число бинов словами для комментария: 1 бин, 4 бина, 60 бинов."""
    tail = "бин" if n % 10 == 1 and n % 100 != 11 else (
        "бина" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else "бинов")
    return "%d %s" % (n, tail)


SCORE_COMMAND = {"energy_deposit": "energyDeposit", "dose": "doseDeposit", "spectrum": "cellFlux"}  # effective_dose — своя команда
SCORE_UNIT = {"energy_deposit": "MeV", "dose": "Gy", "spectrum": "percm2"}


def score_command(q: str) -> str:
    """Величина из контракта -> команда встроенной сетки Geant4: /score/quantity/<команда>."""
    return SCORE_COMMAND[q]


def score_unit(q: str) -> str:
    """Единица в команде /score/quantity/… (percm2 — так Geant4 называет 1/см2)."""
    return SCORE_UNIT[q]


QUANTITY_ENUM = {"energy_deposit": "kEnergyDeposit", "dose": "kDose", "spectrum": "kSpectrum",
                 "effective_dose": "kEffectiveDose"}


def quantity_enum(q: str) -> str:
    """Величина из контракта -> g4scene::Quantity."""
    return QUANTITY_ENUM[q]


def mat3_rows(m: Sequence[Sequence[float]], indent: int) -> str:
    """Аргументы g4scene::Rows: по строке матрицы на строку кода, столбцы выровнены вправо.

        {0, -1, 0},
        {1,  0, 0},          <- перед второй и третьей строкой — indent пробелов
        {0,  0, 1}

    Числа пишутся как есть (num), без округления: в C++ та же матрица, что в плане.
    """
    cells = [[num(x) for x in row] for row in m]
    width = [max(len(row[j]) for row in cells) for j in range(3)]
    rows = ["{%s}" % ", ".join(c.rjust(w) for c, w in zip(row, width)) for row in cells]
    return (",\n" + " " * indent).join(rows)


def axes(m: Sequence[Sequence[float]]) -> str:
    """Куда смотрят оси x, y, z (столбцы матрицы поворота) — подпись к матрице в коде.

    Ось, которая легла вдоль оси родителя, пишется как «+y» / «-z», остальные — вектором
    с тремя знаками после точки: «(0.707, 0.707, 0)». Сама матрица в коде не округляется.
    """
    parts = []
    for j, axis in enumerate("xyz"):
        col = [m[i][j] for i in range(3)]
        along = [i for i in range(3) if abs(abs(col[i]) - 1.0) < 1e-12]
        if along:
            i = along[0]
            parts.append("%s -> %s%s" % (axis, "+" if col[i] > 0 else "-", "xyz"[i]))
        else:
            parts.append("%s -> (%s)" % (axis, ", ".join(num(round(x, 3)) for x in col)))
    return ", ".join(parts)


def align_comments(block: str, marker: str = "  // ") -> str:
    """Выравнивает комментарии «  // …» в колонку внутри блока строк."""
    lines = block.split("\n")
    width = max((len(line.partition(marker)[0]) for line in lines if marker in line), default=0)
    out = []
    for line in lines:
        if marker in line:
            code, _, rest = line.partition(marker)
            line = (code.ljust(width) + marker + rest).rstrip()
        out.append(line)
    return "\n".join(out)


FILTERS = {
    "num": num,
    "mm": mm,
    "vec_mm": vec_mm,
    "sizes": sizes,
    "cpp_str": cpp_str,
    "comment": comment,
    "mat3_rows": mat3_rows,
    "bins": bins,
    "quantity_enum": quantity_enum,
    "score_command": score_command,
    "score_unit": score_unit,
    "axes": axes,
    "align_comments": align_comments,
}
