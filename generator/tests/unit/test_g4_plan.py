"""План генерации Geant4: порядок тел, C++ фрагменты, мир, пробные точки."""
import hashlib
import json
from itertools import product

import pytest

from mcscene.backends.geant4.filters import mat3_rows, num
from mcscene.backends.geant4.plan import Geant4Planner, scene_name
from mcscene.io.contract import load_contract_validator
from mcscene.model import Scene
from mcscene.geometry import IDENTITY
from mcscene.paths import CONTRACT_V0_1, FREECAD_FIXTURES, TEST_SCENES, all_test_scenes, scene_id

# Рукописный эталон коробки: в нём известны id ("Box") и размеры без поворота.
# Настоящий экспорт (scene.json рядом) проверяют тест эквивалентности, golden и e2e.sh.
BOX02 = FREECAD_FIXTURES / "02_box_20x40x70" / "etalon.json"


def load(path):
    with open(path, encoding="utf-8") as f:
        return Scene.from_dict(json.load(f))


def plan_of(path):
    r = Geant4Planner(load(path), path).build()
    assert r.plan is not None, [d for d in r.diagnostics if d.level == "ERROR"]
    return r.plan


# --- числа в C++ ---
@pytest.mark.parametrize("x, s", [(25.0, "25"), (25, "25"), (27.5, "27.5"), (-0.0, "0"), (0.0, "0"),
                                  (-150.0, "-150"), (0.1, "0.1"), (1100.55, "1100.55"),
                                  (1e20, "1e+20"), (1e-7, "1e-07")])
def test_number_format(x, s):
    assert num(x) == s


def test_matrix_rows_are_aligned():
    # аргументы g4scene::Rows: строка матрицы — строка кода, столбцы выровнены вправо
    assert mat3_rows(((0, 1, 0), (0, 0, -1), (-1, 0, 0)), indent=4) == (
        "{ 0, 1,  0},\n"
        "    { 0, 0, -1},\n"
        "    {-1, 0,  0}")
    assert mat3_rows(((0.5, -0.0, 1), (0, 1, 0), (-1, 0, 0.25)), indent=0) == (
        "{0.5, 0,    1},\n"
        "{  0, 1,    0},\n"
        "{ -1, 0, 0.25}")


@pytest.mark.parametrize("scene, note", [
    ("rotated_box.json", "x -> +y, y -> -x, z -> +z"),
    ("box_rot30x_45z.json", "x -> (0.707, 0.707, 0), y -> (-0.612, 0.612, 0.5), z -> (0.354, -0.354, 0.866)"),
    ("box_in_world.json", ""),
])
def test_axes_note(scene, note):
    # подпись к матрице: столбцы — куда смотрят оси тела в системе родителя
    assert plan_of(TEST_SCENES / scene).bodies[0].axes_note == note


def test_axes_note_in_trap():
    notes = {b.id: b.axes_note for b in plan_of(TEST_SCENES / "rotation_trap.json").bodies}
    assert notes == {"A": "x -> +y, y -> +z, z -> +x", "B": "x -> -z, y -> +y, z -> +x", "M": ""}


# --- коробка Никиты 02 ---
def test_box02_plan():
    p = plan_of(BOX02)
    assert p.scene_name == "etalon"
    assert p.input_name == "etalon.json"                      # без пути
    assert p.input_sha256 == hashlib.sha256(BOX02.read_bytes()).hexdigest()
    assert p.world.half_size == (352.0, 165.0, 165.0) and p.world.material == "air"
    assert [(m.id, m.g4_name, m.nist) for m in p.materials] == [
        ("air", "G4_AIR", "G4_AIR"),
        ("iron", "G4_Fe", "G4_Fe"),
    ]
    (b,) = p.bodies
    assert b.func == "BuildBody_Box" and b.mother == "world"
    # в плане только числа и имена; как это выглядит в C++, решает _solids.j2
    assert (b.solid.kind, b.solid.name, b.solid.size, b.solid.half) == ("box", "Box", (20, 40, 70), (10, 20, 35))
    assert not b.rotated
    assert b.title == 'Тело "Box" — «Железная коробка 20×40×70»; материал: Железо, G4_Fe'
    assert b.matrix == IDENTITY and b.translation == (310, -130, 115)
    assert b.cad_volume == 56000


