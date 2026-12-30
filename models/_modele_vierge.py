"""
Modèle vierge : copie ce fichier (sans le _ du début) pour commencer un nouvel objet.
"""
from build123d import *  # noqa: F401,F403
from strata import param
from composants import *  # noqa: F401,F403

TITRE = "Nouveau modèle"
DESCRIPTION = ""

PARAMS = {
    "longueur": param(60, 10, 220, 0.5, label="Longueur", groupe="Dimensions"),
    "largeur": param(40, 10, 220, 0.5, label="Largeur", groupe="Dimensions"),
    "hauteur": param(15, 2, 240, 0.5, label="Hauteur", groupe="Dimensions"),
}


def build(p, m):
    piece = boite_arrondie(p.longueur, p.largeur, p.hauteur, rayon=3)
    m.part("Pièce", piece)
    m.dim((-p.longueur / 2, -p.largeur / 2, 0), (p.longueur / 2, -p.largeur / 2, 0), decalage=(0, -10, 0))
    m.step("Bloc")
