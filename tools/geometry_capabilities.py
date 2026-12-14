#!/usr/bin/env python3
"""Report environment capabilities for MVP CAD Converter.

Checks local tools needed by the FreeCAD add-on, recognizer, and Geant4 build.
The script is stdlib-only and does not modify the system.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _which(name: str) -> str | None:
    return shutil.which(name)


def _run(cmd: list[str], timeout: int = 15) -> dict:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:
        return {"ok": False, "error": str(exc), "cmd": cmd}
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    line = (out.splitlines() or err.splitlines() or [""])[0]
    return {"ok": proc.returncode == 0, "returncode": proc.returncode, "line": line, "cmd": cmd}


def _python_has(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def _find_recognizer_binary() -> str | None:
    candidates = [
        ROOT / "recognizer" / "build" / "recognizer",
        ROOT / "recognizer" / "build" / "recognizer.exe",
        ROOT / "recognizer" / "build" / "Release" / "recognizer.exe",
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def capabilities() -> dict:
    conan = _which("conan")
    cmake = _which("cmake")
    g4cfg = _which("geant4-config")
    freecad = _which("freecadcmd") or _which("FreeCADCmd")
    mcscene = _which("mcscene")
    return {
        "python": {
            "executable": sys.executable,
            "version": sys.version.split()[0],
            "ok": sys.version_info >= (3, 11),
        },
        "tools": {
            "conan": {"path": conan, **(_run([conan, "--version"]) if conan else {"ok": False})},
            "cmake": {"path": cmake, **(_run([cmake, "--version"]) if cmake else {"ok": False})},
            "geant4-config": {"path": g4cfg, **(_run([g4cfg, "--version"]) if g4cfg else {"ok": False})},
            "freecadcmd": {"path": freecad, "ok": bool(freecad)},
            "mcscene": {"path": mcscene, "ok": bool(mcscene) or (ROOT / "generator" / "python" / "mcscene" / "__main__.py").is_file()},
        },
        "python_modules": {
            "jinja2": _python_has("jinja2"),
            "numpy": _python_has("numpy"),
            "ifcopenshell": _python_has("ifcopenshell"),
            "pyg4ometry": _python_has("pyg4ometry"),
            "FreeCAD": _python_has("FreeCAD"),
        },
        "project": {
            "root": str(ROOT),
            "recognizer_binary": _find_recognizer_binary(),
            "recognizer_built": _find_recognizer_binary() is not None,
            "generator_package": (ROOT / "generator" / "pyproject.toml").is_file(),
            "scene_schema": (ROOT / "generator" / "contracts" / "scene" / "v0.1" / "schema" / "scene.schema.json").is_file(),
        },
        "conversions": {
            "builtin": [
                "freecad -> exchange/scene.json + brep",
                "scene.json -> validated jinr-mc-scene JSON (recognizer)",
                "jinr-mc-scene JSON -> Geant4 C++/CMake (mcscene generator)",
            ],
            "planned": [
                "scene.json -> GDML",
                "step/brep -> scene.json (headless)",
                "stl/obj/ifc -> gdml/scene (mesh fallback/import)",
            ],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print JSON only")
    args = parser.parse_args()
    caps = capabilities()
    if args.json:
        print(json.dumps(caps, indent=2, ensure_ascii=False))
        return 0

    print("=== MVP CAD Converter capabilities ===")
    print(f"Python: {caps['python']['version']} ({caps['python']['executable']})")
    for name, info in caps["tools"].items():
        mark = "+" if info.get("ok") else "-"
        extra = info.get("line") or info.get("path") or ""
        print(f"[{mark}] {name}: {extra}")
    print("Modules:")
    for name, ok in caps["python_modules"].items():
        print(f"  [{'+' if ok else '-'}] {name}")
    print("Project:")
    for name, value in caps["project"].items():
        print(f"  - {name}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
