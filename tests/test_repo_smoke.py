from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / "generator" / "contracts" / "scene" / "v0.1" / "validate.py"
EXAMPLES_DIR = ROOT / "generator" / "contracts" / "scene" / "v0.1" / "examples"
BAD_DIR = ROOT / "generator" / "contracts" / "scene" / "v0.1" / "bad"


def test_repo_metadata_files_exist() -> None:
    required = [
        "README.md",
        "LICENSE",
        "AUTHORS.md",
        "CHANGELOG.md",
        "CONTRIBUTING.md",
        "SECURITY.md",
        "CITATION.cff",
        ".editorconfig",
        "ruff.toml",
        ".clang-format",
        ".pre-commit-config.yaml",
        ".gitignore",
        ".github/workflows/ci.yml",
        ".github/workflows/release.yml",
        ".github/PULL_REQUEST_TEMPLATE.md",
        "generator/pyproject.toml",
        "generator/README.md",
        "recognizer/README.md",
    ]
    missing = [path for path in required if not (ROOT / path).exists()]
    assert not missing, f"Missing required repository files: {missing}"


def test_readme_is_bilingual() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    # Russian section/content
    assert "## Русский" in readme
    assert "Экспорт" in readme
    # English section/content
    assert "## English" in readme
    assert "Export a model" in readme


def test_material_catalog_json_is_valid() -> None:
    path = ROOT / "materials" / "nist_materials.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    names = data.get("names")
    assert isinstance(names, list)
    assert "G4_AIR" in names
    assert "G4_WATER" in names
    assert data.get("schema_version") == 1


def test_generator_contract_examples_are_valid_json() -> None:
    examples_dir = ROOT / "generator" / "contracts" / "scene" / "v0.1" / "examples"
    files = sorted(examples_dir.glob("*.json"))
    assert files, "no contract example JSON files found"
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(data, dict), f"{path.name} must be a JSON object"
        assert data.get("format") == "jinr-mc-scene", f"{path.name} unexpected format"
        assert "format_version" in data, f"{path.name} missing format_version"
        assert "bodies" in data, f"{path.name} missing bodies"


def test_scene_schema_is_valid_json() -> None:
    schema_path = (
        ROOT / "generator" / "contracts" / "scene" / "v0.1" / "schema" / "scene.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    assert isinstance(schema, dict)
    assert schema.get("title") or schema.get("$schema") or schema.get("type")


def test_generator_pyproject_declares_mcscene() -> None:
    text = (ROOT / "generator" / "pyproject.toml").read_text(encoding="utf-8")
    assert 'name = "mcscene"' in text
    assert "jinja2" in text.lower()


def test_contract_examples_validate_strict() -> None:
    files = sorted(EXAMPLES_DIR.glob("*.json"))
    assert files, "no contract examples found"
    cmd = [sys.executable, str(VALIDATOR), *[str(p) for p in files], "--strict"]
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0, (
        "Contract examples failed strict validation:\n"
        f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )


def test_contract_bad_examples_are_rejected() -> None:
    files = sorted(BAD_DIR.glob("*.json"))
    assert files, "no bad contract examples found"
    for path in files:
        result = subprocess.run(
            [sys.executable, str(VALIDATOR), str(path), "--strict"],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        assert result.returncode != 0, f"Bad example was accepted: {path.name}\n{result.stdout}"
