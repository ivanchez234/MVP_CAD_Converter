#!/usr/bin/env python3
"""Проверка detectors.csv по сцене с известным ответом (задача А5).

    tools/check_detectors.py tests/physics/geantino_sphere/scene.json build/.../detectors.csv

Рядом со сценой лежит expect.json: число событий и список проверок. Ответы считаются
здесь по формулам из сцены (радиус, плотность), а не берутся из Geant4:

  fluence_through_center  частица без взаимодействий прошла через центр: флюенс за прогон
                          = N · chord / V (1/см2), весь в бине energy_MeV, другие бины — 0;
  zero                    все подходящие строки — ровно 0 (детектор в стороне, фильтр по частице);
  positive                сумма подходящих строк > 0 (energy_MeV — только бин с этой энергией);
  dose_is_edep_over_mass  для каждой частицы: доза (Гр) = энерговыделение (МэВ → Дж) / масса (кг),
                          масса = объём шара или коробки × плотность материала из сцены;
  energy_balance          энерговыделения не больше, чем принесли частицы (N · energy_MeV), и
                          сумма по отдельным частицам не больше, чем у all.

Сетки детекторов (JINR_scoring): таблицы <сетка>.csv из grids.py и параметры из grids.json
берутся из той же папки, что detectors.csv.

  grid_fluence_along_line частица без взаимодействий летит из start_mm вдоль оси axis (0 — x):
                          в каждой ячейке на пути флюенс = N · (путь в ячейке) / объём ячейки,
                          весь в бине energy_MeV; во всех остальных ячейках и бинах — нули;
  grid_sum_equals_detector сумма величины по ячейкам = той же величине детектора-тела (одни и
                          те же шаги, если вне тела энергия не выделяется).

Эффективная доза (коэффициенты — conversion_coefficients.csv из той же папки; интерполяция здесь
своя, как в g4scene::ConversionTable): h = коэффициент частицы source_particle при energy_MeV.

  effective_dose_through_center   у детектора = N · chord / V · h (пЗв);
  grid_effective_dose_along_line  в ячейках на пути = N · путь / V ячейки · h, в остальных — нули;
  parts_sum_equals_all            величина у all = сумме по отдельным частицам (если других
                                  частиц с коэффициентами нет);
  effective_dose_from_spectrum_close  пересчёт спектров скриптом (effective_dose_from_spectrum.csv,
                                  строка sum) сходится с расчётом в пределах rel.

Строки выбираются по detector и, если заданы, quantity и particle. Каждая проверка
печатает OK или FAIL; код выхода 1, если хоть одна не прошла. Сравнение — с
относительной точностью 1e-9 (в CSV 10 значащих цифр).
"""
from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path

MEV_TO_J = 1.602176634e-13       # точно: элементарный заряд в СИ × 1e6
REL = 1e-9


def volume_mm3(body: dict) -> float:
    s = body["shape"]
    if s["type"] == "sphere":
        return 4 / 3 * math.pi * (s["radius"] ** 3 - s.get("inner_radius", 0) ** 3)
    if s["type"] == "box":
        x, y, z = s["size"]
        return x * y * z
    return body["verification"]["cad_volume"]   # остальные фигуры: объём из CAD


def close(a: float, b: float, rel: float = REL) -> bool:
    return a == b or abs(a - b) <= rel * max(abs(a), abs(b))


GEOMETRIES = ("AP", "PA", "LLAT", "RLAT", "ROT", "ISO")


def read_conversion(path: Path) -> dict:
    """conversion_coefficients.csv -> {частица: [(энергия, {геометрия: коэффициент})]}."""
    table: dict = {}
    lines = [s.strip() for s in path.read_text("utf-8").splitlines() if s.strip() and not s.startswith("#")]
    for line in lines[1:]:
        cols = line.split(",")
        table.setdefault(cols[0], []).append((float(cols[1]), dict(zip(GEOMETRIES, map(float, cols[2:8])))))
    return {p: sorted(v, key=lambda x: x[0]) for p, v in table.items()}


def coefficient(table: dict, particle: str, e: float, geometry: str) -> float:
    def at(point):
        h = point[1]
        return max(h["AP"], h["PA"], h["ISO"]) if geometry == "WORST" else h[geometry]
    pts = table.get(particle) or []
    if not pts or e < pts[0][0]:
        return 0.0
    if e >= pts[-1][0]:
        return at(pts[-1])
    i = max(k for k in range(len(pts)) if pts[k][0] <= e)
    (ea, _), (eb, _) = pts[i], pts[i + 1]
    ha, hb = at(pts[i]), at(pts[i + 1])
    if ha > 0 and hb > 0:
        return ha * (hb / ha) ** (math.log(e / ea) / math.log(eb / ea))
    return ha + (hb - ha) * (e - ea) / (eb - ea)


