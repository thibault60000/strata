"""
composants.py — formes négatives réutilisables (vis, inserts, aimants, écrous, goupilles)
et aides de finition pour l'impression 3D FDM.

Toutes les formes négatives sont positionnées à l'origine sur l'axe Z,
de z = 0 vers -profondeur :

    boite -= Pos(10, 10, hauteur) * trou_vis("M3", 12, tete="fraisee")
"""
from __future__ import annotations

import json
from pathlib import Path

from build123d import (
    Axis, Box, Cone, Cylinder, Align, Pos, RegularPolygon,
    Part, extrude, chamfer, fillet,
)

RACINE = Path(__file__).resolve().parent.parent


def _lire_plateau() -> tuple[int, int, int]:
    try:
        p = json.loads((RACINE / "config.json").read_text(encoding="utf-8")).get("plateau")
        if isinstance(p, list) and len(p) == 3:
            return (int(p[0]), int(p[1]), int(p[2]))
    except Exception:
        pass
    return (230, 230, 240)


JEU = 0.2
JEU_SERRE = 0.1
JEU_LIBRE = 0.3
JEU_GOUPILLE = 0.15
PLATEAU = _lire_plateau()
DENSITE = {"PLA": 1.24, "PETG": 1.27, "ABS": 1.04, "TPU": 1.21}

VIS = {
    "M2":   {"passage": 2.4, "taraud": 1.7, "tete_cyl": (4.0, 2.2), "tete_fraisee": 4.2},
    "M2.5": {"passage": 2.9, "taraud": 2.1, "tete_cyl": (5.0, 2.7), "tete_fraisee": 5.2},
    "M3":   {"passage": 3.4, "taraud": 2.6, "tete_cyl": (6.0, 3.2), "tete_fraisee": 6.2},
    "M4":   {"passage": 4.5, "taraud": 3.4, "tete_cyl": (7.6, 4.2), "tete_fraisee": 8.2},
    "M5":   {"passage": 5.5, "taraud": 4.3, "tete_cyl": (9.0, 5.2), "tete_fraisee": 10.2},
}
INSERTS = {"M2": (3.2, 4.0), "M2.5": (3.6, 4.5), "M3": (4.1, 5.7), "M4": (5.6, 8.1), "M5": (6.5, 9.5)}
ECROUS = {"M2": (4.0, 1.6), "M2.5": (5.0, 2.0), "M3": (5.5, 2.4), "M4": (7.0, 3.2), "M5": (8.0, 4.0)}


def _cyl(d, h):
    return Cylinder(d / 2, h, align=(Align.CENTER, Align.CENTER, Align.MAX))


def trou_vis(taille="M3", profondeur=10.0, tete: str | None = "cylindrique", taraude=False):
    """Trou de vis à soustraire (tete: 'cylindrique', 'fraisee' ou None)."""
    v = VIS[taille]
    trou = _cyl(v["taraud"] if taraude else v["passage"], profondeur)
    if tete == "cylindrique":
        d, h = v["tete_cyl"]
        trou += Pos(0, 0, 0.01) * _cyl(d, h + 0.01)
    elif tete == "fraisee":
        d = v["tete_fraisee"]
        h = (d - v["passage"]) / 2
        trou += Cone(d / 2, v["passage"] / 2, h, align=(Align.CENTER, Align.CENTER, Align.MAX))
    return trou


def insert_chaud(taille="M3", jeu_fond=0.5):
    """Logement pour insert laiton posé à chaud."""
    d, h = INSERTS[taille]
    return _cyl(d, h + jeu_fond)


def logement_ecrou(taille="M3", profondeur=None, jeu=JEU):
    """Logement hexagonal anti-rotation pour écrou."""
    plats, ep = ECROUS[taille]
    rayon = (plats + 2 * jeu) / 2 / 0.8660254
    h = profondeur or ep + 0.3
    return Pos(0, 0, -h) * extrude(RegularPolygon(rayon, 6), h)


