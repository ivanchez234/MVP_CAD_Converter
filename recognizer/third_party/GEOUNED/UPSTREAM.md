# Vendored GEOUNED decomposition

Source: user-supplied `GEOUNED-main.zip`, commit
`75b8d4e1584fc5d9e4a49850457110c3b29a46dd` (archive dated 2026-11-17).
Upstream: https://github.com/GEOUNED-org/GEOUNED
Authors: Juan-Pablo Catalan, Patrick Sauvan and GEOUNED contributors.
Licence: EUPL-1.2; see LICENSE.txt. The selected upstream source files are unmodified.

Only the dependency closure used by `decompose.decom_one.SplitSolid` is bundled.
Our bridge and launch code live outside this directory. We load these modules under
a private namespace to avoid the top-level package's installed-distribution lookup
and unused MCNP/OpenMC exporters. FreeCAD, Part, BOPTools and NumPy are supplied by
the FreeCAD Python runtime. There is no pip install into FreeCAD.

The archive README warns of wrong conversions in v1.6.3/v1.6.4. This snapshot is
therefore never trusted solely on GEOUNED's status code or volume sum: our bridge
checks both solid differences and the native recognizer checks every final primitive.
No meshes are generated. This is not a complete GEOUNED surface-cell exporter.