class Checker:
    def __init__(self, scene: dict, rows: list[dict], expect: dict, grids: dict | None = None,
                 grid_rows: dict | None = None, conversion: dict | None = None,
                 from_spectrum: list[dict] | None = None):
        self.scene, self.rows, self.expect = scene, rows, expect
        self.conversion = conversion or {}       # таблица коэффициентов эффективной дозы
        self.from_spectrum = from_spectrum      # строки effective_dose_from_spectrum.csv (или None)
        self.grids = grids or {}                # имя -> параметры из grids.json
        self.grid_rows = grid_rows or {}        # имя -> строки <сетка>.csv
        dets = {}
        for b in scene["bodies"]:
            d = (b.get("extensions") or {}).get("JINR_detector")
            if d is not None:
                dets[d.get("name", b["id"])] = b
        self.bodies = dets
        self.materials = {m["id"]: m for m in scene["materials"]}
        self.results: list[tuple[bool, str]] = []

    # --- помощники ------------------------------------------------------------------
    def select(self, c: dict) -> list[dict]:
        return [r for r in self.rows if r["detector"] == c["detector"]
                and r["quantity"] == c.get("quantity", r["quantity"])
                and r["particle"] == c.get("particle", r["particle"])]

    def value(self, detector: str, quantity: str, particle: str) -> float | None:
        rows = [r for r in self.rows if (r["detector"], r["quantity"], r["particle"]) == (detector, quantity, particle)]
        return sum(float(r["value"]) for r in rows) if rows else None

    @staticmethod
    def in_bin(r: dict, e: float) -> bool:
        return r["bin"] != "" and float(r["e_low_MeV"]) <= e < float(r["e_high_MeV"])

    def report(self, ok: bool, text: str) -> None:
        self.results.append((ok, text))

    def label(self, c: dict) -> str:
        return "/".join(c.get(k, "*") for k in ("detector", "quantity", "particle"))

    # --- проверки -------------------------------------------------------------------
    def check_events(self) -> None:
        n = self.expect["events"]
        bad = sorted({r["events"] for r in self.rows if int(r["events"]) != n})
        self.report(not bad and bool(self.rows), "события: %d в каждой строке%s" % (n, " (а есть %s)" % bad if bad else ""))

    def fluence_through_center(self, c: dict) -> None:
        rows = [r for r in self.select({**c, "quantity": "spectrum"})]
        v_cm3 = volume_mm3(self.bodies[c["detector"]]) / 1000
        want = self.expect["events"] * (c["chord_mm"] / 10) / v_cm3
        hit = [r for r in rows if self.in_bin(r, c["energy_MeV"])]
        got = sum(float(r["value"]) for r in hit)
        others = [r["bin"] for r in rows if r not in hit and float(r["value"]) != 0]
        ok = len(hit) == 1 and close(got, want) and not others
        self.report(ok, "%s: флюенс %.10g 1/см2, по формуле N·%g мм/V = %.10g%s"
                    % (self.label({**c, "quantity": "spectrum"}), got, c["chord_mm"], want,
                       "; не ноль в бинах %s" % others if others else ""))

    def zero(self, c: dict) -> None:
        rows = self.select(c)
        bad = ["%s/%s/%s bin %s = %s" % (r["detector"], r["quantity"], r["particle"], r["bin"] or "-", r["value"])
               for r in rows if float(r["value"]) != 0 or float(r["error"]) != 0]
        self.report(bool(rows) and not bad, "%s: %d строк, все нули%s"
                    % (self.label(c), len(rows), "; не ноль: " + ", ".join(bad[:5]) if bad else ""))

    def positive(self, c: dict) -> None:
        rows = self.select(c)
        if "energy_MeV" in c:
            rows = [r for r in rows if self.in_bin(r, c["energy_MeV"])]
        total = sum(float(r["value"]) for r in rows)
        where = " в бине %g МэВ" % c["energy_MeV"] if "energy_MeV" in c else ""
        self.report(bool(rows) and total > 0, "%s%s: %.6g %s > 0"
                    % (self.label(c), where, total, rows[0]["unit"] if rows else ""))

    def dose_is_edep_over_mass(self, c: dict) -> None:
        body = self.bodies[c["detector"]]
        density = self.materials[body["material"]]["density"]           # г/см3
        mass_kg = volume_mm3(body) / 1000 * density / 1000
        particles = sorted({r["particle"] for r in self.rows
                            if r["detector"] == c["detector"] and r["quantity"] == "dose"})
        for p in particles:
            edep = self.value(c["detector"], "energy_deposit", p)
            dose = self.value(c["detector"], "dose", p)
            if edep is None:
                continue
            want = edep * MEV_TO_J / mass_kg
            self.report(close(dose, want), "%s/dose/%s: %.10g Гр, энерговыделение / масса = %.10g МэВ / %.6g кг = %.10g"
                        % (c["detector"], p, dose, edep, mass_kg, want))

    def energy_balance(self, c: dict) -> None:
        det = c["detector"]
        total = self.value(det, "energy_deposit", "all")
        brought = self.expect["events"] * c["energy_MeV"]
        parts = {r["particle"]: float(r["value"]) for r in self.rows
                 if r["detector"] == det and r["quantity"] == "energy_deposit" and r["particle"] != "all"}
        s = sum(parts.values())
        ok = total is not None and 0 <= total <= brought and s <= total * (1 + REL)
        self.report(ok, "%s: энерговыделение %.6g МэВ ≤ принесено %.6g МэВ; по частицам %s = %.6g ≤ all"
                    % (det, total or 0, brought, "+".join(parts) or "-", s))

    # --- сетки -----------------------------------------------------------------------
    def select_grid(self, c: dict) -> list[dict]:
        return [r for r in self.grid_rows.get(c["grid"], [])
                if r["quantity"] == c.get("quantity", r["quantity"]) and r["particle"] == c.get("particle", r["particle"])]

    def grid_fluence_along_line(self, c: dict) -> None:
        self._grid_line(c, "spectrum", 1.0, "флюенс", "1/см2")

    def grid_effective_dose_along_line(self, c: dict) -> None:
        h = coefficient(self.conversion, c["source_particle"], c["energy_MeV"], c["geometry"])
        self._grid_line(c, "effective_dose", h, "эффективная доза (h = %.6g пЗв·см2)" % h, "пЗв")

    def _grid_line(self, c: dict, quantity: str, factor: float, what: str, unit: str) -> None:
        """В ячейках на пути: N · путь(см) / V(см3) · factor; у спектра — весь в бине energy_MeV."""
        g, n_ev = self.grids[c["grid"]], self.expect["events"]
        n, step, half, center = g["n"], g["step_mm"], g["half_mm"], g["center_mm"]
        lo = [center[i] - half[i] for i in range(3)]
        a, start = c["axis"], c["start_mm"]
        v_cm3 = step[0] * step[1] * step[2] / 1000
        base = [int((start[i] - lo[i]) // step[i]) for i in range(3)]
        want = {}
        for k in range(n[a]):
            cell_lo = lo[a] + k * step[a]
            path_mm = max(0.0, cell_lo + step[a] - max(cell_lo, start[a]))
            if path_mm > 0:
                idx = list(base)
                idx[a] = k
                want[tuple(idx)] = n_ev * (path_mm / 10) / v_cm3 * factor
        rows = self.select_grid({**c, "quantity": quantity})
        got, stray = {}, []
        for r in rows:
            cell = (int(r["ix"]), int(r["iy"]), int(r["iz"]))
            in_bin = r["bin"] == "" or float(r["e_low_MeV"]) <= c["energy_MeV"] < float(r["e_high_MeV"])
            if cell in want and in_bin:
                got[cell] = got.get(cell, 0.0) + float(r["value"])
            else:
                stray.append("%s бин %s" % (cell, r["bin"]))
        bad = [cell for cell, w in want.items() if not close(got.get(cell, 0.0), w)]
        events = sorted({r["events"] for r in rows if int(r["events"]) != n_ev})
        ok = rows and not bad and not stray and not events and factor > 0
        self.report(bool(ok), "сетка %s: %s в %d ячейках на пути (полная ячейка %.10g %s), остальное — нули%s%s%s"
                    % (c["grid"], what, len(want), max(want.values()) if want else 0, unit,
                       "; не сошлось в %s: %s вместо %s" % (bad[0], got.get(bad[0], 0.0), want[bad[0]]) if bad else "",
                       "; лишнее: %s" % ", ".join(stray[:5]) if stray else "",
                       "; события %s" % events if events else ""))

    def grid_sum_equals_detector(self, c: dict) -> None:
        rows = self.select_grid(c)
        total = sum(float(r["value"]) for r in rows)
        det = self.value(c["detector"], c["quantity"], c["particle"])
        self.report(det is not None and bool(rows) and close(total, det),
                    "сетка %s: сумма %s/%s по %d ячейкам %.10g, у детектора %s %.10g"
                    % (c["grid"], c["quantity"], c["particle"], len(rows), total, c["detector"], det or 0))

    # --- эффективная доза --------------------------------------------------------------
    def effective_dose_through_center(self, c: dict) -> None:
        h = coefficient(self.conversion, c["source_particle"], c["energy_MeV"], c["geometry"])
        v_cm3 = volume_mm3(self.bodies[c["detector"]]) / 1000
        want = self.expect["events"] * (c["chord_mm"] / 10) / v_cm3 * h
        got = self.value(c["detector"], "effective_dose", c["particle"])
        self.report(got is not None and h > 0 and close(got, want),
                    "%s/effective_dose/%s: %.10g пЗв, по формуле N·%g мм/V·h = %.10g (h(%s, %g МэВ, %s) = %.6g пЗв·см2)"
                    % (c["detector"], c["particle"], got or 0, c["chord_mm"], want, c["source_particle"],
                       c["energy_MeV"], c["geometry"], h))

    def parts_sum_equals_all(self, c: dict) -> None:
        parts = {r["particle"]: float(r["value"]) for r in self.rows
                 if r["detector"] == c["detector"] and r["quantity"] == c["quantity"] and r["particle"] != "all"}
        total = self.value(c["detector"], c["quantity"], "all")
        self.report(total is not None and bool(parts) and close(sum(parts.values()), total),
                    "%s/%s: all = %.10g, сумма %s = %.10g"
                    % (c["detector"], c["quantity"], total or 0, "+".join(parts), sum(parts.values())))

    def effective_dose_from_spectrum_close(self, c: dict) -> None:
        if self.from_spectrum is None:
            self.report(False, "нет effective_dose_from_spectrum.csv (запускался ли effective_dose.py?)")
            return
        row = next((r for r in self.from_spectrum if r["source"] == "detector" and r["name"] == c["detector"]
                    and r["particle"] == "sum"), None)
        got = float(row["value"]) if row else None
        exact = self.value(c["detector"], "effective_dose", "all")
        ok = got is not None and exact is not None and exact > 0 and abs(got - exact) <= c["rel"] * exact
        self.report(ok, "%s: эффективная доза из спектров %.6g пЗв (%s), расчёт %.6g пЗв — расхождение %s (допуск %g %%)"
                    % (c["detector"], got or 0, row["geometry"] if row else "?", exact or 0,
                       "%.1f %%" % (100 * abs(got - exact) / exact) if ok or (got and exact) else "—", 100 * c["rel"]))

    def run(self) -> bool:
        self.check_events()
        for c in self.expect["checks"]:
            if "grid" in c and c["grid"] not in self.grids:
                self.report(False, "сетка %s: нет в grids.json или нет таблицы %s.csv (запускался ли grids.py?)"
                            % (c["grid"], c["grid"]))
                continue
            if "detector" in c and c["detector"] not in self.bodies:
                self.report(False, "%s: такого детектора нет в сцене" % c["detector"])
                continue
            getattr(self, c["check"])(c)
        return all(ok for ok, _ in self.results)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__.strip().splitlines()[2])
        return 2
    scene_path, table = Path(argv[1]), Path(argv[2])
    scene = json.loads(scene_path.read_text("utf-8"))
    expect = json.loads((scene_path.parent / "expect.json").read_text("utf-8"))
    with open(table, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    grids, grid_rows = {}, {}
    gj = table.parent / "grids.json"
    if gj.exists():
        for g in json.loads(gj.read_text("utf-8"))["grids"]:
            path = table.parent / (g["name"] + ".csv")
            if path.exists():
                grids[g["name"]] = g
                with open(path, encoding="utf-8", newline="") as f:
                    grid_rows[g["name"]] = list(csv.DictReader(f))
    conv = table.parent / "conversion_coefficients.csv"
    conversion = read_conversion(conv) if conv.exists() else {}
    fs = table.parent / "effective_dose_from_spectrum.csv"
    from_spectrum = None
    if fs.exists():
        with open(fs, encoding="utf-8", newline="") as f:
            from_spectrum = list(csv.DictReader(f))
    checker = Checker(scene, rows, expect, grids, grid_rows, conversion, from_spectrum)
    ok = checker.run()
    for good, text in checker.results:
        print("%s  %s" % ("OK  " if good else "FAIL", text))
    print("итог: %s" % ("OK" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
