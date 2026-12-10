"""tools/check_detectors.py (А5): проверки detectors.csv по сценам tests/physics с известным ответом.

Настоящий detectors.csv пишет Geant4 (tools/e2e.sh, часть 6). Здесь — таблицы, собранные
по формулам: правильная проходит, испорченная — нет. Так проверяется сама проверка.
"""
import copy
import csv
import importlib.util
import json
import math

import pytest

from mcscene.cli import main as mcscene
from mcscene.model import Scene
from mcscene.paths import REPO

PHYSICS = REPO / "tests" / "physics"
spec = importlib.util.spec_from_file_location("check_detectors", REPO / "tools" / "check_detectors.py")
cd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cd)


def load(name):
    p = PHYSICS / name
    return json.loads((p / "scene.json").read_text("utf-8")), json.loads((p / "expect.json").read_text("utf-8"))


def table(scene, events, values):
    """Строки как в WriteCsv: values[(детектор, величина, частица)] — число или список по бинам."""
    rows = []
    for b in Scene.from_dict(scene).bodies:
        d = b.detector
        if d is None:
            continue
        name = d.name or b.id
        for q in d.quantities:
            for p in d.particles:
                v = values.get((name, q, p), 0.0)
                if q == "spectrum":
                    e = d.spectrum.edges()
                    vs = v if isinstance(v, list) else [0.0] * d.spectrum.bins
                    for k in range(d.spectrum.bins):
                        rows.append(dict(detector=name, quantity=q, particle=p, bin=str(k), e_low_MeV=repr(e[k]),
                                         e_high_MeV=repr(e[k + 1]), value=repr(vs[k]), error="0", unit="1/cm2",
                                         events=str(events)))
                else:
                    rows.append(dict(detector=name, quantity=q, particle=p, bin="", e_low_MeV="", e_high_MeV="",
                                     value=repr(v), error="0", unit={"energy_deposit": "MeV", "dose": "Gy", "effective_dose": "pSv"}[q],
                                     events=str(events)))
    return rows


GRIDS = {}


def grids_of(name):
    """Параметры сеток — из настоящего app/grids.json, который пишет генератор."""
    if name not in GRIDS:
        import tempfile
        from pathlib import Path
        out = Path(tempfile.mkdtemp()) / name
        assert mcscene(["generate", str(PHYSICS / name / "scene.json"), "-o", str(out)]) == 0
        GRIDS[name] = {g["name"]: g for g in json.loads((out / "app/grids.json").read_text("utf-8"))["grids"]}
    return GRIDS[name]


def grid_row(g, cell, q, value, events):
    ix, iy, iz = cell
    nx, ny, nz = g["n"]
    return dict(ix=str(ix), iy=str(iy), iz=str(iz), cell=str((ix * ny + iy) * nz + iz), quantity=q["quantity"],
                particle=q["particle"], bin=str(q.get("bin", "")),
                e_low_MeV=repr(q["e_low_MeV"]) if "e_low_MeV" in q else "",
                e_high_MeV=repr(q["e_high_MeV"]) if "e_high_MeV" in q else "", value=repr(value), error="0", unit=q["unit"],
                events=str(events))


CONV = cd.read_conversion(REPO / "cpp" / "g4scene" / "data" / "conversion_coefficients.csv")
H_GEANTINO = 4.0          # тестовая таблица: 2·(10/2)^(ln 2 / ln 5) при 2 МэВ, AP


def run(scene, rows, expect, grid_rows=None, name=None, from_spectrum=None):
    grids = grids_of(name) if name else {}
    c = cd.Checker(scene, rows, expect, grids, grid_rows or {}, CONV, from_spectrum)
    return c.run(), c.results


def test_test_table_coefficient():
    assert math.isclose(cd.coefficient(CONV, "geantino", 2.0, "AP"), H_GEANTINO, rel_tol=1e-12)
    assert cd.coefficient(CONV, "geantino", 0.5, "AP") == 0 and cd.coefficient(CONV, "muon", 1, "AP") == 0


