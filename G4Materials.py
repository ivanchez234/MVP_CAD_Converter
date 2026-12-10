# -*- coding: utf-8 -*-
"""Geant4 material IDs and persistent FreeCAD properties; no GUI imports.

G4Material is an enumeration in the Geant4 property group, stored in FCStd.
PartDesign operations inside one Body use that Body's material. A Part::Cut
without its own assignment inherits its Base material. Fuse/Common do not guess
one material from heterogeneous operands. No unassigned material becomes air.
NIST materials use the bundled catalog; custom definitions are persisted in the document.
"""
import json
from pathlib import Path

PROPERTY = "G4Material"
UNASSIGNED = "Не задан"
MATERIAL_DIR = Path(__file__).resolve().parent / "materials"
BUNDLED_CATALOG = MATERIAL_DIR / "nist_materials.json"
ALIASES = {
    "G4_Al": "Алюминий aluminum aluminium", "G4_Fe": "Железо iron",
    "G4_STAINLESS-STEEL": "Нержавеющая сталь stainless steel",
    "G4_Cu": "Медь copper", "G4_Pb": "Свинец lead",
    "G4_W": "Вольфрам tungsten", "G4_Ti": "Титан titanium",
    "G4_Si": "Кремний silicon", "G4_Ge": "Германий germanium",
    "G4_Au": "Золото gold", "G4_Ag": "Серебро silver",
    "G4_AIR": "Воздух air", "G4_WATER": "Вода water",
    "G4_Galactic": "Вакуум vacuum", "G4_GRAPHITE": "Графит graphite",
    "G4_CONCRETE": "Бетон concrete", "G4_BRASS": "Латунь brass",
    "G4_BRONZE": "Бронза bronze", "G4_POLYETHYLENE": "Полиэтилен polyethylene",
    "G4_TEFLON": "Тефлон PTFE", "G4_KAPTON": "Каптон kapton",
    "G4_lAr": "Жидкий аргон liquid argon", "G4_lXe": "Жидкий ксенон liquid xenon",
}


def validate_catalog(data):
    if not isinstance(data, dict) or not isinstance(data.get("names"), list):
        raise ValueError('Каталог должен содержать массив "names".')
    names = data["names"]
    if not names or len(names) > 10000:
        raise ValueError("Некорректный размер каталога материалов.")
    for name in names:
        if (not isinstance(name, str) or not name.startswith("G4_")
                or name != name.strip() or any(c in name for c in "\n\r\x00")):
            raise ValueError("Некорректное имя материала: %r" % name)
    if len(set(names)) != len(names):
        raise ValueError("В каталоге повторяются имена материалов.")
    result = dict(data)
    result["names"] = sorted(names)
    return result


def load_catalog(document=None):
    path = BUNDLED_CATALOG
    with path.open(encoding="utf-8") as stream:
        result = validate_catalog(json.load(stream))
    if document is not None:
        from CustomMaterials import definitions, from_properties
        result["custom"] = definitions(document)
        for obj in document.Objects:
            name = str(getattr(obj, 'Material', '')).strip()
            if name and not name.startswith('G4_') and hasattr(obj, 'Shape'):
                definition = from_properties(obj)
                previous = result['custom'].get(name)
                if previous is not None and previous != definition:
                    raise ValueError(name + ': разные определения материала в документе.')
                result['custom'][name] = definition
        result["names"] = sorted(set(result["names"]) | set(result["custom"]))
    result["active_file"] = str(path)
    return result


def _body(obj):
    if obj.TypeId == "PartDesign::Body":
        return obj
    method = getattr(obj, "getParentGeoFeatureGroup", None)
    if callable(method):
        parent = method()
        if parent is not None and parent.TypeId == "PartDesign::Body":
            return parent
    # Compatibility with versions where Body membership is exposed via InList.
    for parent in getattr(obj, "InList", []):
        if parent.TypeId == "PartDesign::Body" and obj in getattr(parent, "Group", []):
            return parent
    return None


def assignment_target(obj):
    if obj.TypeId in ("Sketcher::SketchObject", "App::Origin", "App::Line", "App::Plane"):
        raise ValueError("Материал назначается телу, а не эскизу или началу координат.")
    if obj.TypeId.startswith("App::Link"):
        raise ValueError("App::Link пока не поддерживается экспортёром.")
    if obj.TypeId == "PartDesign::Body":
        return obj
    if obj.TypeId.startswith("PartDesign::"):
        body = _body(obj)
        if body is not None:
            return body
    if not hasattr(obj, "Shape"):
        raise ValueError("Выдели тело или объект с геометрией. Для группы выбери её детали.")
    return obj


