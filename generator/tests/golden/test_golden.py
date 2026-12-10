"""Golden-тесты: сгенерированный проект сравнивается с эталонными файлами.

Эталоны лежат в tests/golden/<сцена>/geant4/ — ровно то, что пишет
mcscene generate, кроме копии g4scene/ (её проверяет свой тест и её тесты в C++).

Любое изменение генератора, которое меняет вывод, уронит этот тест. Если
изменение намеренное, обновите эталоны и посмотрите разницу глазами:

    UPDATE_GOLDEN=1 pytest tests/golden
    git diff tests/golden          # прочитать перед коммитом!
"""
import difflib
import os
from pathlib import Path

import pytest

from mcscene.cli import main
from mcscene.paths import FREECAD_FIXTURES, REPO, TEST_SCENES

GOLDEN = Path(__file__).resolve().parent
UPDATE = os.environ.get("UPDATE_GOLDEN") == "1"

SCENES = {
    "box_in_world": TEST_SCENES / "box_in_world.json",
    "nested_boxes": TEST_SCENES / "nested_boxes.json",
    "rotated_box": TEST_SCENES / "rotated_box.json",
    "rotation_trap": TEST_SCENES / "rotation_trap.json",
    "box_rot30x_45z": TEST_SCENES / "box_rot30x_45z.json",
    "box_rot30x_45z_matrix": TEST_SCENES / "box_rot30x_45z_matrix.json",
    "cylinder_rot": TEST_SCENES / "cylinder_rot.json",
    "tube": TEST_SCENES / "tube.json",
    "spheres": TEST_SCENES / "spheres.json",
    "cones": TEST_SCENES / "cones.json",
    "torus_ball": TEST_SCENES / "torus_ball.json",
    "boolean_wall": TEST_SCENES / "boolean_wall.json",
    "booleans": TEST_SCENES / "booleans.json",
    "custom_materials": TEST_SCENES / "custom_materials.json",
    "01_kub": FREECAD_FIXTURES / "01_kub" / "scene.json",
    "02_box_20x40x70": FREECAD_FIXTURES / "02_box_20x40x70" / "scene.json",
    "03_box_rotated": FREECAD_FIXTURES / "03_box_rotated" / "scene.json",
    "04_cylinder_y90": FREECAD_FIXTURES / "04_cylinder_y90" / "scene.json",
    "05_sphere": FREECAD_FIXTURES / "05_sphere" / "scene.json",
    "06_cone": FREECAD_FIXTURES / "06_cone" / "scene.json",
    "07_torus": FREECAD_FIXTURES / "07_torus" / "scene.json",
    "08_pipe_vacuum": FREECAD_FIXTURES / "08_pipe_vacuum" / "scene.json",
    "09_recognizer_cone": FREECAD_FIXTURES / "09_recognizer_cone" / "scene.json",
    "10_recognizer_cylinder": FREECAD_FIXTURES / "10_recognizer_cylinder" / "scene.json",
    "11_recognizer_sphere": FREECAD_FIXTURES / "11_recognizer_sphere" / "scene.json",
    "12_recognizer_pocket": FREECAD_FIXTURES / "12_recognizer_pocket" / "scene.json",
    "13_recognizer_detectors": FREECAD_FIXTURES / "13_recognizer_detectors" / "scene.json",
    "physics_geantino_sphere": REPO / "tests" / "physics" / "geantino_sphere" / "scene.json",
    "physics_gamma_water": REPO / "tests" / "physics" / "gamma_water" / "scene.json",
}


def _files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in sorted(root.rglob("*"))
            if p.is_file() and not p.relative_to(root).as_posix().startswith(("g4scene/", "build/"))}


@pytest.mark.parametrize("name", sorted(SCENES))
def test_generated_project_matches_golden(name, tmp_path):
    out = tmp_path / name
    assert main(["generate", str(SCENES[name]), "-o", str(out)]) == 0
    got = _files(out)
    golden_dir = GOLDEN / name / "geant4"

    if UPDATE:
        if golden_dir.exists():
            for old in sorted(golden_dir.rglob("*"), reverse=True):
                old.unlink() if old.is_file() else old.rmdir()
        for rel, data in got.items():
            (golden_dir / rel).parent.mkdir(parents=True, exist_ok=True)
            (golden_dir / rel).write_bytes(data)
        pytest.skip("эталоны %s обновлены — посмотрите git diff tests/golden" % name)

    assert golden_dir.is_dir(), "нет эталонов для %s: запустите UPDATE_GOLDEN=1 pytest tests/golden" % name
    want = _files(golden_dir)
    assert sorted(got) == sorted(want), "набор файлов отличается от эталона"

    for rel in sorted(want):
        if got[rel] != want[rel]:
            diff = difflib.unified_diff(
                want[rel].decode("utf-8").splitlines(), got[rel].decode("utf-8").splitlines(),
                "эталон/" + rel, "сейчас/" + rel, lineterm="", n=2)
            pytest.fail("%s отличается от эталона:\n%s\n\nЕсли изменение намеренное: "
                        "UPDATE_GOLDEN=1 pytest tests/golden и проверить git diff"
                        % (rel, "\n".join(list(diff)[:60])))
