"""Детекторы (задача Д): разбор JINR_detector в Scene IR и таблица счётчиков в плане Geant4."""
import copy
import json
import math

import pytest

from mcscene.backends.geant4.plan import Geant4Planner
from mcscene.model import Scene, Spectrum
from mcscene.paths import FREECAD_FIXTURES

FIX = FREECAD_FIXTURES / "13_recognizer_detectors" / "scene.json"
DOC = json.loads(FIX.read_text("utf-8"))


def scene(doc=DOC):
    return Scene.from_dict(doc)


def plan(doc=DOC):
    return Geant4Planner(scene(doc), FIX).build().plan


def with_detector(det):
    d = copy.deepcopy(DOC)
    d["bodies"][1]["extensions"] = {"JINR_detector": det}
    return d


# --- модель ------------------------------------------------------------------------------
def test_nikitas_detectors_parse():
    s = scene()
    assert [b.detector is not None for b in s.bodies] == [False, True, True]
    r50 = s.bodies[1].detector
    assert (r50.name, r50.quantities, r50.particles) == ("R50", ("energy_deposit", "dose", "spectrum"),
                                                          ("gamma", "neutron"))
    assert (r50.spectrum.min_MeV, r50.spectrum.max_MeV, r50.spectrum.bins, r50.spectrum.scale) == (1e-9, 1000.0,
                                                                                                    60, "log")
    assert s.bodies[2].detector.spectrum is None


def test_defaults_and_unknown_fields():
    det = scene(with_detector({"quantities": ["dose"], "type": "sensitive"})).bodies[1].detector
    assert det.name is None and det.particles == ("all",)          # имя — потом id тела; type пропущен


# --- бины спектра ------------------------------------------------------------------------
def test_log_edges():
    e = Spectrum(min_MeV=1e-9, max_MeV=1e3, bins=60, scale="log").edges()
    assert len(e) == 61 and e[0] == 1e-9 and e[-1] == 1e3
    ratios = [e[i + 1] / e[i] for i in range(60)]
    assert max(ratios) - min(ratios) < 1e-9                         # равные отношения: 10^(12/60)
    assert math.isclose(ratios[0], 10 ** 0.2, rel_tol=1e-12)


def test_linear_edges():
    assert Spectrum(min_MeV=0, max_MeV=10, bins=4, scale="linear").edges() == (0, 2.5, 5, 7.5, 10)


# --- таблица счётчиков ---------------------------------------------------------------------
def test_counters_table():
    dets = plan().detectors
    assert [(d.name, d.body_id, d.volume) for d in dets] == [("R50", "Sphere", "Sphere"),
                                                             ("R30", "Sphere001", "Sphere001")]
    assert [(c.quantity, c.particle, c.primitive, c.unit) for c in dets[0].counters] == [
        ("energy_deposit", "gamma", "edep_gamma", "MeV"), ("energy_deposit", "neutron", "edep_neutron", "MeV"),
        ("dose", "gamma", "dose_gamma", "Gy"), ("dose", "neutron", "dose_neutron", "Gy"),
        ("spectrum", "gamma", "spectrum_gamma", "1/cm2"), ("spectrum", "neutron", "spectrum_neutron", "1/cm2")]
    assert dets[0].spectrum.bins == 60
    assert [c.primitive for c in dets[1].counters] == ["dose_all"] and dets[1].spectrum is None


def test_default_name_and_unused_spectrum_block():
    d = with_detector({"quantities": ["dose"],
                       "spectrum": {"min_MeV": 1, "max_MeV": 2, "bins": 3, "scale": "log"}})
    det = plan(d).detectors[0]
    assert det.name == "Sphere" and det.spectrum is None               # блок без величины не нужен


def test_no_detectors_no_table():
    d = copy.deepcopy(DOC)
    for b in d["bodies"]:
        b.pop("extensions", None)
    d.pop("extensions_used")
    assert plan(d).detectors == ()


@pytest.mark.parametrize("name", ["R50", "R30"])
def test_title_mentions_body(name):
    det = next(d for d in plan().detectors if d.name == name)
    assert det.title.startswith("Детектор %s — тело " % name)


