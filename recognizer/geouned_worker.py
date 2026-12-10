#!/usr/bin/env python3
"""FreeCAD-side bridge: validated GEOUNED decomposition -> ordinary BREP/union graph."""
import argparse
import hashlib
import importlib
import json
import logging
import math
import os
from pathlib import Path
import shutil
import sys
import types


class GeounedDecomposer:
    MAX_PIECES = 512

    def __init__(self):
        # AppImage's `python` entry point exposes FreeCAD's module directory here.
        library = os.environ.get('PATH_TO_FREECAD_LIBDIR')
        if library:
            sys.path.append(library)
        import FreeCAD
        import Part
        self.part = Part
        for home in (FreeCAD.getHomePath(), FreeCAD.getResourceDir()):
            sys.path.append(str(Path(home) / 'Mod' / 'Part'))
        root = Path(__file__).resolve().parent / 'third_party' / 'GEOUNED'
        namespace = '_cad_geouned'
        # Load the unmodified decomposition modules without importing upstream's
        # CLI/MCNP/OpenMC entry points or querying installed package metadata.
        for name, path in ((namespace, root), (namespace + '.GEOUNED', root / 'GEOUNED')):
            module = types.ModuleType(name)
            module.__path__ = [str(path)]
            sys.modules[name] = module
        self.split = importlib.import_module(namespace + '.GEOUNED.decompose.decom_one').SplitSolid
        settings = importlib.import_module(namespace + '.GEOUNED.utils.data_classes')
        self.options = settings.Options()
        self.tolerances = settings.Tolerances()
        self.numeric_format = settings.NumericFormat()

    def decompose(self, filename):
        shape = self.part.Shape()
        shape.read(str(filename))
        if shape.isNull() or not shape.isValid() or not shape.Solids:
            raise ValueError(str(filename) + ': invalid or empty input solid')
        volume = abs(shape.Volume)
        if not math.isfinite(volume) or volume <= 0:
            raise ValueError(str(filename) + ': input volume must be positive')
        # Do not allow upstream to mutate the original topology.
        result, status = self.split(self.part.makeCompound([s.copy() for s in shape.Solids]),
                                    shape.BoundBox, self.options, self.tolerances, self.numeric_format)
        if status:
            raise ValueError(str(filename) + ': GEOUNED reported decomposition status ' + str(status))
        pieces = result.Solids
        if not pieces or len(pieces) > self.MAX_PIECES:
            raise ValueError(str(filename) + ': GEOUNED piece count outside 1..' + str(self.MAX_PIECES))
        for piece in pieces:
            if not piece.isValid() or not piece.isClosed() or not math.isfinite(piece.Volume) or piece.Volume <= 0:
                raise ValueError(str(filename) + ': invalid GEOUNED piece')
        rebuilt = pieces[0].copy() if len(pieces) == 1 else pieces[0].multiFuse(pieces[1:])
        tolerance = max(1e-9, volume * 1e-8)
        if not rebuilt.isValid() or abs(rebuilt.Volume - volume) > tolerance:
            raise ValueError(str(filename) + ': GEOUNED changed the solid volume')
        # A volume sum can hide missing/overlapping pieces. Check the actual
        # symmetric difference, exactly as for native primitive recognition.
        for a, b in ((shape, rebuilt), (rebuilt, shape)):
            difference = a.cut(b)
            if not difference.isNull() and not difference.isValid():
                raise ValueError(str(filename) + ': invalid decomposition comparison')
            if abs(difference.Volume) > tolerance:
                raise ValueError(str(filename) + ': GEOUNED reconstruction differs from BREP')
        return pieces


class ManifestDecomposer:
    def __init__(self, source, plan, output):
        self.source = source.resolve()
        self.folder = self.source.parent
        self.output = output.resolve()
        if self.output == self.source:
            raise ValueError('Prepared manifest must differ from original input')
        self.output.parent.mkdir(parents=True, exist_ok=True)
        self.geometry = self.output.parent / 'geometry'
        self.geometry.mkdir(exist_ok=True)
        self.unsupported = {Path(row['brep']).resolve(): row['object'].rsplit('/', 1)[-1]
                            for row in plan['unsupported']}
        self.cache = {}
        self.backend = None
        self.generated = 0

    def copy_or_split(self, relative):
        path = (self.folder / relative).resolve()
        if Path(relative).is_absolute() or self.folder not in path.parents:
            raise ValueError('BREP path must stay within input directory: ' + relative)
        if path in self.cache:
            return self.cache[path]
        if path in self.unsupported:
            if self.backend is None:
                self.backend = GeounedDecomposer()
            try:
                pieces = self.backend.decompose(path)
            except Exception as error:
                raise ValueError(self.unsupported[path] + ': ' + str(error)) from error
            paths = []
            for piece in pieces:
                target = self.geometry / ('part_%06d.brep' % self.generated)
                self.generated += 1
                piece.exportBrep(str(target))
                paths.append(target.relative_to(self.output.parent).as_posix())
            print('GEOUNED: ' + self.unsupported[path] + ' -> ' + str(len(paths)) + ' verified pieces', flush=True)
        else:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            target = self.geometry / (digest + '.brep')
            if not target.exists():
                shutil.copyfile(path, target)
            paths = [target.relative_to(self.output.parent).as_posix()]
        self.cache[path] = paths
        return paths

    def expand(self, nodes):
        occupied = set(nodes)
        def allocate():
            number = len(occupied)
            while True:
                name = '__geouned_' + str(number)
                if name not in occupied:
                    occupied.add(name)
                    return name
                number += 1
        for key, node in list(nodes.items()):
            if 'brep' not in node:
                continue
            paths = self.copy_or_split(node['brep'])
            material = {'material': node['material']} if 'material' in node else {}
            if len(paths) == 1:
                nodes[key] = dict(material, brep=paths[0])
                continue
            leaves = []
            for path in paths:
                name = allocate()
                nodes[name] = {'brep': path}
                leaves.append(name)
            # Balanced trees keep both C++ and Geant4 recursion bounded.
            def union(ids, result):
                middle = len(ids) // 2
                sides = []
                for group in (ids[:middle], ids[middle:]):
                    if len(group) == 1:
                        sides.append(group[0])
                    else:
                        child = allocate()
                        union(group, child)
                        sides.append(child)
                nodes[result] = {'operation': 'union', 'base': sides[0], 'tool': sides[1]}
            union(leaves, key)
            nodes[key].update(material)

    def run(self):
        document = json.loads(self.source.read_text(encoding='utf-8'))
        if isinstance(document['objects'], list):
            for part in document['objects']:
                self.expand(part['objects'])
        else:
            self.expand(document['objects'])
        self.output.write_text(json.dumps(document, ensure_ascii=False, allow_nan=False, indent=2) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    # Upstream loggers are independent of the FreeCAD document/UI.
    logging.basicConfig(level=logging.WARNING)
    try:
        plan = json.loads(args.plan.read_text(encoding='utf-8'))
        ManifestDecomposer(args.input, plan, args.output).run()
        return 0
    except Exception as error:
        print('GEOUNED decomposition failed: ' + str(error), file=sys.stderr, flush=True)
        return 1


if __name__ == '__main__':
    sys.exit(main())