def logement_aimant(diametre=6.0, epaisseur=3.0, jeu=0.15):
    """Logement cylindrique pour aimant."""
    return _cyl(diametre + 2 * jeu, epaisseur + jeu)


def chanfrein_bas(solide, taille=0.4):
    """Chanfrein sur les arêtes du bas contre l'effet patte d'éléphant."""
    aretes = solide.edges().group_by(Axis.Z)[0]
    return chamfer(aretes, taille)


def conges_verticaux(solide, rayon=2.0):
    """Arrondit les arêtes verticales."""
    return fillet(solide.edges().filter_by(Axis.Z), rayon)


def boite_arrondie(lx, ly, lz, rayon=3.0, centre_xy=True):
    """Pavé aux coins verticaux arrondis, posé sur z = 0."""
    al = (Align.CENTER, Align.CENTER, Align.MIN) if centre_xy else (Align.MIN, Align.MIN, Align.MIN)
    b = Box(lx, ly, lz, align=al)
    if rayon > 0:
        b = fillet(b.edges().filter_by(Axis.Z), min(rayon, lx / 2 - 0.01, ly / 2 - 0.01))
    return b


def poids_g(solide, materiau="PLA", remplissage=1.0):
    """Masse estimée en grammes."""
    return solide.volume / 1000 * DENSITE.get(materiau, 1.24) * remplissage


def logement_goupille(cote=5.0, profondeur=8.0, jeu=JEU_GOUPILLE):
    """Logement carré de goupille d'assemblage (à placer avec sur_face)."""
    c = cote + 2 * jeu
    return Box(c, c, profondeur + 0.4, align=(Align.CENTER, Align.CENTER, Align.MAX))


def goupille(cote=5.0, longueur=16.0, chanfrein=0.6):
    """Goupille carrée imprimable à plat, bouts chanfreinés."""
    g = Box(longueur, cote, cote, align=(Align.CENTER, Align.CENTER, Align.MIN))
    bouts = [e for f in g.faces().filter_by(Axis.X) for e in f.edges()]
    return chamfer(bouts, chanfrein)


def grappe(formes, ecart=4.0, largeur_max=None):
    """Dispose de petites pièces côte à côte en rangées sur z = 0."""
    if largeur_max is None:
        largeur_max = PLATEAU[0] - 20
    out, x, y, h_rangee = [], 0.0, 0.0, 0.0
    for f in formes:
        bb = f.bounding_box()
        if x and x + bb.size.X > largeur_max:
            x, y, h_rangee = 0.0, y + h_rangee + ecart, 0.0
        out.append(Pos(x - bb.min.X, y - bb.min.Y, -bb.min.Z) * f)
        x += bb.size.X + ecart
        h_rangee = max(h_rangee, bb.size.Y)
    return Part() + out if len(out) > 1 else out[0]


def sur_face(forme, origine, normale):
    """Aligne une forme négative (z <= 0) sur une face donnée par son origine et sa normale extérieure."""
    from build123d import Plane, Vector
    n = Vector(*normale).normalized()
    x = Vector(0, 0, 1) if abs(n.Z) < 0.9 else Vector(1, 0, 0)
    x = (x - n * x.dot(n)).normalized()
    return Plane(origin=origine, x_dir=x, z_dir=n).location * forme


def centre_gravite(formes):
    """Centre de gravité (x, y, z) pondéré par le volume d'un ensemble de solides."""
    from build123d import CenterOf
    v_tot, sx, sy, sz = 0.0, 0.0, 0.0, 0.0
    for f in formes:
        v = f.volume
        c = f.center(CenterOf.MASS)
        v_tot += v
        sx, sy, sz = sx + v * c.X, sy + v * c.Y, sz + v * c.Z
    return (sx / v_tot, sy / v_tot, sz / v_tot) if v_tot else (0.0, 0.0, 0.0)
