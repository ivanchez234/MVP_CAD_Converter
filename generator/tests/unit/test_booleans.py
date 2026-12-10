"""Булевы тела (этап 4.2): форма, запись в Geant4, пробные точки и вырезанные места.

Ожидаемое считается отдельно от mcscene — через validate.py (ShapeGeom, Transform):
он написан независимо и общий с аддоном.
"""
import json
import random

import pytest

from mcscene.backends.geant4.plan import Geant4Planner
from mcscene.backends.geant4.solids import SOLIDS, BooleanSolid
from mcscene.cli import main
from mcscene.io.contract import load_contract_validator
from mcscene.model import Scene
from mcscene.passes import Locator
from mcscene.paths import FREECAD_FIXTURES, TEST_SCENES

WALL = TEST_SCENES / "boolean_wall.json"
BOOLS = TEST_SCENES / "booleans.json"
V = load_contract_validator()


def doc(path):
    return json.loads(path.read_text("utf-8"))


def raw_body(path, body_id):
    return next(b for b in doc(path)["bodies"] if b["id"] == body_id)


def shape_of(path, body_id):
    return next(b for b in Scene.from_dict(doc(path)).bodies if b.id == body_id).shape


def plan(path):
    return Geant4Planner(Scene.from_dict(doc(path)), path).build().plan


def body_plan(path, body_id):
    return next(b for b in plan(path).bodies if b.id == body_id)


def gen(path, out):
    assert main(["generate", str(path), "-o", str(out)]) == 0
    return (out / "generated/GeneratedDetectorConstruction.cc").read_text("utf-8")


# --- форма: «точка внутри» против validate.py ----------------------------------------------
@pytest.mark.parametrize("path, body_id", [(WALL, "wall"), (BOOLS, "lshape"), (BOOLS, "block"),
                                           (BOOLS, "post"), (BOOLS, "rounded")])
def test_contains_agrees_with_validate(path, body_id):
    ours = shape_of(path, body_id)
    theirs = V.ShapeGeom(raw_body(path, body_id)["shape"])
    box = ours.local_bbox()
    rnd = random.Random(2)
    inside = 0
    for _ in range(3000):
        p = [rnd.uniform(box.lo[i] - 0.1 * abs(box.lo[i]) - 1, box.hi[i] + 0.1 * abs(box.hi[i]) + 1)
             for i in range(3)]
        # у поверхности ответы могут разойтись, поэтому «с запасом»: сжатая форма ⊂ их форма ⊂ раздутая
        assert ours.contains(p, 1e-6) <= theirs.inside(p, 0) <= ours.contains(p, -1e-6), p
        inside += theirs.inside(p, 0)
    assert 100 < inside < 2900


# --- дерево -> шаги для шаблона ------------------------------------------------------------
def steps_of(path, body_id):
    s = SOLIDS["boolean"].solid(shape_of(path, body_id), body_id)
    return s, [(st.var, st.solid.kind, st.solid.name) for st in s.steps]


def test_wall_is_box_minus_rotated_cylinder():
    s, steps = steps_of(WALL, "wall")
    assert steps == [("s1", "box", "wall__l"), ("s2", "tubs", "wall__r")]
    assert (s.kind, s.name, s.left, s.right) == ("subtraction", "wall", "s1", "s2")
    assert s.at.matrix == ((0, 0, 1), (0, 1, 0), (-1, 0, 0)) and s.at.translation == (0, 400, -200)
    assert BooleanSolid.volume_tol == 1e-2            # объём булевых Geant4 оценивает Монте-Карло


def test_nested_tree_gets_stable_names():
    # (A − B) − C: вложенная операция становится шагом, корень — последним
    s, steps = steps_of(BOOLS, "block")
    assert steps == [("s1", "box", "block__l_l"), ("s2", "tubs", "block__l_r"),
                     ("s3", "subtraction", "block__l"), ("s4", "tubs", "block__r")]
    assert (s.left, s.right, s.at.translation) == ("s3", "s4", (50, 0, 0))
    assert s.steps[2].solid.at.translation == (-50, 0, 0)