# --- джеантино через шар ------------------------------------------------------------
def geantino_rows(scene, fluence=None):
    v_cm3 = 4 / 3 * math.pi * 50 ** 3 / 1000
    f = 1000 * 10 / v_cm3 if fluence is None else fluence             # N · 2R(см) / V
    return table(scene, 1000, {("D", "spectrum", "all"): [0, 0, f, 0],   # 2 МэВ — бин 2 (1…3.16)
                               ("D", "effective_dose", "all"): 1000 * 10 / v_cm3 * H_GEANTINO})


def geantino_grid(factor=1.0, extra=None, edose_factor=1.0):
    """Сетка hall 6 × 5 × 5, шаг 120 × 100 × 100: источник в (−250, 0, 0) — ячейка x 0 (−360…−240), y 2, z 2.
    Путь в ячейке 0 — 10 мм, в ячейках 1–5 — по 120 мм; объём ячейки 1200 см³."""
    g = grids_of("geantino_sphere")["hall"]
    assert g["n"] == [6, 5, 5]
    q2 = next(q for q in g["quantities"] if q.get("bin") == 2)
    qe = next(q for q in g["quantities"] if q["quantity"] == "effective_dose")
    rows = [grid_row(g, (0, 2, 2), q2, 1000 * 1.0 / 1200 * factor, 1000)]
    rows += [grid_row(g, (k, 2, 2), q2, 1000 * 12.0 / 1200, 1000) for k in range(1, 6)]
    rows += [grid_row(g, (0, 2, 2), qe, 1000 * 1.0 / 1200 * H_GEANTINO, 1000)]
    rows += [grid_row(g, (k, 2, 2), qe, 1000 * 12.0 / 1200 * H_GEANTINO * edose_factor, 1000) for k in range(1, 6)]
    if extra:
        rows.append(grid_row(g, extra[0], next(q for q in g["quantities"] if q.get("bin") == extra[1]), 0.5, 1000))
    return {"hall": rows}


def test_geantino_exact_answer_passes():
    scene, expect = load("geantino_sphere")
    ok, results = run(scene, geantino_rows(scene), expect, geantino_grid(), "geantino_sphere")
    assert ok, results
    assert len(results) == 8


@pytest.mark.parametrize("kw, which", [(dict(factor=1.001), 5), (dict(extra=((3, 2, 2), 1)), 5),
                                       (dict(extra=((3, 1, 2), 2)), 5), (dict(edose_factor=1.001), 7)])
def test_geantino_grid_spoiled_fails(kw, which):
    scene, expect = load("geantino_sphere")
    ok, results = run(scene, geantino_rows(scene), expect, geantino_grid(**kw), "geantino_sphere")
    assert not ok and not results[which][0], results


def test_geantino_effective_dose_spoiled_fails():
    scene, expect = load("geantino_sphere")
    rows = geantino_rows(scene)
    for r in rows:
        if r["quantity"] == "effective_dose":
            r["value"] = repr(float(r["value"]) * 1.001)
    ok, results = run(scene, rows, expect, geantino_grid(), "geantino_sphere")
    assert not ok and not results[6][0], results


def test_missing_grid_table_fails():
    scene, expect = load("geantino_sphere")
    ok, results = run(scene, geantino_rows(scene), expect, {}, None)
    assert not ok and "grids.py" in results[5][1]


@pytest.mark.parametrize("spoil", ["fluence", "bin", "edep", "side", "events"])
def test_geantino_spoiled_fails(spoil):
    scene, expect = load("geantino_sphere")
    f = 1000 * 10 / (4 / 3 * math.pi * 125)
    if spoil == "fluence":
        rows = geantino_rows(scene, f * (1 + 1e-6))
    elif spoil == "bin":
        rows = table(scene, 1000, {("D", "spectrum", "all"): [0, f, 0, 0]})
    else:
        rows = geantino_rows(scene)
        key = {"edep": ("D", "energy_deposit"), "side": ("Side", "spectrum")}.get(spoil)
        for r in rows:
            if key and (r["detector"], r["quantity"]) == key:
                r["value"] = "1e-6"
                break
            if spoil == "events":
                r["events"] = "999"
                break
    ok, results = run(scene, rows, expect, geantino_grid(), "geantino_sphere")
    assert not ok, results


