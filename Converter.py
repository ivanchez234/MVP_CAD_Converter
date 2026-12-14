# -*- coding: utf-8 -*-
"""FreeCAD -> JSON manifest + external, exact OCCT BREP files.

Commands.py remains compatible: Converter.inspect_geometry(selected_object).
Default output: <directory containing Converter.py>/exchange/scene.json.
Other entry point: export_geometry(objects, optional_manifest_path).

JSON objects is an array of selected physical parts. Each part has an ID,
material and its own objects dictionary of BREP paths and binary operations.
Body/group containers are flattened. Only the final result in each part is a
physical volume; geometry references are resolved within that part.
BREP leaves are stored in world coordinates (mm), with no JSON transforms.
Pad/Pocket use saved tools; other PartDesign stages extract exact volume
changes on copied shapes. The document is never changed or recomputed.
"""
import hashlib
import heapq
import json
import os
import shutil
from pathlib import Path
import tempfile
import time

import FreeCAD as App
import G4Materials as Materials

EXPORT_FORMAT = "objects + binary operations"
ADDON_DIR = Path(__file__).resolve().parent
EXCHANGE_DIR = ADDON_DIR / "exchange"
DEFAULT_JSON_PATH = EXCHANGE_DIR / "scene.json"
_recognizer_process = None
_SKIP_TYPES = {"App::Origin", "App::Line", "App::Plane", "Sketcher::SketchObject"}
_BINARY = {"Part::Cut": "difference", "Part::Fuse": "union",
           "Part::Common": "intersection"}
_MULTI = {"Part::MultiFuse": "union", "Part::MultiCommon": "intersection"}


def _checkpoint(filename, message):
    # A closed file survives a native crash much better than GUI console output.
    # Native OCCT/FreeCAD faults cannot be caught by Python try/except.
    with open(filename.parent / "export.log", "a", encoding="utf-8") as stream:
        stream.write(time.strftime("%Y-%m-%d %H:%M:%S") + " " + message + "\n")


def _id(obj):
    return obj.Document.Name + "::" + obj.Name