def test_left_operand_with_transform_is_displaced():
    # правый операнд Geant4 ставит в систему левого сам, а левый со своим transform — только через G4DisplacedSolid
    s, steps = steps_of(BOOLS, "post")
    assert [k for _, k, _ in steps] == ["box", "displaced", "tubs"]
    moved = s.steps[1].solid
    assert (moved.name, moved.solid, moved.frame, moved.at.translation) == ("post__l_moved", "s1", "post", (20, 0, 0))
    assert moved.at.rotated
    assert (s.left, s.right, s.at.placed) == ("s2", "s3", False)


# --- C++ -----------------------------------------------------------------------------------
def test_wall_in_cpp(tmp_path):
    cc = gen(WALL, tmp_path / "wall")
    assert '#include "G4SubtractionSolid.hh"' in cc
    assert '  auto* s1 = new G4Box("wall__l", 250*mm, 1500*mm, 1000*mm);\n' in cc
    assert '  auto* s2 = new G4Tubs("wall__r", 0*mm, 100*mm, 300*mm, 0*deg, 360*deg);\n' in cc
    assert ('  auto* solid = new G4SubtractionSolid("wall", s1, s2,\n'
            '      g4scene::Transform(g4scene::Rows({ 0, 0, 1},\n'
            '                                       { 0, 1, 0},\n'
            '                                       {-1, 0, 0}),\n'
            '                         G4ThreeVector(0*mm, 400*mm, -200*mm)));\n') in cc
    checks = (tmp_path / "wall/generated/ExpectedChecks.hh").read_text("utf-8")
    assert '    {"wall", 2984292036.732051, 0.01},\n' in checks


def test_booleans_in_cpp(tmp_path):
    cc = gen(BOOLS, tmp_path / "bools")
    for header in ("G4UnionSolid", "G4SubtractionSolid", "G4IntersectionSolid", "G4DisplacedSolid"):
        assert '#include "%s.hh"' % header in cc
    assert '  auto* solid = new G4UnionSolid("post", s2, s3);\n' in cc          # без transform — 3 аргумента
    assert ('  auto* s2 = new G4DisplacedSolid("post__l_moved", s1,\n'
            '      g4scene::Transform(g4scene::Rows(') in cc
    assert '                         G4ThreeVector(20*mm, 0*mm, 0*mm)));\n' in cc
    assert '  auto* solid = new G4IntersectionSolid("rounded", s1, s2);\n' in cc
    assert ('  auto* s3 = new G4SubtractionSolid("block__l", s1, s2,\n'
            '      g4scene::Transform(g4scene::kIdentity, G4ThreeVector(-50*mm, 0*mm, 0*mm)));\n') in cc


# --- пробные точки и вырезанные места -------------------------------------------------------
def _local(d, body_id, p):
    """Мировая точка -> система тела, через Transform из validate.py."""
    bodies = {b["id"]: b for b in d["bodies"]}
    chain = []
    b = bodies[body_id]
    while b is not None:
        chain.append(b)
        b = bodies[b["parent"]] if b["parent"] else None
    for b in reversed(chain):
        p = V.Transform(b["transform"]).inverse_apply(p)
    return p


def test_wall_hole_expects_pipe_and_air():
    wall = body_plan(WALL, "wall")
    got = {(v.point, v.volume, v.material) for v in wall.voids}
    assert ((0.0, 400.0, -200.0), "pipe", "G4_Fe") in got            # центр отверстия — труба
    assert ((0.0, 450.0, -200.0), "world", "G4_AIR") in got          # зазор между трубой и стеной — воздух
    assert {v.volume for v in wall.voids} == {"pipe", "world"}


