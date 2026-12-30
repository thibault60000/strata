---
description: Slice the active model with Orca Slicer and inspect the G-code preview
argument-hint: (optional) slicing options, e.g. 20% infill, tree supports
---
Prepare the active model for 3D printing. $ARGUMENTS

1. Run `.venv/Scripts/python -m engine.pilote etat` and stop if any `erreur` alert remains.
2. Slice with `.venv/Scripts/python -m engine.pilote decouper '{...}'` using appropriate layer height, infill, supports, and brim.
3. Inspect the preview: switch to `impression` mode and capture `--couche 1`, a mid-height layer, and `--couche -1`.
4. Report print time, filament weight, layer count, G-code path, and any printing notes.