def _is_document_object(value):
    return hasattr(value, "Document") and hasattr(value, "Name")


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _atomic_json(data, filename):
    fd, name = tempfile.mkstemp(prefix=".scene-", suffix=".tmp", dir=str(filename.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, str(filename))
    finally:
        if os.path.exists(name):
            os.remove(name)


def _write_export_report(filename, payload):
    report = dict(payload)
    report.setdefault("format", "mvp-cad-converter-export-report")
    report.setdefault("version", 1)
    report.setdefault("generated_at", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    path = filename.parent / "export_report.json"
    _atomic_json(report, path)
    return path


def _reset_output(filename):
    """Clear generated output only; never recursively clear an arbitrary parent."""
    parent = filename.parent
    if parent.is_symlink():
        raise ValueError("Папка экспорта не должна быть символической ссылкой: " + str(parent))
    parent.mkdir(parents=True, exist_ok=True)
    if filename == DEFAULT_JSON_PATH:
        targets = list(parent.iterdir())
    else:
        targets = [filename, parent / (filename.stem + "_geometry"), parent / "export.log"]
    for target in targets:
        if target.is_symlink():
            target.unlink()  # remove the link, never its destination
        elif target.is_dir():
            shutil.rmtree(str(target))
        elif target.exists():
            target.unlink()


class _Exporter:
    def __init__(self, filename):
        self.filename = filename
        self.geometry_dir = filename.parent / (filename.stem + "_geometry")
        self.objects = {}
        self.sources = {}
        self.dependency_ids = {}
        self.synthetic = {}
        self.geometries = {}
        self.warnings = []
        self.new_files = 0
        self.reused_files = 0
        self.material_catalog = Materials.load_catalog()
        self.allowed_materials = set(self.material_catalog["names"])
        _checkpoint(filename, "MATERIAL_CATALOG Geant4="
                    + str(self.material_catalog.get("geant4_version", "unknown")))

    def warn(self, obj, message):
        self.warnings.append({"object": _id(obj), "message": str(message)})
        _checkpoint(self.filename, "WARNING " + _id(obj) + " " + str(message))

    @staticmethod
    def skipped(obj):
        if (obj.Name == "G4MaterialLibrary" and "Definitions" in obj.PropertiesList) or (obj.Name == "G4SceneSettings" and "Settings" in obj.PropertiesList):
            return True
        return obj.TypeId in _SKIP_TYPES or obj.TypeId.startswith("PartDesign::" + "Plane") \
            or obj.TypeId in ("PartDesign::Line", "PartDesign::Point", "PartDesign::CoordinateSystem")

    @staticmethod
    def check_link(obj):
        if obj.TypeId.startswith("App::Link") or "LinkedObject" in obj.PropertiesList:
            raise ValueError("App::Link/Link arrays are not supported yet: " + _id(obj))

    @staticmethod
    def has_shape(obj):
        return hasattr(obj, "Shape") and not obj.Shape.isNull()

    def relation(self, obj):
        """Return relation, ordered dependencies; never infer a primitive type."""
        typ = obj.TypeId
        if typ == "PartDesign::Body":
            tip = getattr(obj, "Tip", None)
            if tip is None:
                raise ValueError("Body has no Tip: " + _id(obj))
            return {"kind": "body", "result": _id(tip)}, [tip]
        if typ in ("App::Part", "App::DocumentObjectGroup",
                   "App::DocumentObjectGroupPython"):
            children = [o for o in obj.Group if not self.skipped(o)]
            return {"kind": "group", "children": [_id(o) for o in children]}, children
        if typ in _BINARY:
            base, tool = obj.Base, obj.Tool
            if base is None or tool is None:
                raise ValueError("Boolean operand missing: " + _id(obj))
            return {"kind": _BINARY[typ], "base": _id(base), "tool": _id(tool)}, [base, tool]
        if typ in _MULTI:
            operands = list(obj.Shapes)
            if not operands:
                raise ValueError("Empty Boolean operation: " + _id(obj))
            return {"kind": _MULTI[typ], "operands": [_id(o) for o in operands]}, operands
        # BaseFeature identifies the previous solid, unlike OutList, which may
        # also include pattern originals, supports and unrelated references.
        base = getattr(obj, "BaseFeature", None)
        if typ.startswith("PartDesign::") and base is not None:
            return {"kind": "delta", "base": _id(base)}, [base]
        if typ == "PartDesign::Pocket":
            raise ValueError("Pocket has no BaseFeature: " + _id(obj))
        if typ.startswith("PartDesign::") and typ != "PartDesign::Pad":
            self.warn(obj, "No unambiguous base; exporting independent source BREP")
        return None, []

    def store_shape(self, obj, shape=None, feature_local=False, world_space=False):
        context = _id(obj) + (".delta" if world_space else
                              ".AddSubShape" if feature_local else ".Shape")
        _checkpoint(self.filename, "READ_SHAPE " + context)
        if shape is None:
            shape = obj.Shape
        if world_space:
            world = App.Placement()
        elif hasattr(obj, "Placement"):
            if not hasattr(obj, "getGlobalPlacement"):
                raise ValueError("Global placement unavailable: " + _id(obj))
            world = obj.getGlobalPlacement()
            if not feature_local:
                world = world.multiply(obj.Placement.inverse())
        else:
            raise ValueError("Cannot establish geometry coordinate frame: " + _id(obj))
        # Bake placement into the copied BREP so JSON needs no transform fields.
        shape = shape.copy()
        shape.Placement = world.multiply(shape.Placement)
        self.geometry_dir.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=".shape-", suffix=".brep",
                                         dir=str(self.geometry_dir))
        os.close(fd)
        try:
            _checkpoint(self.filename, "WRITE_BREP_BEGIN " + context)
            shape.exportBrep(temporary)
            _checkpoint(self.filename, "WRITE_BREP_END " + context)
            size = os.path.getsize(temporary)
            if size == 0:
                raise ValueError("Empty BREP for " + _id(obj))
            digest = _sha256(temporary)
            geometry_id = "sha256:" + digest
            target = self.geometry_dir / (digest + ".brep")
            if target.is_file() and _sha256(target) == digest:
                self.reused_files += 1
            else:
                os.replace(temporary, str(target))
                self.new_files += 1
            self.geometries[geometry_id] = {
                "file": target.relative_to(self.filename.parent).as_posix(),
                "format": "occt-brep-ascii", "sha256": digest, "size_bytes": size}
            return geometry_id
        finally:
            if os.path.exists(temporary):
                os.remove(temporary)

    def shape_record(self, obj, shape=None, feature_local=False, world_space=False):
        geometry_id = self.store_shape(obj, shape, feature_local, world_space)
        return {"brep": self.geometries[geometry_id]["file"]}

    def add_synthetic(self, owner, suffix, record):
        key = _id(owner) + "::" + suffix
        if key in self.synthetic:
            raise ValueError("Synthetic ID collision: " + key)
        self.synthetic[key] = (owner, record)
        return key

    @staticmethod
    def world_shape(obj):
        shape = obj.Shape.copy()
        parent = obj.getGlobalPlacement().multiply(obj.Placement.inverse())
        shape.Placement = parent.multiply(shape.Placement)
        return shape

    def delta_operation(self, obj, base):
        # Simple extrusions retain their original tools (often recognizable
        # primitives). Do not assume pattern/fillet AddSubShape is a full tool.
        if obj.TypeId in ("PartDesign::Pad", "PartDesign::Pocket"):
            try:
                tool = getattr(obj, "AddSubShape", None)
                usable = tool is not None and not tool.isNull() and bool(tool.Solids)
            except Exception as exc:
                usable = False
                self.warn(obj, "Cannot read AddSubShape: " + str(exc))
            if usable:
                tool_id = self.add_synthetic(
                    obj, "tool", self.shape_record(obj, tool, feature_local=True))
                kind = "union" if obj.TypeId == "PartDesign::Pad" else "difference"
                return {"kind": kind, "base": _id(base), "tool": tool_id}
            self.warn(obj, "AddSubShape unavailable; extracting exact volume differences")

        _checkpoint(self.filename, "EXTRACT_DELTA_BEGIN " + _id(obj))
        before, after = self.world_shape(base), self.world_shape(obj)
        removed, added = before.cut(after), after.cut(before)
        current = _id(base)
        remove_id = add_id = None
        for suffix, shape in (("removed", removed), ("added", added)):
            if shape.isNull() or not shape.Solids:
                continue
            if not shape.isValid():
                raise ValueError("Invalid extracted volume: " + _id(obj) + "::" + suffix)
            key = self.add_synthetic(obj, suffix, self.shape_record(
                obj, shape, world_space=True))
            if suffix == "removed":
                remove_id = key
            else:
                add_id = key
        if remove_id and add_id:
            current = self.add_synthetic(obj, "after_removal", {
                "operation": {"kind": "difference", "base": current, "tool": remove_id}
            })
        _checkpoint(self.filename, "EXTRACT_DELTA_END " + _id(obj))
        if add_id:
            return {"kind": "union", "base": current, "tool": add_id}
        if remove_id:
            return {"kind": "difference", "base": current, "tool": remove_id}
        # Identity is a union of one operand; no duplicate BREP or custom opcode.
        return {"kind": "union", "operands": [current]}

    def prepare(self, obj):
        _checkpoint(self.filename, "BEGIN_OBJECT " + _id(obj) + " " + obj.TypeId)
        self.check_link(obj)
        if self.skipped(obj):
            raise ValueError("Select a solid/body/group, not a sketch or datum: " + _id(obj))
        if any(str(s).lower() in ("invalid", "error") for s in getattr(obj, "State", [])):
            raise ValueError("FreeCAD object has an error; recompute/fix it first: " + _id(obj))
        operation, deps = self.relation(obj)
        # Deduplicate references while preserving Boolean operand order in op.
        deps = list({_id(dep): dep for dep in deps}.values())
        record = {}
        material = Materials.material_for_export(obj, self.allowed_materials)
        if material:
            record["material"] = material
        if operation is not None:
            record["operation"] = operation
        container = operation and operation["kind"] in ("body", "group")
        if not container:
            state = {str(s).lower() for s in getattr(obj, "State", [])}
            # Plain Part::Feature stores a ready Shape (e.g. imported STEP).
            # Adding metadata may touch it even though there is no parametric
            # operation to rebuild. Never clear its state or recompute the CAD.
            static_shape = (obj.TypeId == "Part::Feature" and not deps
                            and getattr(obj, "Proxy", None) is None
                            and not getattr(obj, "ExpressionEngine", []))
            if "recompute" in state or ("touched" in state and not static_shape):
                raise ValueError("Объект %s требует пересчёта геометрии. "
                                 "Выполни пересчёт документа в FreeCAD и повтори экспорт."
                                 % _id(obj))
            if "touched" in state:
                _checkpoint(self.filename, "STATIC_SHAPE_TOUCHED " + _id(obj)
                            + " exporting existing Shape without recomputation")
            if not self.has_shape(obj):
                raise ValueError("Object has no non-null Shape: " + _id(obj))
            if operation and operation["kind"] == "delta":
                record["operation"] = self.delta_operation(obj, deps[0])
            elif operation is None:
                record.update(self.shape_record(obj))
        _checkpoint(self.filename, "END_OBJECT " + _id(obj))
        return record, deps

    def traverse(self, roots):
        # Explicit DFS stack avoids Python recursion limits on long histories.
        states = {}
        for root in roots:
            stack = [(root, False)]
            while stack:
                obj, finish = stack.pop()
                key = _id(obj)
                if finish:
                    states[key] = 2
                    continue
                state = states.get(key, 0)
                if state == 2:
                    continue
                if state == 1:
                    raise ValueError("Cyclic modelling dependency: " + key)
                record, deps = self.prepare(obj)
                self.objects[key] = record
                self.sources[key] = obj
                self.dependency_ids[key] = [_id(dep) for dep in deps]
                states[key] = 1
                stack.append((obj, True))
                stack.extend((dep, False) for dep in reversed(deps))
        for key, (owner, record) in self.synthetic.items():
            if key in self.objects:
                raise ValueError("Synthetic ID collision: " + key)
            self.objects[key] = record
            self.sources[key] = owner
        # The serialized Boolean expression is the sole source of dependencies.
        # This includes synthetic tools and mixed addition/removal intermediates.
        for key, record in self.objects.items():
            op = record.get("operation", {})
            kind = op.get("kind")
            if kind in ("union", "difference", "intersection"):
                deps = op.get("operands", [op.get("base"), op.get("tool")])
            elif kind == "body":
                deps = [op["result"]]
            elif kind == "group":
                deps = op["children"]
            else:
                deps = []
            self.dependency_ids[key] = list(dict.fromkeys(deps))
        # Stable topological order: independent branches follow the document's
        # object creation sequence, regardless of GUI selection/OutList order.
        documents = {obj.Document.Name: obj.Document for obj in self.sources.values()}
        positions = {}
        for name, doc in documents.items():
            for index, obj in enumerate(getattr(doc, "Objects", [])):
                positions[_id(obj)] = index
        def priority(key):
            return (self.sources[key].Document.Name,
                    positions.get(_id(self.sources[key]), len(positions)), key)
        counts = {key: len(deps) for key, deps in self.dependency_ids.items()}
        users = {key: [] for key in self.objects}
        for key, deps in self.dependency_ids.items():
            for dep in deps:
                users[dep].append(key)
        ready = [priority(key) for key, count in counts.items() if count == 0]
        heapq.heapify(ready)
        order = []
        while ready:
            key = heapq.heappop(ready)[2]
            order.append(key)
            for consumer in users[key]:
                counts[consumer] -= 1
                if counts[consumer] == 0:
                    heapq.heappush(ready, priority(consumer))
        if len(order) != len(self.objects):
            raise ValueError("Cyclic modelling dependency")
        self.objects = {key: self.objects[key] for key in order}


    def simple_objects(self):
        """Flatten internal containers and n-ary operations for the public JSON."""
        def resolve(key):
            seen = set()
            while self.objects[key].get("operation", {}).get("kind") == "body":
                if key in seen:
                    raise ValueError("Cyclic Body reference: " + key)
                seen.add(key)
                key = self.objects[key]["operation"]["result"]
            if self.objects[key].get("operation", {}).get("kind") == "group":
                raise ValueError("A group cannot be used as a Boolean operand: " + key)
            return key

        result = {}
        for key, record in self.objects.items():
            op = record.get("operation")
            if op and op["kind"] in ("body", "group"):
                continue
            if op is None:
                node = {"brep": record["brep"]}
            else:
                operands = op.get("operands")
                if operands is None:
                    operands = [op["base"], op["tool"]]
                operands = [resolve(k) for k in operands]
                current = operands[0]
                # A no-op stage is represented using the same Boolean vocabulary.
                if len(operands) == 1:
                    operands.append(current)
                for index, operand in enumerate(operands[1:], 1):
                    last = index == len(operands) - 1
                    target = key if last else key + "::boolean" + str(index)
                    if not last and (target in self.objects or target in result):
                        raise ValueError("Synthetic ID collision: " + target)
                    node = {"operation": op["kind"], "base": current, "tool": operand}
                    if not last:
                        result[target] = node
                    current = target
            result[key] = node
        return result

    def physical_bodies(self, roots):
        """Record the selected physical parts separately from their CSG operands."""
        pending = [_id(obj) for obj in reversed(roots)]
        candidates = []
        visited = set()
        while pending:
            key = pending.pop()
            if key in visited:
                continue
            visited.add(key)
            record = self.objects[key]
            operation = record.get("operation", {})
            if operation.get("kind") == "group":
                pending.extend(reversed(operation["children"]))
                continue
            result = key
            while self.objects[result].get("operation", {}).get("kind") == "body":
                result = self.objects[result]["operation"]["result"]
            body = {"id": key, "object": result}
            material = record.get("material") or self.objects[result].get("material")
            if material:
                body["material"] = material
            candidates.append(body)
        # Selecting a Body and its Tip represents the same physical part once.
        # Prefer the Body identity regardless of selection order. Different
        # objects are never deduplicated by BREP hash or material.
        positions = {key: index for index, key in enumerate(self.objects)}
        candidates.sort(key=lambda body: (positions[body["object"]],
                                          body["id"] == body["object"], body["id"]))
        bodies, seen_results = [], set()
        for body in candidates:
            if body["object"] not in seen_results:
                seen_results.add(body["object"])
                bodies.append(body)
        return bodies

    def grouped_objects(self, roots):
        """Give each selected part its own geometry graph and material."""
        geometry = self.simple_objects()
        parts = []
        for body in self.physical_bodies(roots):
            pending = [body["object"]]
            reachable = set()
            while pending:
                key = pending.pop()
                if key in reachable:
                    continue
                reachable.add(key)
                node = geometry[key]
                if "operation" in node:
                    pending.extend((node["base"], node["tool"]))
            part = {"id": body["id"]}
            if "material" in body:
                part["material"] = body["material"]
            import Geant4Metadata
            part.update(Geant4Metadata.export_metadata(self.sources[body["id"]], body.get("material")))
            part["objects"] = {key: node for key, node in geometry.items() if key in reachable}
            parts.append(part)
        import Hierarchy
        Hierarchy.assign(parts, self.sources, self.world_shape)
        return parts


def _export_geometry(objects, filename):
    """Export one object or a sequence. Return the manifest dictionary.

    filename is the manifest path, not a directory. For model.json files go
    into model_geometry/. Output is cleared by export_geometry before this call.
    Byte-identical BREP exports are deduplicated only within the current run.
    """
    roots = [objects] if _is_document_object(objects) else list(objects)
    if not roots or any(not _is_document_object(o) for o in roots):
        raise ValueError("Select at least one FreeCAD document object")
    roots = list({_id(o): o for o in roots}.values())
    filename = Path(filename).expanduser().absolute()
    if filename.suffix.lower() != ".json":
        filename = Path(str(filename) + ".json")
    filename.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    # Export already calculated Shapes; recomputing a whole assembly here is
    # expensive and can trigger unrelated workbench/OCCT operations.
    exporter = _Exporter(filename)
    exporter.traverse(roots)
    # Only final physical results need a material. CSG operands and historical
    # intermediate states are not separate physical volumes.
    pending = [_id(o) for o in roots]
    checked = set()
    while pending:
        key = pending.pop()
        if key in checked:
            continue
        checked.add(key)
        record = exporter.objects[key]
        op = record.get("operation", {})
        if op.get("kind") == "group":
            pending.extend(op["children"])
        elif op.get("kind") == "body":
            pending.append(op["result"])
        elif not record.get("material"):
            message = "Final object has no Geant4 material; no default assigned"
            exporter.warnings.append({"object": key, "message": message})
            _checkpoint(filename, "WARNING " + key + " " + message)
    if not exporter.geometries:
        raise ValueError("Selection contains no exportable geometry")
    if len({o.Document.Name for o in roots}) != 1:
        raise ValueError('Экспортируй объекты одного документа.')
    import SceneSettings
    data = {"objects": exporter.grouped_objects(roots), "settings": SceneSettings.export(roots[0].Document)}
    # Publish the manifest only after every referenced BREP has been written.
    _checkpoint(filename, "WRITE_JSON_BEGIN")
    _atomic_json(data, filename)
    elapsed = time.perf_counter() - started
    report = {
        "status": "ok",
        "input_format": EXPORT_FORMAT,
        "manifest": str(filename),
        "parts": len(data["objects"]),
        "brep_files": len(exporter.geometries),
        "warnings": exporter.warnings,
        "warnings_count": len(exporter.warnings),
        "new_brep_files": exporter.new_files,
        "reused_brep_files": exporter.reused_files,
        "seconds": round(elapsed, 6),
    }
    try:
        report_path = _write_export_report(filename, report)
        _checkpoint(filename, "WRITE_REPORT " + str(report_path))
    except Exception as exc:
        exporter.warn(roots[0], "Cannot write export_report.json: " + str(exc))
        # keep export successful; manifest is already published
    _checkpoint(filename, "EXPORT_OK parts=%d brep=%d warnings=%d new=%d reused=%d seconds=%.6f"
                % (len(data["objects"]), len(exporter.geometries), len(exporter.warnings),
                   exporter.new_files, exporter.reused_files, elapsed))
    return data


def export_geometry(objects, filename=None):
    """Export without a dialog. Default: ADDON_DIR/exchange/scene.json.

    C++ should read the manifest only after this call returns / EXPORT_OK is
    logged. Previous generated output is removed before each export attempt.
    """
    filename = Path(filename or DEFAULT_JSON_PATH).expanduser().absolute()
    if filename.suffix.lower() != ".json":
        filename = Path(str(filename) + ".json")
    _reset_output(filename)
    # Last run only; close before entering native FreeCAD/OCCT calls.
    with open(filename.parent / "export.log", "w", encoding="utf-8") as stream:
        stream.write("JSON + BREP export " + EXPORT_FORMAT + "\n")
    _checkpoint(filename, "EXPORT_BEGIN " + str(filename))
    try:
        return _export_geometry(objects, filename)
    except Exception as exc:
        _checkpoint(filename, "EXPORT_FAILED " + str(exc))
        try:
            _write_export_report(filename, {
                "status": "error",
                "input_format": EXPORT_FORMAT,
                "manifest": str(filename),
                "error": str(exc),
                "error_type": type(exc).__name__,
            })
        except Exception:
            pass
        raise


def is_recognizer_running():
    return _recognizer_process is not None


def _start_recognizer(filename, output, generate_dir=None, mcscene="mcscene", freecad_python=""):
    from PySide import QtCore

    global _recognizer_process
    env = QtCore.QProcessEnvironment.systemEnvironment()
    env.insert("PYTHONIOENCODING", "utf-8")
    env.insert("PYTHONUTF8", "1")
    if os.name == "nt":
        launcher = shutil.which("py")
        program = launcher or shutil.which("python")
        if not program:
            raise RuntimeError("Не найден системный Python 3 для запуска recognizer/run.py")
        args = (["-3"] if launcher else []) + [str(ADDON_DIR / "recognizer" / "run.py")]
        env.remove("PYTHONHOME")
        env.remove("PYTHONPATH")
    else:
        program = "/bin/bash"
        args = [str(ADDON_DIR / "recognizer" / "run.sh")]
    args += ["--input", str(filename), "--output", str(output)]
    if freecad_python:
        args += ["--freecad-python", freecad_python]
    if generate_dir is not None:
        args += ["--generate-dir", str(generate_dir), "--mcscene", mcscene]

    process = QtCore.QProcess()
    process.setProcessEnvironment(env)

    def release():
        global _recognizer_process
        if _recognizer_process is process:
            _recognizer_process = None
        process.deleteLater()

    def on_error(error):
        # A crash is reported by finished; FailedToStart has no finished signal.
        if error == QtCore.QProcess.FailedToStart:
            App.Console.PrintError("Не удалось запустить распознаватель: %s\n"
                                   % process.errorString())
            release()

    def on_finished(exit_code, exit_status):
        try:
            stdout = bytes(process.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
            stderr = bytes(process.readAllStandardError()).decode("utf-8", errors="replace").strip()
            if stdout:
                App.Console.PrintMessage(stdout + "\n")
            if exit_status != QtCore.QProcess.NormalExit or exit_code:
                message = stderr or ("Распознаватель завершился аварийно."
                                     if exit_status != QtCore.QProcess.NormalExit
                                     else "Распознаватель завершился с кодом %d." % exit_code)
                App.Console.PrintError("Экспорт JSON + BREP: %s\n" % message)
            elif not output.is_file():
                App.Console.PrintError("Распознаватель не создал geant4_scene.json.\n")
            else:
                if stderr:
                    App.Console.PrintWarning(stderr + "\n")
                App.Console.PrintMessage("Готовый JSON для Geant4: %s\n" % output)
        finally:
            release()

    process.errorOccurred.connect(on_error)
    process.finished.connect(on_finished)
    _recognizer_process = process
    try:
        process.start(program, args)
    except Exception:
        release()
        raise


def inspect_geometry(obj=None, filename=None):
    """Export the input and schedule recognition in the Qt event loop."""
    if is_recognizer_running():
        App.Console.PrintWarning("Распознаватель уже работает. Дождись завершения экспорта.\n")
        return None
    if obj is None:
        import FreeCADGui as Gui
        obj = Gui.Selection.getSelection()
        if not obj:
            App.Console.PrintWarning("Выдели тело или группу для экспорта.\n")
            return None
    generate_dir = None
    mcscene = 'mcscene'
    freecad_python = os.environ.get('APPIMAGE', '')
    if filename is None:
        import FreeCADGui as Gui
        from PySide import QtWidgets
        import SceneSettings
        destination = QtWidgets.QFileDialog.getExistingDirectory(Gui.getMainWindow(), 'Куда сохранить проект Geant4')
        if not destination:
            return None
        destination = Path(destination).absolute()
        filename = destination / 'exchange' / 'scene.json'
        output = destination / 'geant4_scene.json'
        generate_dir = destination / "geant4"
        roots = [obj] if _is_document_object(obj) else list(obj)
        settings = SceneSettings.read(roots[0].Document)
        mcscene = settings.get('mcscene', 'mcscene')
        freecad_python = settings.get('freecad_python', '') or freecad_python
    else:
        output = ADDON_DIR / 'geant4_scene.json'
    filename = Path(filename).expanduser().absolute()
    if filename.suffix.lower() != '.json':
        filename = Path(str(filename) + '.json')
    try:
        if filename.resolve() == output.resolve():
            raise ValueError("Пути входного и выходного JSON должны различаться.")
        data = export_geometry(obj, filename)
        App.Console.PrintMessage(
            "Входной JSON: %s\nДеталей: %d. Диагностика: %s\nЗапуск распознавателя…\n"
            % (filename, len(data["objects"]), filename.parent / "export.log"))
        _start_recognizer(filename, output, generate_dir, mcscene, freecad_python)
    except Exception as exc:
        App.Console.PrintError("Экспорт JSON + BREP: %s\n" % exc)
        raise
    return str(filename)