@pytest.mark.parametrize("height, with_grid, keep_tip", [
    (750, False, False),     # x = 400, за стенкой мира x = 385
    (712.5, False, False),   # x = 385, на стенке
    (712.49, False, False),  # x = 384.996, ближе 0.01 мм к стенке
    (750, True, True),       # сетка расширяет мир, и x = 400 теперь внутри
])
def test_void_probes_respect_final_world(height, with_grid, keep_tip):
    d = doc(WALL)
    wall = d["bodies"][0]
    d["bodies"] = [wall]
    wall["transform"]["translation"] = [100, 0, 0]
    del wall["verification"]["bbox"]  # пересчитать габарит с учётом сдвига стены
    wall["shape"]["right"]["height"] = height
    if with_grid:
        grid = {"name": "hall", "step_mm": [1000, 100, 100], "quantities": ["dose"]}
        d["extensions"] = {"JINR_scoring": {"grids": [grid]}}
        d["extensions_used"] = ["JINR_scoring"]

    p = Geant4Planner(Scene.from_dict(d), WALL).build().plan
    air = {v.point for v in p.bodies[0].voids if v.volume == "world"}
    assert (100, 400, -200) in air                       # центр отверстия
    offset = round(0.4 * height, 9)
    assert (round(100 - offset, 9), 400, -200) in air    # другой конец внутри мира
    assert ((round(100 + offset, 9), 400, -200) in air) == keep_tip


@pytest.mark.parametrize("path", [WALL, BOOLS], ids=lambda p: p.name)
def test_voids_are_outside_and_occupant_is_right(path):
    d = doc(path)
    geoms = {b["id"]: V.ShapeGeom(b["shape"]) for b in d["bodies"]}
    parent = {b["id"]: b["parent"] for b in d["bodies"]}

    def depth(i):
        return 0 if parent[i] is None else 1 + depth(parent[i])

    n = 0
    for b in plan(path).bodies:
        for v in b.voids:
            assert not geoms[b.id].inside(_local(d, b.id, v.point), 1e-6), (b.id, v.point)
            inside = [i for i in geoms if geoms[i].inside(_local(d, i, v.point), -1e-6)]
            assert v.volume == (max(inside, key=depth) if inside else "world"), (b.id, v.point)
            n += 1
    assert n >= 7


def test_volume_alone_misses_the_hole():
    # отверстие — 0,5 % объёма стены, а допуск булевых 1 %: без отверстия объём «сошёлся» бы.
    # Поймают вырезанные места: все они внутри сплошной коробки
    raw = raw_body(WALL, "wall")
    cad = raw["verification"]["cad_volume"]
    assert (500 * 3000 * 2000 - cad) / cad < BooleanSolid.volume_tol
    plain = V.ShapeGeom(raw["shape"]["left"])
    voids = body_plan(WALL, "wall").voids
    assert voids and all(plain.inside(list(v.point), 0) for v in voids)   # стена в начале координат


def test_forgotten_displaced_solid_is_caught():
    # если левый операнд поставить без своего transform, часть пробных точек окажется снаружи
    shape = json.loads(json.dumps(raw_body(BOOLS, "post")["shape"]))
    del shape["left"]["transform"]
    wrong = V.ShapeGeom(shape)
    probes = body_plan(BOOLS, "post").probes
    outside = [p for p in probes if not wrong.inside([p.point[0] - 300, p.point[1], p.point[2]], 0)]
    assert len(outside) >= 2


def test_locator_finds_the_deepest_body():
    sc = Scene.from_dict(doc(TEST_SCENES / "nested_boxes.json"))   # outer в (0, 0, 100), inner в нём
    loc = Locator(sc)
    assert loc.occupant((50, -30, 110), 0.01) == (True, "inner")
    assert loc.occupant((150, 100, 100), 0.01) == (True, "outer")
    assert loc.occupant((0, 0, 1000), 0.01) == (True, None)          # мир
    assert loc.occupant((0, 0, 200), 0.01) == (False, None)          # на крышке outer — не годится


# --- шум в размерах от FreeCAD --------------------------------------------------------------
def test_dimension_noise_is_rounded(tmp_path):
    # у конуса распознавателя высота 40.000000000000014 — в C++ должно быть ровно 20 мм половины
    cc = gen(FREECAD_FIXTURES / "09_recognizer_cone" / "scene.json", tmp_path / "cone")
    assert '  auto* solid = new G4Cons("Cone", 0*mm, 20*mm, 0*mm, 0*mm, 20*mm, 0*deg, 360*deg);\n' in cc
    assert "высота 40 мм" in cc
