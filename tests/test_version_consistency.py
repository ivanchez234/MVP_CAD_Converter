from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _citation_version() -> str:
    text = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    m = re.search(r'^version:\s*"([^"]+)"\s*$', text, re.MULTILINE)
    assert m, "CITATION.cff version not found"
    return m.group(1)


def _pyproject_version() -> str:
    text = (ROOT / "generator" / "pyproject.toml").read_text(encoding="utf-8")
    m = re.search(r'^version\s*=\s*"([^"]+)"\s*$', text, re.MULTILINE)
    assert m, "generator/pyproject.toml version not found"
    return m.group(1)


def _changelog_versions() -> list[str]:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    return re.findall(r"^## \[([^\]]+)\]", text, re.MULTILINE)


def test_release_versions_are_consistent() -> None:
    citation = _citation_version()
    pyproject = _pyproject_version()
    changelog = _changelog_versions()

    assert citation == pyproject
    assert "Unreleased" in changelog
    assert citation in changelog, f"CHANGELOG.md missing version {citation}"


def test_citation_has_required_fields() -> None:
    text = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    for field in ("cff-version:", "title:", "authors:", "license:", "version:", "date-released:"):
        assert field in text


def test_zenodo_json_matches_release_metadata() -> None:
    data = json.loads((ROOT / ".zenodo.json").read_text(encoding="utf-8"))
    assert data.get("version") == _citation_version()
    assert data.get("title") == "CADGeometryConverter"
    assert data.get("upload_type") == "software"
    assert isinstance(data.get("creators"), list) and data["creators"]
