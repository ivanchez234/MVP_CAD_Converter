# -*- coding: utf-8 -*-
"""Document-persistent custom material definitions, independent of the GUI."""
import json
import math
import re
import unicodedata

ELEMENTS = ('H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn '
            'Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce '
            'Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn '
            'Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og').split()
LIBRARY = 'G4MaterialLibrary'



CYRILLIC = dict(zip('абвгдеёжзийклмнопрстуфхцчшщъыьэюя',
                    ['a','b','v','g','d','e','yo','zh','z','i','y','k','l','m','n','o','p','r','s','t','u','f','kh','ts','ch','sh','shch','','y','','e','yu','ya']))

def material_id(name):
    text = ''.join(CYRILLIC.get(c, c) for c in name.lower())
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()
    text = re.sub(r'[^a-z0-9_-]+', '_', text).strip('_') or 'material'
    return ('mat_' + text)[:64]

def validate(definition):
    value = json.loads(json.dumps(definition, allow_nan=False))
    name = value.get('name', '').strip()
    if not name or name.startswith('G4_'):
        raise ValueError('Задай имя своего материала без префикса G4_.')
    density = float(value['density'])
    if not math.isfinite(density) or density <= 0:
        raise ValueError('Плотность должна быть положительной, в г/см³.')
    if value.get('state', 'solid') not in ('solid', 'liquid', 'gas'):
        raise ValueError('Состояние: solid, liquid или gas.')
    comp = value['composition']
    if comp.get('basis') not in ('mass', 'atom') or not comp.get('components'):
        raise ValueError('Composition: нужны basis (mass/atom) и components.')
    seen = set()
    total = 0.0
    for row in comp['components']:
        if row['element'] not in ELEMENTS or row['element'] in seen:
            raise ValueError('Неизвестный или повторный элемент: ' + row['element'])
        seen.add(row['element'])
        fraction = float(row['fraction'])
        if not math.isfinite(fraction) or fraction <= 0 or fraction > 1:
            raise ValueError('Доли должны быть положительными и не больше 1.')
        row['fraction'] = fraction
        total += fraction
    if abs(total - 1) > 1e-3:
        raise ValueError('Сумма долей состава должна быть равна 1.')
    identifier = value.get('id') or material_id(name)
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_-]{0,63}', identifier):
        raise ValueError('ID: латиница, цифры, _ и -, до 64 знаков; начинается с буквы или _.')
    result = {'id': identifier, 'name': name, 'density': density,
              'state': value.get('state', 'solid'), 'composition': comp}
    if value.get('provenance'):
        result['provenance'] = str(value['provenance'])
    temperature = value.get('extensions', {}).get('JINR_gas', {}).get('temperature_K')
    if result['state'] == 'gas' and temperature is not None:
        if isinstance(temperature, bool) or not isinstance(temperature, (int, float)) or not math.isfinite(temperature) or temperature <= 0:
            raise ValueError('Температура газа должна быть положительной, в К.')
        result['extensions'] = {'JINR_gas': {'temperature_K': temperature}}
    return result


def definitions(doc):
    library = doc.getObject(LIBRARY) if doc else None
    if library is None:
        return {}
    values = json.loads(library.Definitions)
    return {name: validate(value) for name, value in values.items()}


def set_property(obj, typ, name, value):
    was_touched = 'Touched' in obj.State
    if name not in obj.PropertiesList:
        obj.addProperty(typ, name, 'Geant4')
    if obj.getTypeIdOfProperty(name) != typ:
        raise ValueError('Несовместимый тип свойства ' + name)
    obj.setPropertyStatus(name, 'NoRecompute')
    setattr(obj, name, value)
    if not was_touched:
        obj.purgeTouched()


def apply_properties(obj, definition):
    value = validate(definition)
    set_property(obj, 'App::PropertyString', 'Material', value['name'])
    set_property(obj, 'App::PropertyFloat', 'Density_g_cm3', value['density'])
    set_property(obj, 'App::PropertyString', 'Composition', json.dumps(value['composition'], ensure_ascii=False))
    set_property(obj, 'App::PropertyString', 'MaterialState', value['state'])
    set_property(obj, 'App::PropertyString', 'Geant4MaterialId', value['id'])
    set_property(obj, 'App::PropertyString', 'MaterialProvenance', value.get('provenance', ''))
    set_property(obj, 'App::PropertyString', 'Geant4GasTemperature',
                 str(value.get('extensions', {}).get('JINR_gas', {}).get('temperature_K', '')))


