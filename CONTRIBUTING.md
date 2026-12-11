# Contributing / Как внести вклад

Thanks for contributing to CADGeometryConverter.

## Before you start

- Keep changes focused and consistent with the existing structure.
- Do not commit local build artifacts (`build/`, `generator/out/`, exports, `*.FCStd`).
- Do not rewrite vendored third-party code under `recognizer/third_party/` unless the change is intentional and documented.
- If you change the scene contract or generated output, update schema/examples/golden tests accordingly.

## Development setup

### Generator (`mcscene`)

```bash
cd generator
python -m venv .venv
source .venv/bin/activate      # Linux/macOS
# .venv\Scripts\activate       # Windows PowerShell
python -m pip install -e ".[dev]"
```

### Root smoke tests (no FreeCAD/Geant4)

```bash
python -m pytest -q tests
```

### Generator tests

```bash
cd generator
python -m pytest -q
```

Useful subsets:

```bash
cd generator
python -m pytest -q tests/unit
python -m pytest -q tests/contract
python -m pytest -q tests/golden
```

## Scene contract / schema validation

When changing `generator/contracts/scene/v0.1/`:

```bash
cd generator
python contracts/scene/v0.1/validate.py contracts/scene/v0.1/examples/*.json --strict
python -m pytest -q tests/contract
```

Also ensure negative cases in `generator/contracts/scene/v0.1/bad/` remain invalid when applicable.

## Recognizer build (Linux)

```bash
cd recognizer
conan profile detect  # once
conan install . --output-folder=build -s build_type=Release -s compiler.cppstd=gnu17 --build=missing
cmake -S . -B build -DCMAKE_TOOLCHAIN_FILE=conan_toolchain.cmake -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 2
```

## Lint / formatting

Configuration is provided in `ruff.toml`, `.clang-format`, `.editorconfig`, and `.pre-commit-config.yaml`.

```bash
python -m pip install ruff pre-commit
ruff check tests generator/python/mcscene generator/tools
ruff format --check tests generator/python/mcscene generator/tools
pre-commit run --all-files
```

## Pull requests

- Describe the problem and the approach.
- Include test/validation commands you ran.
- Mention any contract/schema/golden output changes explicitly.
- Keep user-facing docs (README/CHANGELOG) up to date when behavior changes.

## Release process

1. Update `CHANGELOG.md` (move relevant items from `Unreleased` to a new version section).
2. Bump version in `generator/pyproject.toml` when the `mcscene` package changes.
3. Run checks:
   - `python -m pytest -q tests`
   - `cd generator && python -m pytest -q`
   - contract validation for example scenes
4. Create a tag: `git tag -a vX.Y.Z -m "vX.Y.Z"` and push the tag.
5. Create a GitHub Release from the tag using the changelog notes.

For provenance-sensitive updates (e.g. upstream GEOUNED/vendor snapshots), update the relevant `UPSTREAM.md`/`UPSTREAM.txt` files.
