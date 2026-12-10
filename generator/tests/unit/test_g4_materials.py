"""Свои материалы в Geant4 (этап 4.1): g4scene::Custom в коде, ожидания стенда, контрактные примеры.

Ожидаемые доли считаются здесь заново из JSON (доля / сумма долей), не из mcscene.
"""
import json
import math

import pytest

from mcscene.cli import main
from mcscene.paths import CONTRACT_V0_1, TEST_SCENES

SCENE = TEST_SCENES / "custom_materials.json"


def gen(path, out):
    assert main(["generate", str(path), "-o", str(out)]) == 0
    return out


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    return gen(SCENE, tmp_path_factory.mktemp("mats") / "p")


def read(project, rel):
    return (project / rel).read_text("utf-8")


def test_custom_material_in_cpp(project):
    cc = read(project, "generated/GeneratedDetectorConstruction.cc")
    assert '  fReg.AddMaterial("air", g4scene::Nist("G4_AIR"));  // Воздух\n' in cc
    assert ('  fReg.AddMaterial("Brick", g4scene::Custom("Brick", 1.8*g/cm3, kStateSolid, '
            'g4scene::kMassFractions, {\n      {"Ca", 0.15}, {"O", 0.5}, {"Si", 0.35},\n  }));\n') in cc
    assert "  // Кирпич — свой состав: 1.8 г/см3, твёрдое, доли по массе; источник:" in cc
    assert ('g4scene::Custom("polyethylene_atoms", 0.94*g/cm3, kStateSolid, g4scene::kAtomFractions, {\n'
            '      {"C", 0.333333}, {"H", 0.666667},\n') in cc
    assert 'g4scene::Custom("air_low", 1.19e-14*g/cm3, kStateGas,' in cc
    # базальт — 9 элементов, по 4 в строке
    assert '      {"Al", 0.14}, {"Ca", 0.05}, {"Fe", 0.05}, {"K", 0.005},\n' in cc
    assert '      {"Ti", 0.01},\n  }));' in cc


def test_body_comment_names_the_material(project):
    cc = read(project, "generated/GeneratedDetectorConstruction.cc")
    assert '// Тело "b_Brick" — «Кубик 100 мм: Кирпич»; материал: Кирпич, Brick' in cc


def test_expected_fractions_are_normalised(project):
    checks = read(project, "generated/ExpectedChecks.hh")
    doc = json.loads(SCENE.read_text("utf-8"))
    asphalt = next(m for m in doc["materials"] if m["id"] == "Asphalt_Concrete")
    total = math.fsum(c["fraction"] for c in asphalt["composition"]["components"])
    assert abs(total - 1) > 1e-6                                     # сумма в JSON не ровно 1
    first = asphalt["composition"]["components"][0]
    assert '{"Asphalt_Concrete", 2.44792, kStateSolid, false, 293.15, {{"C", %s},' % ("%.10g" % (first["fraction"] / total)) in checks
    assert '{"polyethylene_atoms", 0.94, kStateSolid, true, 293.15, {{"C", 0.333333}, {"H", 0.666667}}},' in checks
    assert checks.count("kStateSolid, ") + checks.count("kStateGas, ") == 12   # 12 своих, NIST сюда не идут
    assert '#include "G4Material.hh"' in checks


def test_harness_checks_materials_only_when_there_are_custom_ones(project, tmp_path):
    assert "== 4. Свои материалы" in read(project, "harness/check_geometry.cc")
    plain = gen(TEST_SCENES / "nested_boxes.json", tmp_path / "plain")
    assert "Свои материалы" not in read(plain, "harness/check_geometry.cc")
    assert "kMaterials" not in read(plain, "generated/ExpectedChecks.hh")


@pytest.mark.parametrize("name", ["02_nested_pipe.json", "03_boolean_wall.json"])
def test_contract_examples_with_own_steel_now_generate(tmp_path, name):
    out = gen(CONTRACT_V0_1 / "examples" / name, tmp_path / "ex")
    assert 'g4scene::Custom("steel_304", 7.93*g/cm3, kStateSolid, g4scene::kMassFractions' in \
        read(out, "generated/GeneratedDetectorConstruction.cc")


# --- температура газа (JINR_gas, задача Г) ---------------------------------------------
def test_gas_temperature_in_cpp_and_harness(project):
    cc = read(project, "generated/GeneratedDetectorConstruction.cc")
    i = cc.index('g4scene::Custom("air_low"')
    call = cc[i:cc.index("));", i) + 3]
    assert call.endswith("}, 373.15*kelvin));")                       # температура — последним аргументом
    assert "  // Разреженный воздух (около 1e-6 Па) — свой состав: 1.19e-14 г/см3, газ, доли по массе; 373.15 К" in cc
    assert "*kelvin" not in cc.replace(call, "")                        # у остальных — по умолчанию Geant4
    exp = read(project, "generated/ExpectedChecks.hh")
    assert '{"air_low", 1.19e-14, kStateGas, false, 373.15, {' in exp
    assert '{"Brick", 1.8, kStateSolid, false, 293.15, {' in exp          # без поля — комнатная, как в Geant4
    assert "m->GetTemperature() / kelvin" in read(project, "harness/check_geometry.cc")


def test_temperature_of_nist_material_is_not_used(tmp_path):
    doc = json.loads(SCENE.read_text("utf-8"))
    air = next(m for m in doc["materials"] if m["id"] == "air")
    air["extensions"] = {"JINR_gas": {"temperature_K": 77}}
    src = tmp_path / "scene.json"
    src.write_text(json.dumps(doc, ensure_ascii=False), "utf-8")
    out = gen(src, tmp_path / "p")
    codes = [d["code"] for d in json.loads(read(out, "report.json"))["diagnostics"]]
    assert "I412" in codes
    assert 'fReg.AddMaterial("air", g4scene::Nist("G4_AIR"));' in read(out, "generated/GeneratedDetectorConstruction.cc")