def from_properties(obj):
    name = str(getattr(obj, 'Material', '')).strip()
    if not name or name.startswith('G4_'):
        return None
    try:
        raw = str(obj.Composition).strip()
        if raw.startswith('{'):
            composition = json.loads(raw)
        else:
            rows = []
            for chunk in raw.split(','):
                match = re.fullmatch(r'\s*([A-Z][a-z]?)\s+([0-9.eE+-]+)\s*', chunk)
                if not match:
                    raise ValueError(obj.Name + ': неверная запись состава: ' + chunk)
                rows.append({'element': match[1], 'fraction': float(match[2])})
            composition = {'basis': 'mass', 'components': rows}
        value = {'id': str(getattr(obj, 'Geant4MaterialId', '')) or material_id(name),
                 'name': name, 'density': float(obj.Density_g_cm3), 'composition': composition,
                 'state': str(getattr(obj, 'MaterialState', 'solid')),
                 'provenance': str(getattr(obj, 'MaterialProvenance', ''))}
        temperature = str(getattr(obj, 'Geant4GasTemperature', '')).strip()
        if temperature:
            value['extensions'] = {'JINR_gas': {'temperature_K': float(temperature)}}
        return validate(value)
    except (AttributeError, TypeError, json.JSONDecodeError) as error:
        raise ValueError(obj.Name + ': нужны Density_g_cm3 и Composition (JSON или «Ca 0.15, O 0.5, Si 0.35»).') from error


def save_and_assign(targets, definition, original_name=None):
    import G4Materials as materials
    targets = list({(o.Document.Name, o.Name): o for o in map(materials.assignment_target, targets)}.values())
    if not targets or len({o.Document.Name for o in targets}) != 1:
        raise ValueError('Выдели детали одного документа.')
    value = validate(definition)
    doc = targets[0].Document
    stored = definitions(doc)
    old_name = original_name or value['name']
    if old_name != value['name'] and value['name'] in stored:
        raise ValueError('Материал с таким названием уже существует.')
    if any(v['id'] == value['id'] and n not in (value['name'], old_name) for n, v in stored.items()):
        raise ValueError('Материал с таким ID уже существует.')
    stored.pop(old_name, None)
    stored[value['name']] = value
    uses = [obj for obj in doc.Objects if str(getattr(obj, 'Material', '')) == old_name
            or str(getattr(obj, materials.PROPERTY, '')) == old_name]
    targets = list({obj.Name: obj for obj in targets + uses}.values())
    doc.openTransaction('Создать материал Geant4')
    try:
        library = doc.getObject(LIBRARY)
        if library is None:
            library = doc.addObject('App::FeaturePython', LIBRARY)
            library.Label = 'Материалы Geant4'
        set_property(library, 'App::PropertyString', 'Definitions', json.dumps(stored, ensure_ascii=False))
        for obj in targets:
            apply_properties(obj, value)
        catalog = materials.load_catalog(doc)
        for obj in targets:
            materials.ensure_property(obj, catalog['names'])
            set_property(obj, 'App::PropertyEnumeration', materials.PROPERTY, value['name'])
        import SceneSettings
        settings_obj = doc.getObject(SceneSettings.OBJECT)
        if settings_obj is not None:
            settings = SceneSettings.read(doc)
            if settings.get('world_material') == old_name:
                settings['world_material'] = value['name']
                set_property(settings_obj, 'App::PropertyString', 'Settings', json.dumps(settings, ensure_ascii=False))
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise


def resolve_definition(obj, name):
    import G4Materials as materials
    visited = set()
    while obj is not None:
        target = materials.assignment_target(obj)
        key = (target.Document.Name, target.Name)
        if key in visited:
            break
        visited.add(key)
        if str(getattr(target, 'Material', '')).strip() == name:
            return from_properties(target)
        obj = getattr(target, 'Base', None) if target.TypeId == 'Part::Cut' else None
    raise ValueError(name + ': не найдено определение материала в свойствах тела')


def delete(doc, name):
    import G4Materials as materials
    if any(str(getattr(obj, 'Material', '')) == name or
           str(getattr(obj, materials.PROPERTY, '')) == name for obj in doc.Objects):
        raise ValueError('Нельзя удалить используемый материал.')
    import SceneSettings
    if SceneSettings.read(doc).get('world_material') == name:
        raise ValueError('Материал используется миром.')
    values = definitions(doc)
    values.pop(name, None)
    library = doc.getObject(LIBRARY)
    if library:
        doc.openTransaction('Удалить материал Geant4')
        try:
            set_property(library, 'App::PropertyString', 'Definitions', json.dumps(values, ensure_ascii=False))
            doc.commitTransaction()
        except Exception:
            doc.abortTransaction()
            raise
