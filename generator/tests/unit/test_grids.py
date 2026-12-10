"""Сетки детекторов (задача В): план (ячейки, шаг, мир под сетку), команды в run.mac, grids.json."""
import copy
import json

import pytest

from mcscene.backends.geant4.plan import Geant4Planner
from mcscene.cli import main
from mcscene.model import Scene
from mcscene.paths import FREECAD_FIXTURES

FIX = FREECAD_FIXTURES / "13_recognizer_detectors" / "scene.json"
DOC = json.loads(FIX.read_text("utf-8"))


def with_grids(*grids):
    d = copy.deepcopy(DOC)
    d["extensions"] = {"JINR_scoring": {"grids": list(grids)}}
    d["extensions_used"] = ["JINR_detector", "JINR_scoring"]
    return d


def build(doc):
    return Geant4Planner(Scene.from_dict(doc), FIX).build()


def plan(doc):
    return build(doc).plan


def test_no_grids_world_unchanged():
    p = plan(DOC)
    assert p.grids == () and p.world.note == ""


def test_whole_world_grid_keeps_step_and_grows_world():
    base = plan(DOC).world.half_size
    p = plan(with_grids({"name": "hall", "step_mm": [100, 100, 100], "quantities": ["dose"]}))
    g = p.grids[0]
    assert g.step == (100.0, 100.0, 100.0) and g.whole_world and g.center == (0.0, 0.0, 0.0)
    for i in range(3):
        assert g.n[i] * 100 >= 2 * base[i] > (g.n[i] - 1) * 100       # целое число шагов, покрывает мир
        assert g.half[i] == g.n[i] * 50
        assert p.world.half_size[i] == max(base[i], g.half[i] + 1)      # мир больше сетки на 1 мм
    assert p.world.note == "расширен под сетку hall"
    assert [q.primitive for q in g.quantities] == ["dose_all"]


def test_region_grid():
    p = plan(with_grids({"name": "box", "step_mm": [10, 20, 30], "quantities": ["energy_deposit"],
                         "particles": ["gamma", "neutron"], "region": {"center": [0, 90, 0], "size": [95, 40, 60]}}))
    g = p.grids[0]
    assert g.n == (10, 2, 2) and g.half == (50.0, 20.0, 30.0) and g.center == (0.0, 90.0, 0.0)
    assert [q.primitive for q in g.quantities] == ["edep_gamma", "edep_neutron"]
    assert g.summary.startswith("10 × 2 × 2 = 40 ячеек по 10 × 20 × 30 мм, центр (0, 90, 0) мм; энерговыделение")


def test_spectrum_quantities_one_per_bin():
    g = plan(with_grids({"step_mm": [100, 100, 100], "quantities": ["dose", "spectrum"], "particles": ["gamma"],
                         "spectrum": {"min_MeV": 1e-9, "max_MeV": 1e3, "bins": 12, "scale": "log"}})).grids[0]
    assert g.name == "grid1"
    spec = [q for q in g.quantities if q.quantity == "spectrum"]
    assert [q.primitive for q in spec[:2]] == ["spectrum_gamma_00", "spectrum_gamma_01"] and len(spec) == 12
    assert spec[0].e_low == 1e-9 and spec[-1].e_high == 1e3 and spec[1].e_low == spec[0].e_high == 1e-8
    assert "спектр флюенса (12 бинов 1e-09…1000 МэВ, log)" in g.summary


def test_big_grid_warns():
    r = build(with_grids({"name": "fine", "step_mm": [0.2, 0.2, 0.2], "quantities": ["dose"]}))
    assert "W370" in [d.code for d in r.diagnostics]


