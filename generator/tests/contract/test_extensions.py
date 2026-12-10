"""Расширения JINR_* в validate.py: детектор, температура газа, команды источника; E207; запятая в NIST.

Файл validate.py общий с аддоном Никиты, поэтому проверки здесь — то, что обещано
в docs/spec-materials-detector.md (разделы 2, 2а, 2б).
"""
import copy
import json

import pytest

from mcscene.io.contract import load_contract_validator
from mcscene.paths import FREECAD_FIXTURES

V = load_contract_validator()
BASE = json.loads((FREECAD_FIXTURES / "13_recognizer_detectors" / "scene.json").read_text("utf-8"))


def check(doc, tmp_path, strict=True):
    p = tmp_path / "scene.json"
    p.write_text(json.dumps(doc, ensure_ascii=False), "utf-8")
    return [(i.level, i.code) for i in V.validate_file(str(p), strict=strict) if i.level != "INFO"]


def with_detector(det, body="Sphere"):
    d = copy.deepcopy(BASE)
    b = next(b for b in d["bodies"] if b["id"] == body)
    b["extensions"] = {"JINR_detector": det}
    return d


def test_nikitas_file_is_clean(tmp_path):
    assert check(BASE, tmp_path) == []


@pytest.mark.parametrize("det, code", [
    ({"quantities": []}, "E260"),
    ({"quantities": ["energy"]}, "E260"),
    ({"quantities": ["dose", "dose"]}, "E260"),
    ({"quantities": ["dose"], "particles": []}, "E261"),
    ({"quantities": ["dose"], "particles": ["γ"]}, "E261"),
    ({"quantities": ["spectrum"]}, "E262"),
    ({"quantities": ["spectrum"], "spectrum": {"min_MeV": 10, "max_MeV": 1, "bins": 5, "scale": "log"}}, "E262"),
    ({"quantities": ["spectrum"], "spectrum": {"min_MeV": 0, "max_MeV": 1, "bins": 5, "scale": "log"}}, "E262"),
    ({"quantities": ["spectrum"], "spectrum": {"min_MeV": 0, "max_MeV": 1, "bins": 2.5, "scale": "linear"}}, "E262"),
    ({"quantities": ["spectrum"], "spectrum": {"min_MeV": 0, "max_MeV": 1, "bins": 5, "scale": "lin"}}, "E262"),
    ({"quantities": ["dose"], "name": "детектор"}, "E263"),
    ({"quantities": ["dose"], "spectrum": {"min_MeV": 1, "max_MeV": 2, "bins": 5, "scale": "log"}}, "W265"),
    ({"quantities": ["dose"], "type": "sensitive"}, "W266"),
    ({"quantities": ["dose"], "particles": ["electron"]}, "W267"),
    ({"quantities": ["effective_dose"], "conversion": {"standard": "ICRP-74"}}, "E268"),
    ({"quantities": ["effective_dose"], "conversion": {"geometry": "front"}}, "E268"),
    ({"quantities": ["dose"], "conversion": {"geometry": "AP"}}, "W269"),
], ids=lambda x: x if isinstance(x, str) else "")
def test_detector_mistakes(tmp_path, det, code):
    got = check(with_detector(det), tmp_path)
    assert ("ERROR", code) in got, got                  # strict: предупреждения тоже ошибки


def test_linear_spectrum_from_zero_is_fine(tmp_path):
    det = {"quantities": ["spectrum"], "particles": ["neutron"],
           "spectrum": {"min_MeV": 0, "max_MeV": 10, "bins": 20, "scale": "linear"}}
    assert check(with_detector(det), tmp_path) == []


def test_duplicate_detector_names(tmp_path):
    d = with_detector({"name": "R30", "quantities": ["dose"]})       # у Sphere001 уже R30
    assert ("ERROR", "E263") in check(d, tmp_path)


