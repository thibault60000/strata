# STRATA — Live AI-Driven Parametric 3D CAD & Printing Studio

Design printable 3D parts conversationally with Claude Code (`build123d`), watch them build **live step by step**
in a local Three.js studio (dimensions, exploded view, cross-section, measurement, collision alerts), and slice
directly with Orca Slicer.

## Architecture

```
models/             One Python file per parametric 3D model (models/_modele_vierge.py template)
lib/strata.py       Model API: param(), m.part(), m.reference(), m.step(), m.dim(), m.note()
lib/composants.py   FDM helpers: screws, heat-set inserts, nuts, magnets, pins, chamfers, rounded boxes
lib/maillage.py     Mesh import (STL/3MF/OBJ/ZIP), booleans via manifold3d, auto-splitting kits
engine/build.py     Executes a model, triangulates with exact surface normals, streams JSON events
engine/server.py    Local FastAPI + WebSocket server, file watcher, Orca & Claude Code integration
engine/export.py    Per-part STL/3MF, auto-packed plate 3MF(s), STEP assembly
engine/check.py     Headless CLI validator (bounding boxes, collisions, clearance, plate fit)
engine/pilote.py    CLI remote control for the live viewport (state, params, camera, PNG captures, slicing)
engine/slicer.py    Headless Orca Slicer runner (single or dual filament, multi-plate parallel slicing)
engine/cache.py     Disk caches (.cache/) for builds, 3MF exports, and G-code slices
engine/recherche.py Free 3D model search (Printables GraphQL) & local file/folder import
engine/app.py       Desktop wrapper (pywebview / WebView2 + embedded local server)
web/                Zero-build Three.js frontend (index.html, app.js, impression.js, imprimante3d.js, i18n.js, theme.css, style.css)
orca/               Base Orca Slicer profiles (printer, process, filament)
config.json         Local printer bed volume, chassis preset, Orca path, material densities, port
```

Every save in `models/` or `lib/` automatically rebuilds the active model and streams updates to the viewport.

## Writing a Parametric Model

Copy `models/_modele_vierge.py` (files prefixed with `_` are hidden from the model selector).

```python
from build123d import *
from strata import param
from composants import *

TITRE = "Phone Stand"
DESCRIPTION = "Simple folded profile stand."

PARAMS = {
    "largeur": param(80, 40, 200, 0.5, label="Width", groupe="Dimensions"),
    "aimants": param(True, label="Magnets", groupe="Options"),
}

def build(p, m):
    corps = boite_arrondie(p.largeur, 40, 10, rayon=3)
    m.part("Corps", corps, couleur="#3fa7ff", eclate=(0, 0, -1))
    m.dim((-p.largeur / 2, -20, 0), (p.largeur / 2, -20, 0), decalage=(0, -10, 0), piece="Corps")
    m.step("Base body")
    corps -= Pos(0, 0, 10) * trou_vis("M3", 10, tete="fraisee")
    m.part("Corps", corps)
    m.step("Mounting holes")
```

### Best Practices
1. **One request = one model file** (`models/<short_name>.py`), unless explicitly asked to edit an existing model.
2. **Always include reference objects** (`m.reference(...)`) when designing mounts, cases, or holders; group multi-part references with `groupe="Object Name"`.
3. **Design for FDM**: prefer clean extruded profiles or constant-thickness shells (`FilletPolyline` + `offset_2d`), orient parts to avoid supports and align layer lines with mechanical loads (`orientation_impression=(rx, ry, rz)`), add `chanfrein_bas(part, 0.4)` on bed-facing edges.
4. **Parameterize everything** with `param(default, min, max, step, label=..., groupe=...)`.
5. **Call `m.step("...")`** after each major operation so the build timeline is clear and inspectable.
6. **Add key dimensions** (`m.dim(...)`) and practical notes (`m.note(...)`).
7. **Units**: millimeters, Z-up, centered in X/Y, resting on `z = 0`.
8. **Clearances** (0.4 mm nozzle): `JEU = 0.2` (standard fit), `JEU_SERRE = 0.1` (press fit), `JEU_LIBRE = 0.3` (sliding), 0.4–0.6 mm around enclosed objects. Walls ≥ 1.2 mm (1.6–4.0 mm structural).

## CLI Control & Verification

```bash
# Headless check (zero server needed)
.venv/Scripts/python -m engine.check models/<name>.py

# Remote control of the live studio
.venv/Scripts/python -m engine.pilote etat
.venv/Scripts/python -m engine.pilote modele <name>
.venv/Scripts/python -m engine.pilote params '{"paroi": 3.2}'
.venv/Scripts/python -m engine.pilote vue --vue iso --eclate 0.7 --coupe y --pos 0.5
.venv/Scripts/python -m engine.pilote capture --vue iso --nom check_iso
.venv/Scripts/python -m engine.pilote dire "Adding M3 mounting holes"
.venv/Scripts/python -m engine.pilote decouper '{"couche": 0.2, "remplissage": 20}'
.venv/Scripts/python -m engine.pilote capture --mode impression --couche -1 --nom check_print
.venv/Scripts/python -m engine.pilote export
```

Always inspect generated PNG captures (Read tool) and fix every `erreur` alert from `engine.check` before finishing.

## Print Mode & Per-Model Slicer Overrides

Models can declare a literal `IMPRESSION` dict to override Orca settings on a copy of `orca/*.json` without modifying global profiles:

```python
IMPRESSION = {
    "parois_min": 4,
    "traitement": {"brim_type": "outer_only", "brim_width": "6"},
    "note": "Print on side without supports; 6 mm brim recommended.",
}
```

## Security & Performance Rules

- Localhost-only server (`127.0.0.1`), Host + Origin validation on every HTTP and WebSocket request.
- Pre-warmed `engine.build --attente` worker keeps `build123d` loaded between rebuilds.
- Disk caches in `.cache/` invalidate automatically on any change to models, `lib/`, `engine/`, or `config.json`.
- Built-in Claude Code panel runs `claude -p --permission-mode acceptEdits` with restricted `--allowedTools` (never `bypassPermissions`).