def test_run_mac_and_grids_json(tmp_path):
    src = tmp_path / "scene.json"
    src.write_text(json.dumps(with_grids(
        {"name": "hall", "step_mm": [100, 100, 100], "quantities": ["energy_deposit", "spectrum"],
         "particles": ["all", "gamma"], "spectrum": {"min_MeV": 0.1, "max_MeV": 10, "bins": 2, "scale": "log"}}),
        ensure_ascii=False), "utf-8")
    out = tmp_path / "out"
    assert main(["generate", str(src), "-o", str(out)]) == 0
    mac = [s for s in (out / "app/run.mac").read_text("utf-8").splitlines() if s.startswith("/")]
    i = mac.index("/score/create/boxMesh hall")
    assert mac[i - 1] == "/run/initialize"
    assert mac[i + 3] == "/score/mesh/translate/xyz 0 0 0 mm"
    assert mac[i + 4:i + 12] == [
        "/score/quantity/energyDeposit edep_all MeV",
        "/score/quantity/energyDeposit edep_gamma MeV",
        "/score/filter/particle f_edep_gamma gamma",
        "/score/quantity/cellFlux spectrum_all_0 percm2",
        "/score/filter/kineticEnergy f_spectrum_all_0 0.1 1 MeV",
        "/score/quantity/cellFlux spectrum_all_1 percm2",
        "/score/filter/kineticEnergy f_spectrum_all_1 1 10 MeV",
        "/score/quantity/cellFlux spectrum_gamma_0 percm2"]
    assert "/score/filter/particleWithKineticEnergy f_spectrum_gamma_1 1 10 MeV gamma" in mac
    assert mac[-4:] == ["/run/beamOn 1000", "/score/dumpAllQuantitiesToFile hall hall.raw.csv",
                        "/control/shell python3 grids.py", "/control/shell python3 effective_dose.py"]
    gj = json.loads((out / "app/grids.json").read_text("utf-8"))
    g = gj["grids"][0]
    assert gj["order"] == "x*ny*nz + y*nz + z" and g["raw_file"] == "hall.raw.csv"
    assert [q["primitive"] for q in g["quantities"]] == ["edep_all", "edep_gamma", "spectrum_all_0", "spectrum_all_1",
                                                         "spectrum_gamma_0", "spectrum_gamma_1"]
    assert g["quantities"][2] == {"primitive": "spectrum_all_0", "quantity": "spectrum", "particle": "all",
                                  "unit": "1/cm2", "bin": 0, "e_low_MeV": 0.1, "e_high_MeV": 1.0}
    cc = (out / "generated/GeneratedDetectorConstruction.cc").read_text("utf-8")
    assert "запас 10 %; расширен под сетку hall" in cc
    assert "G4ScoringManager::GetScoringManager();" in (out / "app/main.cc").read_text("utf-8")
    assert json.loads((out / "report.json").read_text("utf-8"))["grids"][0]["name"] == "hall"


def test_no_grids_no_score_commands(tmp_path):
    out = tmp_path / "out"
    assert main(["generate", str(FIX), "-o", str(out)]) == 0
    assert "/score/" not in (out / "app/run.mac").read_text("utf-8")
    assert json.loads((out / "app/grids.json").read_text("utf-8"))["grids"] == []


def test_effective_dose_in_grid_and_detector(tmp_path):
    d = with_grids({"name": "hall", "step_mm": [100, 100, 100], "quantities": ["effective_dose"],
                    "particles": ["all", "neutron"], "conversion": {"geometry": "AP"}})
    d["bodies"][2]["extensions"]["JINR_detector"] = {"name": "R30", "quantities": ["dose", "effective_dose"]}
    src = tmp_path / "scene.json"
    src.write_text(json.dumps(d, ensure_ascii=False), "utf-8")
    out = tmp_path / "out"
    assert main(["generate", str(src), "-o", str(out)]) == 0
    mac = [s for s in (out / "app/run.mac").read_text("utf-8").splitlines() if s.startswith("/")]
    i = mac.index("/score/create/boxMesh hall")
    assert mac[i + 4:i + 8] == ["/mcscene/score/effectiveDose edose_all AP",
                                "/mcscene/score/effectiveDose edose_neutron AP",
                                "/score/filter/particle f_edose_neutron neutron", "/score/close"]
    q = json.loads((out / "app/grids.json").read_text("utf-8"))["grids"][0]["quantities"][0]
    assert q == {"primitive": "edose_all", "quantity": "effective_dose", "particle": "all", "unit": "pSv",
                 "standard": "ICRP-116", "geometry": "AP"}
    hh = (out / "generated/GeneratedScoring.hh").read_text("utf-8")
    assert '{"edose_all", g4scene::Quantity::kEffectiveDose, "all"},\n    }, "WORST"},' in hh     # по умолчанию WORST
    assert "эффективная доза (ICRP-116, WORST)" in hh
    assert "эффективная доза (ICRP-116, AP)" in (out / "app/run.mac").read_text("utf-8")
