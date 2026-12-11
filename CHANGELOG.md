# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html) where practical.

## [Unreleased]

### Added
- Repository metadata: `LICENSE`, `AUTHORS.md`, `CHANGELOG.md`.
- Bilingual (Russian/English) project README.
- Root smoke tests for repository structure and data files.

## [0.1.0] - 2026-12-11

### Added
- FreeCAD workbench (`CADGeometryConverter`) for exporting CAD geometry to a
  standalone Geant4 C++/CMake project.
- OpenCASCADE-based recognizer (`recognizer/`) with optional GEOUNED fallback
  for BREP decomposition.
- `mcscene` generator (`generator/`) that turns `jinr-mc-scene` JSON into a
  Geant4 project (geometry, materials, detectors, scoring grids, source macros).
- JSON scene contract, schema, validator, and material catalog
  (`generator/contracts/scene/v0.1/`, `materials/`).
- Golden, contract, unit, and physics test fixtures for the generator.
- Documentation for setup, scene format, materials, detectors, and generator
  architecture.

### Fixed
- Skip void probes outside the world during Geant4 generation (`fix(generator_to_geant4)`).
