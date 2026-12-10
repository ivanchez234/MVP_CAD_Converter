#!/usr/bin/env bash
set -euo pipefail
recognizer_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# FreeCAD AppImage exports its Python/library paths. Use the host Python here.
unset PYTHONHOME PYTHONPATH LD_LIBRARY_PATH
exec python3 "$recognizer_dir/run.py" "$@"