def explicit_material(obj):
    if PROPERTY not in obj.PropertiesList:
        return None
    value = str(getattr(obj, PROPERTY))
    return None if value in ("", UNASSIGNED) else value


def effective_material(obj):
    """A material name, or None. Does not alter document or inspect geometry."""
    visited = set()
    while obj is not None:
        key = (obj.Document.Name, obj.Name)
        if key in visited:
            raise ValueError("Цикл наследования материалов: " + obj.Name)
        visited.add(key)
        body = _body(obj) if obj.TypeId.startswith("PartDesign::") else None
        if body is not None:
            value = explicit_material(body)
            if value:
                return value
        value = explicit_material(obj)
        if value:
            return value
        if obj.TypeId == "Part::Cut":
            obj = getattr(obj, "Base", None)
        else:
            return None
    return None


def ensure_property(obj, names):
    was_touched = 'Touched' in obj.State
    existing = explicit_material(obj)
    if PROPERTY not in obj.PropertiesList:
        obj.addProperty("App::PropertyEnumeration", PROPERTY, "Geant4",
                        "Точное имя материала Geant4/NIST. Не задан — материал не назначен.")
    elif obj.getTypeIdOfProperty(PROPERTY) != "App::PropertyEnumeration":
        raise ValueError("Свойство G4Material уже существует с другим типом: " + obj.Name)
    # Supported FreeCAD property status: changing metadata need not rebuild CAD.
    obj.setPropertyStatus(PROPERTY, "NoRecompute")
    options = [UNASSIGNED] + list(names)
    if existing and existing not in options:
        options.append(existing)  # preserve old assignment until explicitly changed
    setattr(obj, PROPERTY, options)
    setattr(obj, PROPERTY, existing or UNASSIGNED)
    if not was_touched:
        obj.purgeTouched()


def assign_materials(assignments, catalog=None):
    """Validate ALL rows first, then apply in undoable per-document transactions."""
    assignments = list(assignments)
    catalog = catalog or load_catalog(assignments[0][0].Document if assignments else None)
    allowed = set(catalog["names"])
    normalized = {}
    for obj, name in assignments:
        obj = assignment_target(obj)
        if name not in allowed and name != UNASSIGNED:
            raise ValueError("Материал отсутствует в фиксированном каталоге: " + str(name))
        key = (obj.Document.Name, obj.Name)
        if key in normalized and normalized[key][1] != name:
            raise ValueError("Для одного тела выбраны разные материалы.")
        if PROPERTY in obj.PropertiesList and obj.getTypeIdOfProperty(PROPERTY) != "App::PropertyEnumeration":
            raise ValueError("Несовместимое существующее свойство G4Material: " + obj.Name)
        normalized[key] = (obj, name)
    documents = {}
    for obj, name in normalized.values():
        documents.setdefault(obj.Document.Name, (obj.Document, []))[1].append((obj, name))
    if len(documents) > 1:
        raise ValueError("Назначай материалы в одном документе за один раз.")
    for doc, rows in documents.values():
        doc.openTransaction("Материалы Geant4")
        try:
            for obj, name in rows:
                ensure_property(obj, catalog["names"])
                from CustomMaterials import apply_properties, set_property
                set_property(obj, 'App::PropertyEnumeration', PROPERTY, name)
                if name in catalog.get("custom", {}):
                    apply_properties(obj, catalog["custom"][name])
                elif "Material" in obj.PropertiesList and obj.getTypeIdOfProperty("Material") == "App::PropertyString":
                    set_property(obj, "App::PropertyString", "Material", name if name != UNASSIGNED else "")
            doc.commitTransaction()
        except Exception:
            doc.abortTransaction()
            raise
    return len(normalized)


def material_for_export(obj, allowed_names):
    value = effective_material(obj)
    target = assignment_target(obj) if hasattr(obj, "Shape") else obj
    legacy = str(getattr(target, "Material", "")).strip()
    if not value and legacy:
        value = legacy
    if value and not value.startswith("G4_"):
        from CustomMaterials import resolve_definition
        definition = resolve_definition(target, value)
        if not definition or definition["name"] != value:
            raise ValueError(obj.Name + ": отсутствует определение пользовательского материала " + value)
        return value
    if value and value not in allowed_names:
        raise ValueError("%s: материал %s отсутствует в фиксированном каталоге Geant4. "
                         "Выбери материал из фиксированного списка."
                         % (obj.Name, value))
    return value


def display_name(name):
    import re
    alias = ALIASES.get(name, '')
    words = re.findall(r'[А-Яа-яЁё]+', alias)
    return ' '.join(words) if words else name
