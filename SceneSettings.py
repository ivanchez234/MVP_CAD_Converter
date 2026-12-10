# -*- coding: utf-8 -*-
"""Scene-wide settings persisted in the FreeCAD document."""
import json
from CustomMaterials import set_property

OBJECT = 'G4SceneSettings'


def read(doc):
    obj = doc.getObject(OBJECT)
    return json.loads(obj.Settings) if obj else {}


def save(doc, value):
    # Each editor updates its own settings without erasing the other panels.
    value = dict(read(doc), **value)
    doc.openTransaction('Настройки сцены Geant4')
    try:
        obj = doc.getObject(OBJECT)
        if obj is None:
            obj = doc.addObject('App::FeaturePython', OBJECT)
            obj.Label = 'Настройки сцены Geant4'
        set_property(obj, 'App::PropertyString', 'Settings', json.dumps(value, ensure_ascii=False))
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise


def export(doc):
    import G4Materials
    import CustomMaterials
    settings = read(doc)
    material = settings.get('world_material', 'G4_AIR')
    result = {'world_material': material, 'world_material_name': G4Materials.display_name(material)}
    if not material.startswith('G4_'):
        definitions = G4Materials.load_catalog(doc)['custom']
        if material not in definitions:
            raise ValueError('Не найден материал мира: ' + material)
        result['world_material_definition'] = definitions[material]
    commands = [line.strip() for line in settings.get('source_commands', '').splitlines() if line.strip()]
    if commands:
        result['source_commands'] = commands
    import ScoringGrid
    grid = settings.get('scoring_grid')
    if grid is not None:
        result['scoring_grid'] = ScoringGrid.validate(grid)
    return result