def test_default_name_is_body_id(tmp_path):
    d = with_detector({"quantities": ["dose"]})                      # имя по умолчанию — Sphere
    assert check(d, tmp_path) == []


def test_detector_with_children_warns(tmp_path):
    d = copy.deepcopy(BASE)
    s = next(b for b in d["bodies"] if b["id"] == "Sphere")
    s["shape"]["radius"] = 30.0
    s["verification"] = {"cad_volume": 4 / 3 * 3.141592653589793 * 30 ** 3,
                         "bbox": [[-30.0, 60.0, -30.0], [30.0, 120.0, 30.0]]}
    inner = copy.deepcopy(next(b for b in d["bodies"] if b["id"] == "Sphere001"))
    inner.pop("extensions")
    inner.update(id="Inner", parent="Sphere", transform={"translation": [0, 0, 0], "rotation": {"convention": "identity"}})
    inner["shape"]["radius"] = 5.0
    inner["verification"] = {"cad_volume": 4 / 3 * 3.141592653589793 * 125, "bbox": [[-5.0] * 3, [5.0] * 3]}
    d["bodies"].append(inner)
    got = check(d, tmp_path, strict=False)
    assert ("WARN", "W264") in got and not [c for lvl, c in got if lvl == "ERROR"], got


def test_detector_on_material_is_misplaced(tmp_path):
    d = copy.deepcopy(BASE)
    d["materials"][0]["extensions"] = {"JINR_detector": {"quantities": ["dose"]}}
    assert ("ERROR", "W266") in check(d, tmp_path)


# --- температура газа ------------------------------------------------------------------
def gas(tk, state="gas"):
    d = copy.deepcopy(BASE)
    m = next(m for m in d["materials"] if m["id"] == "mat___________")
    m["state"] = state
    m["extensions"] = {"JINR_gas": {"temperature_K": tk}}
    d["extensions_used"] = ["JINR_detector", "JINR_gas"]
    return d


def test_gas_temperature(tmp_path):
    assert check(gas(373.15), tmp_path) == []
    assert ("ERROR", "E208") in check(gas(0), tmp_path)
    assert ("ERROR", "E208") in check(gas("300"), tmp_path)
    assert ("ERROR", "W209") in check(gas(300, state="liquid"), tmp_path)


# --- команды источника -----------------------------------------------------------------
def source(cmds):
    d = copy.deepcopy(BASE)
    d["extensions"] = {"JINR_source_macro": {"commands": cmds}}
    d["extensions_used"] = ["JINR_detector", "JINR_source_macro"]
    return d


def test_source_macro(tmp_path):
    assert check(source(["/gps/particle neutron", "# комментарий", "/run/beamOn 10"]), tmp_path) == []
    assert ("ERROR", "E270") in check(source([]), tmp_path)
    assert ("ERROR", "E270") in check(source(["/gps/particle gamma", ""]), tmp_path)
    assert ("ERROR", "W271") in check(source(["gps/particle gamma"]), tmp_path)


def test_known_extensions_can_be_required(tmp_path):
    d = copy.deepcopy(BASE)
    d["extensions_required"] = ["JINR_detector"]
    assert check(d, tmp_path) == []


# --- материалы ------------------------------------------------------------------------
def test_unknown_element_e207(tmp_path):
    d = copy.deepcopy(BASE)
    m = next(m for m in d["materials"] if m["id"] == "mat___________")
    m["composition"]["components"][0]["element"] = "Xx"
    assert ("ERROR", "E207") in check(d, tmp_path)


def test_nist_name_with_comma_is_allowed(tmp_path):
    d = copy.deepcopy(BASE)
    d["materials"][2]["nist"] = "G4_1,2-DICHLOROBENZENE"
    assert check(d, tmp_path) == []


# --- сетка детекторов (JINR_scoring) ----------------------------------------------------
def scoring(grids):
    d = copy.deepcopy(BASE)
    d["extensions"] = {"JINR_scoring": {"grids": grids}}
    d["extensions_used"] = ["JINR_detector", "JINR_scoring"]
    return d


