---
description: Create a new parametric 3D model and build it live in STRATA
argument-hint: object description (dimensions, use case, constraints)
---
Create a new STRATA model for: $ARGUMENTS

Workflow (follow CLAUDE.md):
1. If an essential dimension is missing, ask one grouped question; otherwise pick sensible defaults and expose them via `param()`.
2. Check server status: `.venv/Scripts/python -m engine.pilote etat`.
3. Choose the simplest, strongest, support-free FDM geometry (extruded profile or folded constant-thickness shell).
4. Copy `models/_modele_vierge.py` to `models/<short_name>.py` and select it with `.venv/Scripts/python -m engine.pilote modele <short_name>`.
5. Build step by step with explicit `m.step()` calls, key dimensions (`m.dim`), and reference geometry (`m.reference`).
6. Run `/verifier` and resolve all `erreur` alerts.
7. Summarize dimensions, parts, estimated weight, and print orientation.
