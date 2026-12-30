"""
strata.py — API publique des modèles paramétriques STRATA.

    PARAMS = {"largeur": param(80, 40, 200, 0.5, label="Largeur", groupe="Dimensions")}
    def build(p, m):
        m.part("Corps", forme, couleur="#3fa7ff", eclate=(0, 0, -1))
        m.dim((0, 0, 0), (p.largeur, 0, 0), decalage=(0, -10, 0))
        m.step("Corps")

Unités : millimètres, axe Z vers le haut.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

PALETTE = [
    "#3fa7ff", "#ff8a3d", "#7ee081", "#c792ea", "#ffd166",
    "#ef476f", "#06d6a0", "#8ecae6", "#f4a261", "#b5e48c",
]


@dataclass
class Param:
    defaut: Any
    mini: float | None = None
    maxi: float | None = None
    pas: float | None = None
    unite: str = "mm"
    label: str | None = None
    groupe: str = "Général"

    def spec(self, nom: str) -> dict:
        kind = "bool" if isinstance(self.defaut, bool) else "number"
        return {
            "nom": nom,
            "type": kind,
            "defaut": self.defaut,
            "min": self.mini,
            "max": self.maxi,
            "pas": self.pas,
            "unite": self.unite if kind == "number" else "",
            "label": self.label or nom.replace("_", " ").capitalize(),
            "groupe": self.groupe,
        }

    def clamp(self, v):
        if isinstance(self.defaut, bool):
            return bool(v)
        try:
            v = float(v)
        except (TypeError, ValueError):
            return self.defaut
        if self.mini is not None:
            v = max(self.mini, v)
        if self.maxi is not None:
            v = min(self.maxi, v)
        if isinstance(self.defaut, int) and (self.pas is None or float(self.pas).is_integer()):
            v = int(round(v))
        return v


def param(defaut, mini=None, maxi=None, pas=None, unite="mm", label=None, groupe="Général") -> Param:
    """Déclare un paramètre réglable dans l'interface (curseur ou bascule)."""
    return Param(defaut, mini, maxi, pas, unite, label, groupe)


class Valeurs(dict):
    """Accès par attribut aux valeurs de paramètres (p.largeur)."""

    def __getattr__(self, k):
        try:
            return self[k]
        except KeyError as e:
            raise AttributeError(f"Paramètre inconnu : {k}") from e


_GARDER = object()


@dataclass
class Piece:
    nom: str
    forme: Any
    couleur: str
    eclate: tuple | None = None
    fantome: bool = False
    opacite: float | None = None
    orientation_impression: tuple = (0, 0, 0)
    materiau: str = "PLA"
    meta: dict = field(default_factory=dict)
    groupe: str | None = None


class Model:
    """Collecte les pièces, cotes, notes et étapes durant l'exécution de build()."""

    def __init__(self, emit: Callable[[str, "Model"], None] | None = None):
        self.pieces: dict[str, Piece] = {}
        self.cotes: list[dict] = []
        self.notes: list[str] = []
        self._emit = emit
        self._n_couleur = 0
        self._modifie = False

    def part(self, nom, forme, couleur=None, eclate=_GARDER, fantome=_GARDER, opacite=_GARDER,
             orientation_impression=_GARDER, materiau=_GARDER, groupe=_GARDER, **meta):
        """Ajoute ou met à jour une pièce en conservant ses options existantes."""
        ancienne = self.pieces.get(nom)

        def garde(valeur, attribut, defaut):
            if valeur is not _GARDER:
                return valeur
            return getattr(ancienne, attribut) if ancienne else defaut

        if couleur is None:
            couleur = ancienne.couleur if ancienne else PALETTE[self._n_couleur % len(PALETTE)]
            if not ancienne:
                self._n_couleur += 1
        self.pieces[nom] = Piece(
            nom, forme, couleur,
            garde(eclate, "eclate", None),
            garde(fantome, "fantome", False),
            garde(opacite, "opacite", None),
            tuple(garde(orientation_impression, "orientation_impression", (0, 0, 0))),
            garde(materiau, "materiau", "PLA"),
            {**(ancienne.meta if ancienne else {}), **meta},
            groupe=garde(groupe, "groupe", None),
        )
        self._modifie = True
        return forme

    piece = part

    def reference(self, nom, forme, couleur="#9aa4b2", eclate=_GARDER, opacite=0.35, groupe=_GARDER):
        """Objet de référence : affiché en transparence, vérifié en collision, non exporté."""
        return self.part(nom, forme, couleur=couleur, eclate=eclate, fantome=True, opacite=opacite, groupe=groupe)

    def remove(self, nom):
        self.pieces.pop(nom, None)
        self._modifie = True

    def dim(self, a, b, label=None, decalage=(0, 0, 0), piece=None):
        """Cote entre deux points (suit la pièce en vue éclatée si piece est fourni)."""
        self.cotes.append({
            "a": [float(x) for x in a],
            "b": [float(x) for x in b],
            "label": label,
            "decalage": [float(x) for x in decalage],
            "piece": piece,
        })
        self._modifie = True

    cote = dim

    def note(self, texte: str):
        """Ajoute une note informative dans le panneau Alertes."""
        self.notes.append(texte)

    def step(self, label: str):
        """Émet un instantané de construction vers l'interface."""
        if self._emit:
            self._emit(label, self)
        self._modifie = False

    etape = step