GOOD_GRID = {"name": "hall", "step_mm": [100, 100, 50], "quantities": ["energy_deposit", "dose"]}


def test_grid_ok(tmp_path):
    assert check(scoring([GOOD_GRID]), tmp_path) == []
    full = dict(GOOD_GRID, region={"center": [0, 90, 0], "size": [300, 200, 100]},
                quantities=["dose", "spectrum"], particles=["gamma", "neutron"],
                spectrum={"min_MeV": 1e-9, "max_MeV": 1e3, "bins": 24, "scale": "log"})
    assert check(scoring([full, {"step_mm": [10, 10, 10], "quantities": ["dose"]}]), tmp_path) == []


@pytest.mark.parametrize("grid, code", [
    ({"step_mm": [100, 100], "quantities": ["dose"]}, "E282"),
    ({"step_mm": [100, 0, 100], "quantities": ["dose"]}, "E282"),
    ({"step_mm": 100, "quantities": ["dose"]}, "E282"),
    ({"step_mm": [1, 1, 1], "quantities": ["dose"], "region": {"size": [10, -1, 10]}}, "E283"),
    ({"step_mm": [1, 1, 1], "quantities": ["dose"], "region": {"center": [0, 0], "size": [1, 1, 1]}}, "E283"),
    ({"step_mm": [1, 1, 1], "quantities": []}, "E284"),
    ({"step_mm": [1, 1, 1], "quantities": ["ambient_dose"]}, "E284"),
    ({"step_mm": [1, 1, 1], "quantities": ["effective_dose"], "conversion": {"geometry": "iso"}}, "E287"),
    ({"step_mm": [1, 1, 1], "quantities": ["dose"], "conversion": {"geometry": "ISO"}}, "W289"),
    ({"step_mm": [1, 1, 1], "quantities": ["dose"], "particles": []}, "E285"),
    ({"step_mm": [1, 1, 1], "quantities": ["spectrum"]}, "E286"),
    ({"step_mm": [1, 1, 1], "quantities": ["dose"], "spectrum": {"min_MeV": 1, "max_MeV": 2, "bins": 2, "scale": "log"}},
     "W288"),
    ({"step_mm": [1, 1, 1], "quantities": ["dose"], "name": "сетка"}, "E281"),
    ({"step_mm": [1, 1, 1], "quantities": ["dose"], "voxels": [10, 10, 10]}, "W266"),
], ids=lambda x: x if isinstance(x, str) else "")
def test_grid_mistakes(tmp_path, grid, code):
    got = check(scoring([grid]), tmp_path)
    assert ("ERROR", code) in got, got


def test_grid_names_unique_and_list_not_empty(tmp_path):
    assert ("ERROR", "E281") in check(scoring([GOOD_GRID, GOOD_GRID]), tmp_path)
    assert ("ERROR", "E280") in check(scoring([]), tmp_path)


def test_scoring_on_body_is_misplaced(tmp_path):
    d = copy.deepcopy(BASE)
    d["bodies"][0]["extensions"] = {"JINR_scoring": {"grids": [GOOD_GRID]}}
    d["extensions_used"] = ["JINR_detector", "JINR_scoring"]
    assert ("ERROR", "W266") in check(d, tmp_path)


def test_effective_dose_ok(tmp_path):
    assert check(with_detector({"quantities": ["effective_dose"]}), tmp_path) == []          # по умолчанию WORST
    det = {"quantities": ["dose", "effective_dose"], "particles": ["gamma", "neutron"],
           "conversion": {"standard": "ICRP-116", "geometry": "ISO"}}
    assert check(with_detector(det), tmp_path) == []
    grid = {"step_mm": [100, 100, 100], "quantities": ["effective_dose"], "conversion": {"geometry": "AP"}}
    assert check(scoring([grid]), tmp_path) == []
