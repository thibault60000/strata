<p align="center">
  <img src="docs/strata-banner.svg" alt="STRATA — Live AI-driven parametric 3D CAD & printing studio" width="100%">
</p>

<p align="center">
  <a href="https://thibault60000.github.io/strata/"><b>Website</b></a> · <a href="#quick-start"><b>Install</b></a> · <a href="docs/downloads/support_trofeo_r9.3mf"><b>Trofeo mount (3MF)</b></a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-3fd0ff?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/python-3.10%E2%80%933.14-3776ab?style=flat-square" alt="Python 3.10-3.14">
  <img src="https://img.shields.io/badge/CAD-build123d-ff8a3d?style=flat-square" alt="build123d">
  <img src="https://img.shields.io/badge/3D-Three.js-5fe08a?style=flat-square" alt="Three.js">
  <img src="https://img.shields.io/badge/slicer-Orca%20Slicer-a855f7?style=flat-square" alt="Orca Slicer">
  <img src="https://img.shields.io/badge/UI-FR%20%2F%20EN-94a3b8?style=flat-square" alt="FR / EN">
</p>

**STRATA** is an open-source, local-first **parametric 3D CAD and printing studio** designed for AI-assisted workflows. Describe a part to **Claude Code** (or edit a clean Python [`build123d`](https://build123d.readthedocs.io/) script), watch your assembly build **live step by step** in a Three.js viewport with exact surface normals, dimensions, exploded views, cross-sections, measurements, and collision alerts — then slice directly in the background with **Orca Slicer** and inspect every G-code layer on a 3D printer bed.

<p align="center">
  <img src="docs/screenshots/01-trofeo-cad.png" alt="STRATA CAD Viewport — Support Trofeo 11.3 for Moza R9" width="100%">
</p>

---

## Showcase Example: Thermalright Trofeo 11.3 Mount for Moza R9

Included out of the box in [`models/support_trofeo_r9.py`](models/support_trofeo_r9.py), this real-world sim-racing accessory illustrates what STRATA is built for:

- **Reference-first CAD**: models both the **Moza R9** wheel base and the **Thermalright Trofeo Vision 11.3"** display (with USB-C plug clearance) as translucent reference groups (`m.reference(..., groupe=...)`) checked automatically for collisions.
- **Support-free FDM engineering**: a single folded triangular C-rail profile printed on its side so layer lines align with mechanical loads, paired with snap-fit side stops (`Butée droite` / `Butée gauche`) locked by flexible PLA latches — zero extra screws, zero supports.
- **Fully parametric**: 16 sliders for screen size, tilt angle, wall thickness, ventilation cutouts, USB-C notch width and more, with automatic rebuild and re-slicing.
- **Ready to print**: [`support_trofeo_r9.3mf`](docs/downloads/support_trofeo_r9.3mf) holds the three parts, already oriented (0.2 mm layers, 4 walls, 15% infill, 143 g of PLA).

The screen itself is driven by [Trofeo SimHub](https://github.com/thibault60000/trofeo-simhub), a companion open-source project.

| Exploded Assembly & Part Labels | Live Cross-Section & Fit Check |
| :---: | :---: |
| ![Exploded View](docs/screenshots/02-trofeo-exploded.png) | ![Cross-Section](docs/screenshots/03-trofeo-section.png) |

| Background Orca Slicer & 3D G-code Preview | Themes, Settings & Bilingual UI (FR / EN) |
| :---: | :---: |
| ![Print Mode](docs/screenshots/05-trofeo-print-mode.png) | ![Studio Light & Settings](docs/screenshots/04-trofeo-settings-light.png) |

---

## Key Features

- **Live Step-by-Step CAD Timeline**: call `m.step("...")` anywhere in your Python model to stream each construction stage over WebSocket, scrub history, or replay the build with the **Play** button.
- **Engineering Inspection Tools**: exploded assembly slider, real-time X/Y/Z cross-sections with solid red cut caps, vertex-snapped point-to-point measurement (`Δx`, `Δy`, `Δz`), wireframe overlay, part isolation, and automated collision / clearance / build-plate alerts.
- **Integrated Print Mode (Orca Slicer CLI)**: slices in the background with your printer settings (1 or 2 extruders, single-nozzle prime tower, multi-plate parallel slicing for large kits) and renders the G-code layer by layer inside a **parametric 3D printer viewport** (adaptable to any build volume, plus a detailed **Wanhao D12 230 PRO** chassis preset).
- **Built-in Claude Code Panel**: chat with Claude Code directly inside the studio using your existing CLI login, with live tool-call visibility, strict project-scoped permissions, and automatic rebuild on save.
- **Customization & Bilingual UI**: switch live between **5 themes** (*Obsidian*, *Studio Light*, *Graphite*, *Nord*, *Amber*), pick a custom accent color, toggle **Français / English**, and configure your printer dimensions & Orca path directly from the **Settings** modal.
- **Zero-Build Frontend & Fast Disk Caches**: pure ES-module Three.js served locally (no Node build step, no CDN) backed by a pre-warmed `build123d` worker and disk caching for builds, 3MF exports, and G-code previews.
- **Free 3D Library & Mesh Toolkit**: search & import free models from Printables or drag-and-drop `STL` / `3MF` / `OBJ` / `ZIP`, then run fast booleans (`manifold3d`) or auto-split oversized models into pinned multi-plate kits.

---

## Quick Start

### Windows (1-click installer)

1. Install **Python 3.10–3.14** (e.g. `winget install Python.Python.3.12`), then clone the repository (`git clone https://github.com/thibault60000/strata.git`) or download it as a ZIP.
2. Double-click **`install.bat`** — it creates `.venv`, installs dependencies, copies `config.example.json` to `config.json`, verifies the CAD engine, and adds a **STRATA** desktop shortcut.
3. Launch **STRATA** via the Desktop shortcut or **`start.bat`** (or **`navigateur.bat`** to open in your default browser).

### Manual / Cross-Platform Setup

```bash
git clone https://github.com/thibault60000/strata.git
cd strata
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp config.example.json config.json
python -m engine.server
```

Open `http://127.0.0.1:8765`, then click the **Settings** gear icon (`⚙`) to pick your theme, language, printer build volume, and Orca Slicer path.

---

## Writing Your First Model

Copy [`models/_modele_vierge.py`](models/_modele_vierge.py) to `models/my_part.py`:

```python
from build123d import *
from strata import param
from composants import *

TITRE = "Desk Cable Clip"
DESCRIPTION = "Snap-fit cable clip with M3 mounting hole."

PARAMS = {
    "largeur": param(40, 20, 120, 1, label="Width", groupe="Dimensions"),
    "epaisseur": param(12, 6, 30, 0.5, label="Thickness", groupe="Dimensions"),
}

def build(p, m):
    body = boite_arrondie(p.largeur, 24, p.epaisseur, rayon=3)
    m.part("Clip", body, couleur="#3fa7ff", eclate=(0, 0, 0.4))
    m.dim((-p.largeur / 2, -12, 0), (p.largeur / 2, -12, 0), decalage=(0, -10, 0), piece="Clip")
    m.step("Base block")

    body -= Pos(0, 0, p.epaisseur) * trou_vis("M3", p.epaisseur + 1, tete="fraisee")
    m.part("Clip", body)
    m.step("M3 countersunk hole")
```

Every time you (or Claude Code) save the file, STRATA automatically rebuilds it and streams each `m.step()` to the viewport.

### Headless CLI Tools

```bash
python -m engine.check models/support_trofeo_r9.py   # Validate geometry, collisions & plate fit
python -m engine.export models/support_trofeo_r9.py  # Export STL, 3MF, plate 3MF, and STEP
python -m engine.pilote etat                         # Inspect live viewport state as JSON
python -m engine.pilote capture --vue iso --eclate 0.8 --nom preview
```

---

## Keyboard Shortcuts

| Key | Action | Key | Action |
| :--- | :--- | :--- | :--- |
| `1` `2` `3` `4` | Iso / Top / Front / Side view | `←` `→` | Previous / next CAD step |
| `F` | Fit camera to model / bed | `↑` `↓` | Previous / next G-code layer |
| `E` | Toggle exploded view | `P` | Switch Model / Print mode |
| `C` | Toggle cross-section | `T` | Open 3D model library & import |
| `M` | Point-to-point measurement | `D` | Toggle Claude Code panel |
| `W` | Toggle wireframe overlay | `[` `]` | Toggle left / right sidebar |
| `Esc` | Clear measure / close modal | `?` | Shortcuts help |

---

## Architecture

```text
STRATA/
├── engine/          FastAPI server, build123d worker, exporter, Orca CLI runner, disk cache, desktop app
├── lib/             Parametric model API (strata.py), FDM hardware helpers (composants.py), mesh kit tools (maillage.py)
├── models/          Parametric models (support_trofeo_r9.py, coffret.py, _modele_vierge.py)
├── web/             Zero-build Three.js frontend, 5 themes, FR/EN i18n, parametric & D12 3D printers, G-code Web Worker
├── orca/            Base Orca Slicer JSON profiles
├── docs/            GitHub Pages site (index.html, style.css, app.js), screenshots & printable Trofeo mount
├── .github/         GitHub Pages deployment workflow (workflows/pages.yml)
└── config.example.json
```

### GitHub Pages Showcase

The bilingual (EN / FR) project site lives in [`docs/`](docs/) and has no build step. [`.github/workflows/pages.yml`](.github/workflows/pages.yml) deploys it on every push to `main` that touches `docs/`. To turn it on:

1. Open **Settings → Pages** in your repository.
2. Under **Source**, select **GitHub Actions**.

---

## Version française (résumé)

**STRATA** est un atelier local et open source de **CAO paramétrique 3D pilotée par l'IA** (`build123d` + `Three.js` + `Orca Slicer` + `Claude Code`). Décris une pièce, observe sa construction **étape par étape en direct** (cotes, vue éclatée, coupe, mesure, alertes de collision), personnalise l'interface (5 thèmes, couleur d'accent, FR/EN, dimensions d'imprimante) depuis la modale **Réglages (`⚙`)**, puis découpe et visualise le G-code couche par couche avant d'exporter en STL / 3MF / STEP.

- **Installation Windows** : double-clique sur `install.bat`, puis lance `start.bat` (ou le raccourci **STRATA** sur le Bureau).
- **Modèles inclus** : [`models/support_trofeo_r9.py`](models/support_trofeo_r9.py) (support d'écran Thermalright Trofeo 11.3 pour base Moza R9) et [`models/coffret.py`](models/coffret.py) (coffret paramétrique avec calage et couvercle à lèvre).

---

## License

Released under the [MIT License](LICENSE).