def test_summary():
    r50, r30 = plan().detectors
    assert r50.summary == ("энерговыделение, доза, спектр флюенса (60 бинов 1e-09…1000 МэВ, log); "
                           "частицы: gamma, neutron")
    assert r30.summary == "доза; все частицы"


# --- сгенерированный проект ------------------------------------------------------------------
def generate(tmp_path, doc=DOC):
    from mcscene.cli import main
    src = tmp_path / "scene.json"
    src.write_text(json.dumps(doc, ensure_ascii=False), "utf-8")
    out = tmp_path / "out"
    assert main(["generate", str(src), "-o", str(out)]) == 0
    return out


def test_generated_scoring_table(tmp_path):
    out = generate(tmp_path)
    hh = (out / "generated/GeneratedScoring.hh").read_text("utf-8")
    assert '{"R50", "Sphere", {1e-09, 1000, 60, true}, {' in hh
    assert '{"edep_gamma", g4scene::Quantity::kEnergyDeposit, "gamma"},' in hh
    assert '{"spectrum_neutron", g4scene::Quantity::kSpectrum, "neutron"},' in hh
    assert '{"R30", "Sphere001", {}, {' in hh and '{"dose_all", g4scene::Quantity::kDose, "all"},' in hh
    cc = (out / "generated/GeneratedDetectorConstruction.cc").read_text("utf-8")
    assert 'SetSensitiveDetector(LV("Sphere"), g4scene::MakeDetector(kScoring[0]));' in cc
    assert 'SetSensitiveDetector(LV("Sphere001"), g4scene::MakeDetector(kScoring[1]));' in cc
    report = json.loads((out / "report.json").read_text("utf-8"))
    assert [d["name"] for d in report["detectors"]] == ["R50", "R30"]
    assert report["detectors"][0]["spectrum"] == {"min_MeV": 1e-9, "max_MeV": 1000.0, "bins": 60, "scale": "log"}
    assert "spectrum" not in report["detectors"][1]


def test_no_detectors_empty_table(tmp_path):
    d = copy.deepcopy(DOC)
    for b in d["bodies"]:
        b.pop("extensions", None)
    d.pop("extensions_used")
    out = generate(tmp_path, d)
    hh = (out / "generated/GeneratedScoring.hh").read_text("utf-8")
    assert "inline const g4scene::ScoringTable kScoring = {\n};" in hh
    cc = (out / "generated/GeneratedDetectorConstruction.cc").read_text("utf-8")
    assert "SetSensitiveDetector" not in cc and "  ConfigureSD();" in cc
    assert "detectors" not in json.loads((out / "report.json").read_text("utf-8"))


def macro_lines(path):
    return [s for s in path.read_text("utf-8").splitlines() if s.startswith("/")]


def test_run_mac_example_source(tmp_path):
    out = generate(tmp_path)
    run = macro_lines(out / "app/run.mac")
    assert run[run.index("/run/initialize") + 1] == "/gps/particle neutron"
    assert run[-2:] == ["/run/beamOn 1000", "/control/shell python3 effective_dose.py"]   # спектры gamma, neutron
    vis = macro_lines(out / "app/vis.mac")
    assert "/gps/particle neutron" in vis and not [s for s in vis if s.startswith("/run/beamOn")]


def with_source(cmds):
    d = copy.deepcopy(DOC)
    d["extensions"] = {"JINR_source_macro": {"commands": cmds}}
    d["extensions_used"] = ["JINR_detector", "JINR_source_macro"]
    return d


def test_run_mac_from_scene(tmp_path):
    cmds = ["/gps/particle gamma", "/gps/energy 662 keV", "# цезий", "/run/beamOn 500"]
    out = generate(tmp_path, with_source(cmds))
    text = (out / "app/run.mac").read_text("utf-8")
    assert "\n".join(cmds) in text and "/run/beamOn 1000" not in text and "Пример" not in text
    vis = macro_lines(out / "app/vis.mac")
    assert "/gps/energy 662 keV" in vis and not [s for s in vis if s.startswith("/run/beamOn")]
    assert json.loads((out / "report.json").read_text("utf-8"))["source_commands"] == 4


def test_run_mac_adds_beam_on(tmp_path):
    out = generate(tmp_path, with_source(["/gps/particle proton", "/gps/energy 100 MeV"]))
    assert macro_lines(out / "app/run.mac")[-2] == "/run/beamOn 1000"
