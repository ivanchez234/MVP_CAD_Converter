# -*- coding: utf-8 -*-
"""Optional world-wide scoring grid; independent of geometry and GUI."""
import math
import Geant4Metadata

EXTENSION = 'JINR_scoring'
DEFAULT = {
    'name': 'ScoringGrid', 'step_mm': [100.0, 100.0, 100.0],
    'quantities': ['energy_deposit', 'dose'], 'particles': ['all'],
}


def validate(value):
    if not isinstance(value, dict):
        raise ValueError('Сетка должна быть объектом JSON.')
    allowed = {'name', 'region', 'step_mm', 'quantities', 'particles', 'spectrum', 'conversion'}
    unknown = set(value) - allowed
    if unknown:
        raise ValueError('Неизвестные поля сетки: ' + ', '.join(sorted(unknown)))
    region = value.get('region', 'world')
    if region != 'world':
        if not isinstance(region, dict) or set(region) - {'center', 'size'}:
            raise ValueError('Область сетки: объект с center и size в мировых координатах, мм.')
        for key, vector in [('center', region.get('center', [0, 0, 0])), ('size', region.get('size'))]:
            if (not isinstance(vector, list) or len(vector) != 3 or
                    any(isinstance(x, bool) or not isinstance(x, (float, int)) or
                        not math.isfinite(x) or (key == 'size' and x <= 0) for x in vector)):
                raise ValueError('Область сетки: center — три конечных числа; size — три положительных размера.')
    step = value.get('step_mm')
    if (not isinstance(step, list) or len(step) != 3 or
            any(isinstance(x, bool) or not isinstance(x, (float, int)) or
                not math.isfinite(x) or x <= 0 for x in step)):
        raise ValueError('Шаг сетки: три конечных положительных числа, в мм.')
    scoring = dict(value)
    scoring['name'] = value.get('name', DEFAULT['name'])
    if not scoring['name']:
        raise ValueError('Задай имя сетки латиницей.')
    scoring.setdefault('particles', ['all'])
    # Quantities, particles and spectrum follow exactly the detector rules.
    result = Geant4Metadata.validate_detector(scoring)
    result['step_mm'] = list(step)
    # Legacy FCStd stored region='world'. The standard omits it for the full world.
    if isinstance(region, dict):
        result['region'] = {'center': list(region.get('center', [0, 0, 0])), 'size': list(region['size'])}
    return result


def save(doc, enabled, value=None):
    import SceneSettings
    SceneSettings.save(doc, {'scoring_grid': validate(value) if enabled else None})


def read(doc):
    import SceneSettings
    value = SceneSettings.read(doc).get('scoring_grid')
    return validate(value) if value is not None else None