def test_box02_probes_center_and_corners():
    (b,) = plan_of(BOX02).bodies
    expected = {(310.0, -130.0, 115.0)} | {(310 + sx * 8, -130 + sy * 16, 115 + sz * 28)
                                          for sx, sy, sz in product((-1, 1), repeat=3)}
    assert {pr.point for pr in b.probes} == expected
    assert {(pr.volume, pr.material) for pr in b.probes} == {("Box", "G4_Fe")}


def test_rotated_box_probes_follow_rotation():
    # 20×40×70, поворот 90° вокруг z: локальная x -> мировая y, локальная y -> мировая -x.
    # Значит в мире углы на ±16 по x (от 0.4·40) и на ±8 по y (от 0.4·20).
    (b,) = plan_of(TEST_SCENES / "rotated_box.json").bodies
    corners = {pr.point for pr in b.probes} - {(300.0, -150.0, 80.0)}
    assert corners == {(300 + sx * 16, -150 + sy * 8, 80 + sz * 28)
                       for sx, sy, sz in product((-1, 1), repeat=3)}


def test_nested_parent_first_and_parent_probes_avoid_child():
    p = plan_of(TEST_SCENES / "nested_boxes.json")
    assert [(b.id, b.mother) for b in p.bodies] == [("outer", "world"), ("inner", "outer")]
    outer, inner = p.bodies
    # у родителя: 9 точек коробки (вставка их не задевает) + 6 на лучах от центра
    assert len(outer.probes) == 15 and {pr.volume for pr in outer.probes} == {"outer"}
    # луч −y идёт по ребру вставки (x = 0, z = 0) — она занимает y от −55 до −5, так что
    # точка — в середине свободного отрезка от −55 до −150 (блок стоит в (0, 0, 100))
    assert (0.0, -102.5, 100.0) in {pr.point for pr in outer.probes}
    assert inner.translation == (50, -30, 10)                   # относительно родителя
    assert (50.0, -30.0, 110.0) in {pr.point for pr in inner.probes}   # а точка — в мире


def test_parents_first_keeps_file_order_otherwise(scene, box):
    s = scene(box("A", (1, 1, 1), (-50, 0, 0)),
              box("B", (2, 2, 2), parent="C"),
              box("C", (10, 10, 10), (0, 0, 0)),
              box("D", (1, 1, 1), (50, 0, 0)))
    assert [b.id for b in s.parents_first()] == ["A", "C", "B", "D"]


def test_unsupported_scene_has_no_plan():
    r = Geant4Planner(load(CONTRACT_V0_1 / "examples" / "04_mesh_yoke.json"), CONTRACT_V0_1 / "examples" / "04_mesh_yoke.json").build()
    assert r.plan is None
    assert {d.code for d in r.diagnostics if d.level == "ERROR"} == {"E301"}      # меш — этап 5


def test_deterministic():
    assert plan_of(BOX02) == plan_of(BOX02)


def test_scene_name():
    from pathlib import Path
    assert scene_name(Path("tests/scenes/kub.json")) == "kub"
    assert scene_name(Path("x/02_box_20x40x70/scene.json")) == "02_box_20x40x70"
    assert scene_name(Path("hall v2.json")) == "hall_v2"
    assert scene_name(Path("моя сцена.json")) == "scene"          # из одних подчёркиваний — запасное имя


# --- независимая проверка пробных точек кодом validate.py ---
GOOD = sorted((CONTRACT_V0_1 / "examples").glob("*.json")) + all_test_scenes()


def _buildable():
    for path in GOOD:
        if Geant4Planner(load(path), path).build().plan is not None:
            yield pytest.param(path, id=scene_id(path))


def _local_point(doc, body_id, p):
    """Мировая точка -> система тела, через Transform из validate.py (не через наш код)."""
    V = load_contract_validator()
    bodies = {b["id"]: b for b in doc["bodies"]}
    chain = []
    b = bodies[body_id]
    while b is not None:
        chain.append(b)
        b = bodies.get(b["parent"]) if b["parent"] else None
    for b in reversed(chain):                     # от корня к телу
        p = V.Transform(b["transform"]).inverse_apply(p)
    return p


def _inside_box(p, size, margin=1e-6):
    return all(abs(p[i]) < size[i] / 2 - margin for i in range(3))


def _inside_shape(p, shape, margin=1e-6):
    """Точка в собственной системе формы лежит внутри неё (своя проверка, без mcscene)."""
    if shape["type"] == "box":
        return _inside_box(p, shape["size"], margin)
    if shape["type"] == "cylinder":
        r = (p[0] ** 2 + p[1] ** 2) ** 0.5
        inner = shape.get("inner_radius", 0)
        return (abs(p[2]) < shape["height"] / 2 - margin and r < shape["radius"] - margin
                and (inner == 0 or r > inner + margin))
    if shape["type"] == "cone":
        h = shape["height"]
        f = p[2] / h + 0.5
        ro = shape["radius_bottom"] + (shape["radius_top"] - shape["radius_bottom"]) * f
        ib, it = shape.get("inner_radius_bottom", 0), shape.get("inner_radius_top", 0)
        ri = ib + (it - ib) * f
        r = (p[0] ** 2 + p[1] ** 2) ** 0.5
        return abs(p[2]) < h / 2 - margin and r < ro - margin and (ib == it == 0 or r > ri + margin)
    if shape["type"] == "torus":
        q = (((p[0] ** 2 + p[1] ** 2) ** 0.5 - shape["major_radius"]) ** 2 + p[2] ** 2) ** 0.5
        return q < shape["minor_radius"] - margin
    if shape["type"] == "boolean":
        # булево дерево — проверкой из validate.py (там tol > 0 раздувает форму, поэтому -margin)
        return load_contract_validator().ShapeGeom(shape).inside(p, -margin)
    if shape["type"] == "sphere":
        r = (p[0] ** 2 + p[1] ** 2 + p[2] ** 2) ** 0.5
        inner = shape.get("inner_radius", 0)
        return r < shape["radius"] - margin and (inner == 0 or r > inner + margin)
    raise AssertionError("нет проверки для формы %s" % shape["type"])


@pytest.mark.parametrize("path", list(_buildable()))
def test_every_probe_lies_inside_its_body(path):
    doc = json.loads(path.read_text(encoding="utf-8"))
    shapes = {b["id"]: b["shape"] for b in doc["bodies"]}
    kids = {b["id"]: [c["id"] for c in doc["bodies"] if c["parent"] == b["id"]] for b in doc["bodies"]}
    plan = plan_of(path)
    n = 0
    for b in plan.bodies:
        for pr in b.probes:
            assert _inside_shape(_local_point(doc, b.id, pr.point), shapes[b.id]), (b.id, pr.point)
            for k in kids[b.id]:      # а у родителя — не в ребёнке (отрицательный запас раздувает ребёнка)
                assert not _inside_shape(_local_point(doc, k, pr.point), shapes[k], margin=-1e-6), (b.id, k, pr.point)
            n += 1
    assert n >= 6


def test_probes_catch_transposed_matrix(scene, box, tmp_path):
    """Если генератор возьмёт Rᵀ вместо R, часть пробных точек окажется снаружи.

    Это и есть то, что на этапе 1 проверит стенд в Geant4. Поворот 90° не годится
    (у коробки R и Rᵀ дают одно и то же место), поэтому здесь 30° и 45°.
    """
    rot = {"convention": "euler_xyz_extrinsic_deg", "angles": [30, 0, 45]}
    good = scene(box("b", (20, 40, 70), (300, -150, 80), rotation=rot))
    path = tmp_path / "scene.json"
    path.write_text(json.dumps(good.to_dict(), ensure_ascii=False), encoding="utf-8")
    doc = json.loads(path.read_text(encoding="utf-8"))

    probes = plan_of(path).bodies[0].probes
    assert all(_inside_box(_local_point(doc, "b", pr.point), (20, 40, 70)) for pr in probes)

    # та же сцена, но с транспонированной матрицей — как будто генератор ошибся
    m = plan_of(path).bodies[0].matrix
    doc_t = json.loads(json.dumps(doc))
    doc_t["bodies"][0]["transform"]["rotation"] = {
        "convention": "matrix_active", "matrix": [[m[j][i] for j in range(3)] for i in range(3)]}
    path_t = tmp_path / "transposed.json"
    path_t.write_text(json.dumps(doc_t), encoding="utf-8")
    wrong = plan_of(path_t).bodies[0].probes
    outside = [pr for pr in wrong if not _inside_box(_local_point(doc, "b", pr.point), (20, 40, 70))]
    assert len(outside) >= 4
