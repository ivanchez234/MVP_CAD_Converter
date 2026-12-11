# Security Policy

## Supported versions

This project is currently in active MVP development. Security fixes are applied to
the latest `main` branch and the latest tagged release (when releases are published).

| Version | Supported |
|---|---|
| `main` | Yes |
| Latest release | Yes |
| Older releases | Best effort |

## Reporting a vulnerability

Please do **not** open a public issue for a suspected security vulnerability.

Report it privately to the maintainers:

- Email: iukuanovivan@gmail.com
- Subject: `[SECURITY] CADGeometryConverter: <short description>`

Include, when possible:

- affected component (`generator/`, `recognizer/`, FreeCAD workbench module, docs/scripts);
- reproduction steps or a minimal proof of concept;
- impact assessment (what an attacker can do);
- environment details (OS, Python/FreeCAD/Geant4/CMake/Conan versions).

## Response expectations

- Initial acknowledgement: best effort within 7 days.
- Triage and remediation plan: depends on severity and maintainer availability.
- Public disclosure: after a fix/mitigation is available, or by coordinated agreement.

## Scope notes

This repository contains code that generates/builds C++ projects and invokes external
tools (FreeCAD, Conan, CMake, Geant4, Python). When reporting, please distinguish:

- vulnerabilities in this repository's own code/scripts;
- unsafe usage patterns in generated projects;
- vulnerabilities in third-party dependencies/upstream tools (report upstream when appropriate).
