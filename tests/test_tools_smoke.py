from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_geometry_capabilities_json() -> None:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "geometry_capabilities.py"), "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    assert data["project"]["scene_schema"] is True
    assert "conversions" in data
    assert "tools" in data


def test_recognizer_run_dry_run_writes_report(tmp_path: Path) -> None:
    report = tmp_path / "report.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "recognizer" / "run.py"),
            "--input",
            str(tmp_path / "missing.json"),
            "--output",
            str(tmp_path / "out.json"),
            "--dry-run",
            "--report",
            str(report),
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["format"] == "mvp-cad-converter-run-report"
    assert data["dry_run"] is True
    assert data["status"] == "dry-run-error"
    assert any("Input not found" in issue for issue in data["issues"])