# --- гамма в воде -------------------------------------------------------------------
def water_rows(scene, dose_factor=1.0, neutron=0.0, edep_all=900.0, edose_all=50.0):
    mass = 4 / 3 * math.pi * 50 ** 3 / 1000 * 1.0 / 1000               # кг
    edep = {"all": edep_all, "gamma": 3.0, "e-": edep_all - 3.0, "neutron": neutron}
    vals = {}
    for p, e in edep.items():
        vals[("W", "energy_deposit", p)] = e
        vals[("W", "dose", p)] = e * 1.602176634e-13 / mass * dose_factor
    vals.update({("W", "effective_dose", "all"): edose_all, ("W", "effective_dose", "gamma"): 10.0,
                 ("W", "effective_dose", "e-"): 40.0})
    spec = [0.0] * 25
    spec[16] = 12.5                                                    # 1 МэВ — бин 16
    vals[("W", "spectrum", "gamma")] = spec
    vals[("W", "spectrum", "all")] = spec
    return table(scene, 2000, vals)


def water_grid(total=900.0):
    """Энерговыделение по ячейкам сетки: в сумме — как у шара W."""
    g = grids_of("gamma_water")["hall"]
    q = g["quantities"][0]
    return {"hall": [grid_row(g, (3, 2, 2), q, total * 0.75, 2000), grid_row(g, (2, 2, 2), q, total * 0.25, 2000)]}


def from_spectrum(value):
    return [{"source": "detector", "name": "W", "cell": "", "particle": "sum", "value": repr(value), "unit": "pSv",
             "geometry": "WORST"}]


def test_water_passes():
    scene, expect = load("gamma_water")
    ok, results = run(scene, water_rows(scene), expect, water_grid(), "gamma_water", from_spectrum(47.0))
    assert ok, results


@pytest.mark.parametrize("edose_all, spectrum, which", [(50.001, 47.0, -2), (50.0, 39.0, -1), (50.0, None, -1)])
def test_water_effective_dose_spoiled_fails(edose_all, spectrum, which):
    scene, expect = load("gamma_water")
    fs = None if spectrum is None else from_spectrum(spectrum)
    ok, results = run(scene, water_rows(scene, edose_all=edose_all), expect, water_grid(), "gamma_water", fs)
    assert not ok and not results[which][0], results


@pytest.mark.parametrize("kw", [dict(dose_factor=1 + 1e-6), dict(neutron=0.5), dict(edep_all=2001.0),
                                dict(edep_all=0.0)])
def test_water_spoiled_fails(kw):
    scene, expect = load("gamma_water")
    ok, results = run(scene, water_rows(scene, **kw), expect, water_grid(kw.get("edep_all", 900.0)), "gamma_water",
                      from_spectrum(47.0))
    assert not ok, results


def test_water_grid_sum_mismatch_fails():
    scene, expect = load("gamma_water")
    ok, results = run(scene, water_rows(scene), expect, water_grid(900.0 * (1 + 1e-6)), "gamma_water",
                      from_spectrum(47.0))
    assert not ok and not results[-4][0], results


def test_unknown_detector_fails():
    scene, expect = load("geantino_sphere")
    expect = copy.deepcopy(expect)
    expect["checks"].append({"check": "zero", "detector": "Nope"})
    ok, _ = run(scene, geantino_rows(scene), expect, geantino_grid(), "geantino_sphere")
    assert not ok


