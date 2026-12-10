# -*- coding: utf-8 -*-
"""Physical-volume metadata kept on the selected FreeCAD body."""
import json
import math
import re
import G4Materials as Materials
from CustomMaterials import resolve_definition, set_property

DETECTOR_EXTENSION = 'JINR_detector'
QUANTITIES = ('energy_deposit', 'dose', 'spectrum', 'effective_dose')
QUANTITY_LABELS = (('energy_deposit', 'Вклад энергии'), ('dose', 'Доза'),
                   ('spectrum', 'Спектр'), ('effective_dose', 'Эффективная доза'))
CONVERSION_GEOMETRIES = ('AP', 'PA', 'LLAT', 'RLAT', 'ROT', 'ISO', 'WORST')
DEFAULT_CONVERSION = {'standard': 'ICRP-116', 'geometry': 'WORST'}
PARTICLES = ('all', 'gamma', 'neutron', 'e-', 'e+', 'proton', 'alpha')
DEFAULT_SPECTRUM = {'min_MeV': 1e-9, 'max_MeV': 1e3, 'bins': 60, 'scale': 'log'}


def validate_detector(value, enabled=True):
    name = value.get('name', '')
    if not isinstance(name, str) or (name and not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_-]{0,63}', name)):
        raise ValueError('Имя детектора: латиница, цифры, _, первая буква не цифра.')
    quantities = value.get('quantities', [])
    particles = value.get('particles', ['all'])
    if not isinstance(quantities, list) or any(q not in QUANTITIES for q in quantities) or len(set(quantities)) != len(quantities):
        raise ValueError('Допустимые величины: energy_deposit, dose, spectrum, effective_dose. Обнови настройки детектора.')
    if enabled and not quantities:
        raise ValueError('Выбери хотя бы одну измеряемую величину.')
    if not isinstance(particles, list) or not particles or any(not isinstance(p, str) or not re.fullmatch(r'[A-Za-z0-9_+\-]+', p) for p in particles) or len(set(particles)) != len(particles):
        raise ValueError('Выбери допустимые частицы.')
    result = {'quantities': quantities, 'particles': particles}
    if name:
        result['name'] = name
    if 'spectrum' in quantities:
        spectrum = value.get('spectrum', DEFAULT_SPECTRUM)
        if not isinstance(spectrum, dict) or set(spectrum) != set(DEFAULT_SPECTRUM):
            raise ValueError('Спектр: нужны min_MeV, max_MeV, bins и scale.')
        low, high, bins = spectrum['min_MeV'], spectrum['max_MeV'], spectrum['bins']
        if (isinstance(low, bool) or isinstance(high, bool) or not isinstance(low, (int,float)) or not isinstance(high, (int,float))
                or not math.isfinite(low) or not math.isfinite(high) or low < 0 or high <= low):
            raise ValueError('Спектр: 0 ≤ min_MeV < max_MeV, значения должны быть конечными.')
        if isinstance(bins, bool) or not isinstance(bins, int) or bins <= 0:
            raise ValueError('Число бинов должно быть положительным целым.')
        if spectrum['scale'] not in ('log', 'linear') or (spectrum['scale'] == 'log' and low <= 0):
            raise ValueError('Шкала: log или linear; для log min_MeV должен быть больше нуля.')
        result['spectrum'] = dict(spectrum)
    if 'effective_dose' in quantities:
        result['conversion'] = validate_conversion(value.get('conversion', DEFAULT_CONVERSION))
    return result


def validate_conversion(value):
    if not isinstance(value, dict) or set(value) - set(DEFAULT_CONVERSION):
        raise ValueError('Conversion: нужен объект со standard и geometry.')
    result = dict(DEFAULT_CONVERSION, **value)
    if result['standard'] != 'ICRP-116' or result['geometry'] not in CONVERSION_GEOMETRIES:
        raise ValueError('Эффективная доза: стандарт ICRP-116; геометрия AP, PA, LLAT, RLAT, ROT, ISO или WORST.')
    return result


def export_metadata(obj, material):
    target = Materials.assignment_target(obj)
    result = {}
    if material:
        result['material_name'] = Materials.display_name(material)
        if not material.startswith('G4_'):
            result['material_definition'] = resolve_definition(target, material)
    if bool(getattr(target, 'Geant4Sensitive', False)):
        value = {
            'name': str(getattr(target, 'Geant4DetectorName', '')),
            'quantities': list(getattr(target, 'Geant4DetectorQuantities', [])),
            'particles': list(getattr(target, 'Geant4DetectorParticles', ['all']))}
        if 'spectrum' in value['quantities']:
            value['spectrum'] = json.loads(str(getattr(target, 'Geant4DetectorSpectrum', json.dumps(DEFAULT_SPECTRUM))))
        if 'effective_dose' in value['quantities']:
            value['conversion'] = json.loads(str(getattr(target, 'Geant4DetectorConversion', json.dumps(DEFAULT_CONVERSION))))
        result['detector'] = validate_detector(value)
    return result


def assign_detector(targets, enabled, name, quantities, particles=None, spectrum=None, conversion=None):
    definition = validate_detector({'name': name, 'quantities': quantities,
                                    'particles': ['all'] if particles is None else particles,
                                    'spectrum': DEFAULT_SPECTRUM if spectrum is None else spectrum,
                                    'conversion': DEFAULT_CONVERSION if conversion is None else conversion}, enabled)
    unique = list({(o.Document.Name, o.Name): o for o in map(Materials.assignment_target, targets)}.values())
    if not unique or len({o.Document.Name for o in unique}) != 1:
        raise ValueError('Выдели тела одного документа.')
    doc = unique[0].Document
    doc.openTransaction('Назначить детектор Geant4')
    try:
        occupied = {str(getattr(obj, 'Geant4DetectorName', '')) for obj in doc.Objects
                    if obj not in unique and bool(getattr(obj, 'Geant4Sensitive', False))}
        for index, target in enumerate(unique, 1):
            target_name = name if len(unique) == 1 or not name else (name[:54] + '_' + str(index))
            if enabled and target_name and target_name in occupied:
                raise ValueError('Имя детектора уже используется: ' + target_name)
            if enabled and target_name:
                occupied.add(target_name)
            set_property(target, 'App::PropertyBool', 'Geant4Sensitive', enabled)
            set_property(target, 'App::PropertyString', 'Geant4DetectorName', target_name)
            set_property(target, 'App::PropertyStringList', 'Geant4DetectorQuantities', definition['quantities'])
            set_property(target, 'App::PropertyStringList', 'Geant4DetectorParticles', definition['particles'])
            if spectrum is not None or 'spectrum' in definition:
                set_property(target, 'App::PropertyString', 'Geant4DetectorSpectrum',
                             json.dumps(definition.get('spectrum', spectrum), allow_nan=False))
            if 'conversion' in definition:
                set_property(target, 'App::PropertyString', 'Geant4DetectorConversion',
                             json.dumps(definition['conversion'], allow_nan=False))
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise
