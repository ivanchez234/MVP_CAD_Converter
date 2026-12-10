# -*- coding: utf-8 -*-
"""Resolve physical parents from explicit paths, otherwise exact solid containment."""


def assign(parts, sources, world_shape):
    paths, shapes = {}, {}
    by_id = {part['id']: part for part in parts}
    for part in parts:
        obj = sources[part['id']]
        path = str(getattr(obj, 'Geant4Path', '')).strip().strip('/')
        if path:
            paths.setdefault(path, []).append(part['id'])
        shapes[part['id']] = world_shape(obj)
    for part in parts:
        key = part['id']
        path = str(getattr(sources[key], 'Geant4Path', '')).strip().strip('/')
        parent = None
        if path:
            parent_path = path.rsplit('/', 1)[0] if '/' in path else ''
            if parent_path in paths:
                candidates = paths[parent_path]
                if len(candidates) == 1:
                    parent = candidates[0]
                else:
                    child = shapes[key]
                    matches = [candidate for candidate in candidates if candidate != key and
                               abs(child.cut(shapes[candidate]).Volume) <= max(1e-9, child.Volume * 1e-8)]
                    if len(matches) != 1:
                        raise ValueError(key + ': неоднозначный родитель по Geant4Path: ' + parent_path)
                    parent = matches[0]
            elif parent_path and parent_path.lower() != 'world':
                raise ValueError(key + ': выдели также родительское тело ' + parent_path)
        else:
            child = shapes[key]
            volume = child.Volume
            candidates = []
            for other, shape in shapes.items():
                if other == key or shape.Volume <= volume + max(1e-9, volume * 1e-8):
                    continue
                # The bounding box only prunes candidates. Solid subtraction
                # decides containment, including cavities and rotated volumes.
                a, b = child.BoundBox, shape.BoundBox
                if (a.XMin < b.XMin-1e-6 or a.YMin < b.YMin-1e-6 or a.ZMin < b.ZMin-1e-6 or
                        a.XMax > b.XMax+1e-6 or a.YMax > b.YMax+1e-6 or a.ZMax > b.ZMax+1e-6):
                    continue
                if abs(child.cut(shape).Volume) <= max(1e-9, volume * 1e-8):
                    candidates.append((shape.Volume, other))
            candidates.sort()
            if candidates:
                if len(candidates) > 1 and abs(candidates[0][0] - candidates[1][0]) <= max(1e-9, volume*1e-8):
                    raise ValueError(key + ': неоднозначная вложенность; задай Geant4Path.')
                parent = candidates[0][1]
        part['parent'] = parent
    for key in by_id:
        seen = set()
        current = key
        while current is not None:
            if current in seen:
                raise ValueError('Цикл вложенности: ' + key)
            seen.add(current)
            current = by_id[current]['parent']