# --- сцены генерируются, источник — из сцены -----------------------------------------
@pytest.mark.parametrize("name", ["geantino_sphere", "gamma_water"])
def test_physics_scene_generates(tmp_path, name):
    out = tmp_path / name
    assert mcscene(["generate", str(PHYSICS / name / "scene.json"), "-o", str(out)]) == 0
    run_mac = [s for s in (out / "app/run.mac").read_text("utf-8").splitlines() if s.startswith("/")]
    assert run_mac.count("/run/initialize") == 1 and sum(s.startswith("/run/beamOn") for s in run_mac) == 1
    beam = next(i for i, s in enumerate(run_mac) if s.startswith("/run/beamOn"))
    assert run_mac[beam + 1:beam + 3] == ["/score/dumpAllQuantitiesToFile hall hall.raw.csv",
                                          "/control/shell python3 grids.py"]
    assert (run_mac[beam + 3:] == ["/control/shell python3 effective_dose.py"]) == (name == "gamma_water")
    assert run_mac.index("/score/create/boxMesh hall") < run_mac.index("/gps/direction 1 0 0") < beam


# --- grids.py: файл Geant4 -> таблицы --------------------------------------------------
def raw_dump(g, values, events_per_cell=None):
    """Как пишет Geant4 (/score/dumpAllQuantitiesToFile, формат csv): по блоку на величину,
    строка на каждую ячейку: ix, iy, iz, сумма, сумма квадратов, число событий с вкладом."""
    lines = ["# mesh name: %s" % g["name"]]
    nx, ny, nz = g["n"]
    for q in sorted(g["quantities"], key=lambda q: q["primitive"]):        # std::map — по алфавиту
        lines += ["# primitive scorer name: %s" % q["primitive"],
                  "# iX, iY, iZ, total(value) [%s], total(val^2), entry" % q["unit"]]
        for ix in range(nx):
            for iy in range(ny):
                for iz in range(nz):
                    v = values.get((q["primitive"], (ix, iy, iz)), 0.0)
                    lines.append("%d,%d,%d,%r,%r,%d" % (ix, iy, iz, v, v * v / 4 if v else 0.0, 4 if v else 0))
    return "\n".join(lines) + "\n"


def run_grids_py(tmp_path, name, values, events):
    import shutil
    import subprocess
    import sys
    out = tmp_path / "project"
    assert mcscene(["generate", str(PHYSICS / name / "scene.json"), "-o", str(out)]) == 0
    build = tmp_path / "build"
    build.mkdir()
    for f in ("grids.json", "grids.py"):
        shutil.copy(out / "app" / f, build / f)
    g = json.loads((build / "grids.json").read_text("utf-8"))["grids"][0]
    (build / g["raw_file"]).write_text(raw_dump(g, values), "utf-8")
    (build / "run.json").write_text('{"events": %d}\n' % events, "utf-8")
    r = subprocess.run([sys.executable, "grids.py"], cwd=build, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return build, g


def test_grids_py_spectrum_table_feeds_the_check(tmp_path):
    g = grids_of("geantino_sphere")["hall"]
    prim = next(q["primitive"] for q in g["quantities"] if q.get("bin") == 2)
    values = {(prim, (0, 2, 2)): 1000 / 1200}
    values.update({(prim, (k, 2, 2)): 10.0 for k in range(1, 6)})
    build, g = run_grids_py(tmp_path, "geantino_sphere", values, 1000)
    rows = list(csv.DictReader(open(build / "hall.csv", encoding="utf-8")))
    assert len(rows) == 6 and {r["particle"] for r in rows} == {"all"} and {r["bin"] for r in rows} == {"2"}
    rows += geantino_grid()["hall"][6:]                                    # эффективная доза — как из расчёта
    assert rows[0]["cell"] == str((0 * 5 + 2) * 5 + 2) and rows[0]["unit"] == "1/cm2" and rows[0]["events"] == "1000"
    # погрешность: 4 события по v/4 из 1000 -> sqrt(v²/4 - v²/1000)
    v = 10.0
    assert math.isclose(float(rows[1]["error"]), math.sqrt(v * v / 4 - v * v / 1000), rel_tol=1e-9)
    assert not list(build.glob("hall_spectrum*.csv"))                     # спектр — только в общей таблице
    scene, expect = load("geantino_sphere")
    c = cd.Checker(scene, geantino_rows(scene), expect, {"hall": g}, {"hall": rows}, CONV)
    assert c.run(), c.results


def test_grids_py_writes_dose_csv_order(tmp_path):
    g = grids_of("gamma_water")["hall"]
    nx, ny, nz = g["n"]
    prim = g["quantities"][0]["primitive"]
    values = {(prim, (ix, iy, iz)): float(1 + (ix * ny + iy) * nz + iz)       # значение = номер ячейки + 1
              for ix in range(nx) for iy in range(ny) for iz in range(nz)}
    build, _ = run_grids_py(tmp_path, "gamma_water", values, 2000)
    lines = (build / "hall_energy_deposit_all.csv").read_text("utf-8").split()
    assert len(lines) == nx * ny * nz and [float(x) for x in lines] == [float(i + 1) for i in range(nx * ny * nz)]


def test_grids_py_without_raw_file_says_so(tmp_path):
    import shutil
    import subprocess
    import sys
    out = tmp_path / "p"
    assert mcscene(["generate", str(PHYSICS / "gamma_water" / "scene.json"), "-o", str(out)]) == 0
    shutil.copy(out / "app/grids.json", tmp_path / "grids.json")
    shutil.copy(out / "app/grids.py", tmp_path / "grids.py")
    r = subprocess.run([sys.executable, "grids.py"], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 1 and "hall.raw.csv" in r.stdout


# --- effective_dose.py: эффективная доза из спектров ---------------------------------------
def test_effective_dose_script(tmp_path):
    import shutil
    import subprocess
    import sys
    out = tmp_path / "p"
    assert mcscene(["generate", str(PHYSICS / "gamma_water" / "scene.json"), "-o", str(out)]) == 0
    build = tmp_path / "b"
    build.mkdir()
    shutil.copy(out / "app/effective_dose.py", build)
    shutil.copy(REPO / "cpp/g4scene/data/conversion_coefficients.csv", build)
    head = "detector,quantity,particle,bin,e_low_MeV,e_high_MeV,value,error,unit,events\n"
    body = ("W,spectrum,gamma,0,0.1,1,2.0,0,1/cm2,10\n"          # 2 /см² гамм в бине 0.1…1 МэВ
            "W,spectrum,e-,0,1,10,0.5,0,1/cm2,10\n"              # 0.5 /см² электронов в 1…10 МэВ
            "W,spectrum,all,0,0.1,1,9.0,0,1/cm2,10\n"            # all не пересчитывается
            "W,dose,gamma,,,,1,0,Gy,10\n")
    (build / "detectors.csv").write_text(head + body, "utf-8")
    r = subprocess.run([sys.executable, "effective_dose.py", "ISO"], cwd=build, capture_output=True, text=True)
    assert r.returncode == 0 and "ТЕСТОВАЯ" in r.stdout, r.stdout + r.stderr
    rows = {(x["name"], x["particle"]): float(x["value"])
            for x in csv.DictReader(open(build / "effective_dose_from_spectrum.csv", encoding="utf-8"))}
    g = 2.0 * cd.coefficient(CONV, "gamma", math.sqrt(0.1), "ISO")
    e = 0.5 * cd.coefficient(CONV, "e-", math.sqrt(10.0), "ISO")
    assert math.isclose(rows[("W", "gamma")], g, rel_tol=1e-9) and math.isclose(rows[("W", "e-")], e, rel_tol=1e-9)
    assert math.isclose(rows[("W", "sum")], g + e, rel_tol=1e-9) and ("W", "all") not in rows
