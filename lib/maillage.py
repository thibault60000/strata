"""
maillage.py — travailler avec un modèle téléchargé (STL, 3MF, OBJ, ZIP) comme avec une pièce build123d.

    from maillage import importer, kit
    vaisseau = importer("bibliotheque/vaisseau/corps.stl").poser().echelle(1.5)
    m.part("Vaisseau", vaisseau)                     # s'affiche, s'exporte, se découpe dans Orca comme le reste
    haut, bas = vaisseau.couper((0, 0, 40), (0, 0, 1))   # deux moitiés fermées (faces de coupe bouchées)
    bas = bas - Pos(0, 0, 0) * Cylinder(4, 20)       # booléens avec des formes build123d (trou de mât…)
    morceaux = kit(vaisseau)                          # coupé pour tenir sur le plateau, avec logements de goupilles

Un Maillage se comporte comme une forme build123d pour le moteur : Pos(...) * m, Rot(...) * m, m.bounding_box(),
m.volume, m + forme, m - forme, m & forme. Les booléens passent par manifold3d (rapide, même sur 500 000 triangles).
Le fichier doit être « étanche » (fermé) ; sinon importer() tente une réparation et le dit dans m.notes.
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import numpy as np
import trimesh
import manifold3d as mf

RACINE = Path(__file__).resolve().parent.parent
EXTENSIONS = (".stl", ".3mf", ".obj", ".ply", ".off", ".glb")
AFFICHAGE_MAX = 600_000      # limite de triangles pour l'aperçu (l'export garde le maillage complet)


class _Vec:
    __slots__ = ("X", "Y", "Z")

    def __init__(self, x, y, z):
        self.X, self.Y, self.Z = float(x), float(y), float(z)

    def __iter__(self):
        return iter((self.X, self.Y, self.Z))

    def __repr__(self):
        return f"({self.X:.2f}, {self.Y:.2f}, {self.Z:.2f})"


class Boite:
    """Boîte englobante, mêmes noms que celle de build123d (min, max, size, center())."""

    def __init__(self, bornes):
        (x0, y0, z0), (x1, y1, z1) = bornes
        self.min, self.max = _Vec(x0, y0, z0), _Vec(x1, y1, z1)
        self.size = _Vec(x1 - x0, y1 - y0, z1 - z0)

    def center(self):
        return _Vec((self.min.X + self.max.X) / 2, (self.min.Y + self.max.Y) / 2, (self.min.Z + self.max.Z) / 2)


# ---------------------------------------------------------------- conversions
def _vers_manifold(tm: trimesh.Trimesh) -> mf.Manifold:
    m = mf.Manifold(mf.Mesh(vert_properties=np.ascontiguousarray(tm.vertices, np.float32),
                            tri_verts=np.ascontiguousarray(tm.faces, np.uint32)))
    if m.status() != mf.Error.NoError:
        raise ValueError(f"maillage non fermé ({m.status()})")
    return m


def _depuis_manifold(m: mf.Manifold) -> trimesh.Trimesh:
    me = m.to_mesh()
    return trimesh.Trimesh(np.asarray(me.vert_properties)[:, :3], np.asarray(me.tri_verts), process=False)


def _forme_vers_trimesh(forme, tolerance=0.02, angle=0.15) -> trimesh.Trimesh:
    verts, tris = forme.tessellate(tolerance, angle)
    tm = trimesh.Trimesh(np.array([(v.X, v.Y, v.Z) for v in verts]), np.array(tris), process=True)
    tm.merge_vertices()
    tm.fix_normals()
    return tm


def en_maillage(forme) -> "Maillage":
    """Forme build123d (ou Maillage) => Maillage."""
    if isinstance(forme, Maillage):
        return forme
    return Maillage(_forme_vers_trimesh(forme))


def _matrice(loc) -> np.ndarray:
    """Location build123d => matrice 4×4."""
    t = loc.wrapped.Transformation()
    m = np.eye(4)
    for i in range(3):
        for j in range(4):
            m[i, j] = t.Value(i + 1, j + 1)
    return m


# ---------------------------------------------------------------- le maillage
class Maillage:
    """Un solide décrit par des triangles (fichier téléchargé), utilisable comme une pièce."""

    def __init__(self, tm: trimesh.Trimesh, notes: list[str] | None = None):
        self.tm = tm
        self.notes = list(notes or [])
        self._mf = None
        self._aff = None

    # -- ce que le moteur attend d'une forme
    def __repr__(self):
        b = self.bounding_box()
        return f"Maillage({len(self.tm.faces)} triangles, {b.size.X:.1f}×{b.size.Y:.1f}×{b.size.Z:.1f} mm)"

    @property
    def manifold(self) -> mf.Manifold:
        if self._mf is None:
            self._mf = _vers_manifold(self.tm)
        return self._mf

    @property
    def volume(self) -> float:
        try:
            return float(self.manifold.volume())
        except ValueError:
            return float(abs(self.tm.volume))

    @property
    def is_valid(self) -> bool:
        """Solide utilisable pour les booléens et les découpes (manifold3d l'accepte)."""
        try:
            self.manifold
            return True
        except ValueError:
            return False

    is_empty = False
    label = None
    color = None

    def bounding_box(self, *a, **k) -> Boite:
        return Boite(self.tm.bounds)

    def center(self, *a, **k) -> _Vec:
        """Centre de gravité (plein, même matière)."""
        if self.tm.is_watertight:
            return _Vec(*self.tm.center_mass)
        # sommets confondus (pincements) : trimesh ne le voit pas fermé, mais manifold3d si => son maillage à lui
        try:
            o = self.manifold.to_mesh()
            tm = trimesh.Trimesh(np.asarray(o.vert_properties)[:, :3], np.asarray(o.tri_verts), process=False)
            return _Vec(*tm.center_mass)
        except ValueError:
            return _Vec(*self.tm.bounds.mean(axis=0))

    def edges(self):
        return []

    def faces(self):
        return []

    def tessellate(self, *a, **k):
        return [_Vec(*v) for v in self.tm.vertices], [tuple(f) for f in self.tm.faces]

    def affichage(self):
        """(sommets, triangles) allégés pour l'interface, l'export garde le maillage complet."""
        if self._aff is None:
            tm = self.tm
            if len(tm.faces) > AFFICHAGE_MAX:
                try:
                    import fast_simplification
                    v, f = fast_simplification.simplify(np.asarray(tm.vertices, np.float32), np.asarray(tm.faces),
                                                        target_reduction=1 - AFFICHAGE_MAX / len(tm.faces))
                    tm = trimesh.Trimesh(v, f, process=False)
                except Exception:
                    pass
            self._aff = (np.asarray(tm.vertices), np.asarray(tm.faces))
        return self._aff

    def moved(self, loc) -> "Maillage":
        """Pos(...) * m, Rot(...) * m : appelé par build123d."""
        return self.transformer(_matrice(loc))

    def transformer(self, matrice) -> "Maillage":
        tm = self.tm.copy()
        tm.apply_transform(matrice)
        return Maillage(tm, self.notes)

    def distance_to(self, autre) -> float:
        """Distance approchée (entre sommets) : sert au contrôle des jeux."""
        from scipy.spatial import cKDTree
        b = en_maillage(autre).tm.vertices
        return float(cKDTree(self.tm.vertices).query(b, k=1)[0].min())

    # -- booléens (avec un Maillage ou une forme build123d)
    def _op(self, autre, op) -> "Maillage":
        a, b = self.manifold, en_maillage(autre).manifold
        r = {"+": a + b, "-": a - b, "&": a ^ b}[op]
        return Maillage(_depuis_manifold(r), self.notes)

    def __add__(self, autre):
        return self._op(autre, "+")

    __radd__ = __add__

    def __sub__(self, autre):
        return self._op(autre, "-")

    def __rsub__(self, autre):
        return en_maillage(autre)._op(self, "-")

    def __and__(self, autre):
        return self._op(autre, "&")

    __rand__ = __and__

    # -- placement
    def echelle(self, f: float | tuple) -> "Maillage":
        m = np.eye(4)
        m[:3, :3] *= np.array(f if isinstance(f, (tuple, list)) else (f, f, f), float)
        return self.transformer(m)

    def deplacer(self, x=0.0, y=0.0, z=0.0) -> "Maillage":
        m = np.eye(4)
        m[:3, 3] = (x, y, z)
        return self.transformer(m)

    def tourner(self, rx=0.0, ry=0.0, rz=0.0) -> "Maillage":
        """Rotations en degrés autour de X, puis Y, puis Z (comme Rot de build123d)."""
        from build123d import Rot
        return self.moved(Rot(rx, ry, rz))

    def miroir(self, axe: str = "x", plan: float = 0.0) -> "Maillage":
        """Symétrique par rapport au plan perpendiculaire à `axe` passant par `plan` (ex. axe="x", plan=0 :
        le plan YZ). Sert aux pièces fournies une seule fois « à imprimer en double, une en miroir » (bras, ailes…)."""
        i = "xyz".index(axe.lower())
        m = np.eye(4)
        m[i, i] = -1.0
        m[i, 3] = 2.0 * plan
        tm = self.tm.copy()
        tm.apply_transform(m)
        return Maillage(tm, self.notes)

    def poser(self) -> "Maillage":
        """Centré en X/Y, posé sur z = 0."""
        (x0, y0, z0), (x1, y1, _) = self.tm.bounds
        return self.deplacer(-(x0 + x1) / 2, -(y0 + y1) / 2, -z0)

    def taille_max(self, mm: float) -> "Maillage":
        """Met à l'échelle pour que la plus grande dimension fasse `mm`."""
        return self.echelle(mm / max(self.bounding_box().size))

    # -- découpe
    def couper(self, origine, normale):
        """Coupe par un plan. Renvoie (côté de la normale, autre côté), chacun fermé (face de coupe bouchée).
        Un côté vide vaut None."""
        n = np.asarray(normale, float)
        n = n / np.linalg.norm(n)
        a, b = self.manifold.split_by_plane(tuple(n), float(np.dot(n, origine)))
        conv = lambda x: None if x.is_empty() else Maillage(_depuis_manifold(x), self.notes)  # noqa: E731
        return conv(a), conv(b)

    def morceaux(self) -> list["Maillage"]:
        """Les parties séparées (îlots) du maillage, les plus grosses d'abord."""
        parts = [Maillage(_depuis_manifold(x), self.notes) for x in self.manifold.decompose()]
        return sorted(parts, key=lambda p: -p.volume)

    # -- fichiers
    def exporter_stl(self, chemin):
        self.tm.export(str(chemin))


# ---------------------------------------------------------------- lecture des fichiers
def _charger_un(donnees: bytes, nom: str) -> list[trimesh.Trimesh]:
    ext = Path(nom).suffix.lower().lstrip(".")
    obj = trimesh.load(io.BytesIO(donnees), file_type=ext, force=None)
    if isinstance(obj, trimesh.Scene):
        return [g for g in obj.dump() if isinstance(g, trimesh.Trimesh) and len(g.faces)]
    return [obj] if isinstance(obj, trimesh.Trimesh) and len(obj.faces) else []


def _separer_aretes(tm: trimesh.Trimesh) -> trimesh.Trimesh:
    """Arêtes partagées par plus de 2 triangles (deux coques qui se touchent le long d'une arête, fréquent dans les
    fichiers faits pour la résine) : chaque nappe reçoit ses propres sommets, et chaque coque redevient fermée."""
    f = np.array(tm.faces)
    a = np.sort(f[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1)
    cles, nb = np.unique(a, axis=0, return_counts=True)
    mauvaises = {tuple(e) for e in cles[nb > 2].tolist()}
    if not mauvaises:
        return tm
    v = list(np.asarray(tm.vertices))
    for s in sorted({x for e in mauvaises for x in e}):
        autour = np.where((f == s).any(axis=1))[0].tolist()
        parent = {i: i for i in autour}

        def racine(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        par_arete: dict[tuple, list] = {}
        for i in autour:
            for x in f[i]:
                if x != s:
                    par_arete.setdefault((min(s, x), max(s, x)), []).append(i)
        for e, faces in par_arete.items():
            if e not in mauvaises:
                for j in faces[1:]:
                    parent[racine(j)] = racine(faces[0])
        groupes: dict[int, list] = {}
        for i in autour:
            groupes.setdefault(racine(i), []).append(i)
        for g in list(groupes.values())[1:]:
            v.append(v[s])
            for i in g:
                f[i][f[i] == s] = len(v) - 1
    return trimesh.Trimesh(np.array(v), f, process=False)


def _reparer(tm: trimesh.Trimesh) -> tuple[trimesh.Trimesh, list[str]]:
    """Rend le maillage utilisable : sommets fusionnés, coques séparées puis réunies en un seul solide propre
    (manifold3d), trous bouchés. Les coques qui restent ouvertes sont gardées telles quelles (avec une note)."""
    notes = []
    tm.merge_vertices()
    tm.update_faces(tm.nondegenerate_faces())
    tm.update_faces(tm.unique_faces())
    tm.remove_unreferenced_vertices()
    if tm.body_count <= 1:
        try:
            _vers_manifold(tm)
            trimesh.repair.fix_normals(tm)
            return tm, notes                # déjà propre
        except ValueError:
            pass
    # plusieurs coques (souvent superposées : elles scintillent à l'écran et comptent deux fois dans le volume)
    # => chacune réparée, puis toutes réunies en un seul solide
    bons, ouverts = [], []
    for c in tm.split(only_watertight=False):
        c = _separer_aretes(c)
        if not c.is_watertight:
            trimesh.repair.fill_holes(c)
        try:
            trimesh.repair.fix_normals(c)
            bons.append(_vers_manifold(c))
        except ValueError:
            ouverts.append(c)
    if bons:
        union = mf.Manifold.batch_boolean(bons, mf.OpType.Add)
        propre = _depuis_manifold(union)
        if ouverts:
            propre = trimesh.util.concatenate([propre] + ouverts)
        tm = propre
    if ouverts:
        notes.append(f"{len(ouverts)} morceau(x) du fichier ne sont pas fermés : les découpes et les trous peuvent "
                     "échouer à ces endroits (le réparer dans Orca : clic droit > Réparer le modèle).")
    return tm, notes


def fichiers_de(chemin) -> list[Path]:
    """Fichiers 3D d'un dossier (récursif), triés par nom."""
    p = _resoudre(chemin)
    if p.is_file():
        return [p]
    return sorted(f for f in p.rglob("*") if f.suffix.lower() in EXTENSIONS + (".zip",))


def _resoudre(chemin) -> Path:
    p = Path(chemin)
    return p if p.is_absolute() else RACINE / p


def importer(chemin, unite: float = 1.0, separer: bool = False):
    """Lit un STL / 3MF / OBJ / ZIP (chemin relatif à la racine du projet, ex. "bibliotheque/x/corps.stl").
    Plusieurs objets dans le fichier : réunis en un seul Maillage, ou une liste si separer=True.
    unite : 25.4 si le fichier est en pouces, 10 s'il est en cm."""
    p = _resoudre(chemin)
    brut: list[trimesh.Trimesh] = []
    if p.suffix.lower() == ".zip":
        with zipfile.ZipFile(p) as z:
            for n in sorted(z.namelist()):
                if Path(n).suffix.lower() in EXTENSIONS and not n.startswith("__MACOSX"):
                    brut += _charger_un(z.read(n), n)
    else:
        brut = _charger_un(p.read_bytes(), p.name)
    if not brut:
        raise ValueError(f"Aucun objet 3D lisible dans {p.name}")
    res = []
    for tm in brut:
        tm, notes = _reparer(tm)
        if unite != 1.0:
            tm.apply_scale(unite)
        res.append(Maillage(tm, notes))
    if separer:
        return res
    if len(res) == 1:
        return res[0]
    tm = trimesh.util.concatenate([r.tm for r in res])
    return Maillage(tm, sorted({n for r in res for n in r.notes}))


def _nom_piece(chemin: Path, pris: set) -> str:
    import re
    n = re.sub(r"[_\-]+", " ", Path(chemin).stem).strip()[:40] or "Pièce"
    n = n[:1].upper() + n[1:]
    base, i = n, 2
    while n in pris:
        n, i = f"{base} {i}", i + 1
    pris.add(n)
    return n


def ensemble(chemins, ecart: float = 10.0) -> list[tuple[str, Maillage]]:
    """Les fichiers d'un modèle téléchargé, prêts à afficher : [(nom de pièce, Maillage)].
    S'ils partagent le même repère (morceaux d'un assemblage), ils gardent leur place ; s'ils se chevauchent
    (chaque fichier centré sur l'origine), ils sont rangés côte à côte. L'ensemble est centré et posé sur z = 0."""
    pris: set = set()
    items = []
    for c in chemins:
        for i, m in enumerate(importer(c, separer=True)):
            items.append((_nom_piece(Path(c).with_name(Path(c).stem + (f" {i + 1}" if i else "")), pris), m))
    if not items:
        raise ValueError("Aucun fichier 3D dans le dossier")

    def chevauche(a: Maillage, b: Maillage) -> bool:
        (a0, a1), (b0, b1) = a.tm.bounds, b.tm.bounds
        inter = np.clip(np.minimum(a1, b1) - np.maximum(a0, b0), 0, None).prod()
        return inter > 0.25 * min(np.prod(a1 - a0), np.prod(b1 - b0))

    if any(chevauche(items[i][1], items[j][1]) for i in range(len(items)) for j in range(i + 1, len(items))):
        ranges, x = [], 0.0
        for nom, m in items:
            m = m.poser()
            b = m.bounding_box()
            ranges.append((nom, m.deplacer(x - b.min.X, 0, 0)))
            x += b.size.X + ecart
        items = ranges
    lo = np.min([m.tm.bounds[0] for _, m in items], axis=0)
    hi = np.max([m.tm.bounds[1] for _, m in items], axis=0)
    dx, dy, dz = -(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]
    return [(nom, m.deplacer(dx, dy, dz)) for nom, m in items]


# ---------------------------------------------------------------- découpe en kit
def _points_goupilles(section: mf.CrossSection, retrait: float, n: int = 2):
    """Points à l'intérieur de la section, à `retrait` mm du bord au moins, aussi écartés que possible."""
    interieur = section.offset(-retrait, mf.JoinType.Round) if hasattr(mf, "JoinType") else section.offset(-retrait)
    if interieur.is_empty():
        return []
    parts = sorted(interieur.decompose(), key=lambda c: -c.area())
    pts = [np.array(p) for poly in parts[0].to_polygons() for p in poly]
    if not pts:
        return []
    if n == 1 or len(pts) == 1:
        return [pts[0]]
    pts = np.array(pts)
    d = np.linalg.norm(pts[:, None, :] - pts[None, :, :], axis=2)
    i, j = np.unravel_index(np.argmax(d), d.shape)
    return [pts[i], pts[j]]


_AXES = {0: (0, 90, 0), 1: (-90, 0, 0), 2: (0, 0, 0)}     # rotation qui amène l'axe X / Y / Z sur Z


def kit(maillage: Maillage, plateau=(230, 230, 240), marge: float = 12.0, cote_goupille: float = 4.0,
        profondeur: float = 6.0, jeu: float = 0.15):
    """Coupe un maillage en morceaux qui tiennent sur le plateau (coupes droites, au milieu du plus grand côté,
    jusqu'à ce que chaque morceau tienne), et creuse dans chaque face de coupe deux logements de goupille carrés
    (goupille(cote_goupille, 2 * profondeur) dans composants.py).

    Renvoie un dict : {"morceaux": [{"forme": Maillage, "orientation": (rx, ry, rz), "coupes": n}],
                       "goupilles": nombre de goupilles à imprimer, "notes": [...]}.
    "orientation" pose la plus grande face de coupe du morceau sur le plateau (faces planes : pas de support dessous)."""
    from build123d import Box, Align
    lim = sorted(plateau)
    a_couper = [(maillage, [])]       # (morceau, [(axe, signe, aire)] faces de coupe)
    finis, notes, n_goupilles = [], [], 0
    while a_couper:
        m, faces = a_couper.pop()
        t = m.bounding_box().size
        dims = sorted([t.X, t.Y, t.Z])
        if all(d <= l - marge for d, l in zip(dims, lim)) or len(finis) + len(a_couper) > 60:
            finis.append((m, faces))
            continue
        axe = int(np.argmax([t.X, t.Y, t.Z]))
        b = m.bounding_box()
        mil = ((b.min.X, b.min.Y, b.min.Z)[axe] + (b.max.X, b.max.Y, b.max.Z)[axe]) / 2
        n = [0.0, 0.0, 0.0]
        n[axe] = 1.0
        o = [0.0, 0.0, 0.0]
        o[axe] = mil
        haut, bas = m.couper(o, n)
        if haut is None or bas is None:
            finis.append((m, faces))
            continue
        # section de coupe : on amène l'axe de coupe sur Z puis on tranche
        from build123d import Rot
        mat = _matrice(Rot(*_AXES[axe]))          # rotation pure : amène l'axe de coupe sur ±Z
        inv = mat.T
        zc = float((mat[:3, :3] @ np.array(o))[2])
        section = m.manifold.transform(mat[:3, :]).slice(zc)
        aire = section.area()
        retrait = cote_goupille * 0.75 + 1.6
        pts = _points_goupilles(section, retrait, 2 if aire > 6 * cote_goupille ** 2 else 1)
        c = cote_goupille + 2 * jeu
        boite = en_maillage(Box(c, c, 2 * (profondeur + 0.4), align=(Align.CENTER, Align.CENTER, Align.CENTER)))
        for px, py in pts:
            p3 = (inv[:3, :3] @ np.array([px, py, zc]))
            logement = boite.transformer(inv).deplacer(*p3)     # axe du logement = axe de coupe, centré sur la coupe
            essai_h, essai_b = haut - logement, bas - logement
            vide = logement.volume / 2
            if (haut.volume - essai_h.volume) > 0.97 * vide and (bas.volume - essai_b.volume) > 0.97 * vide:
                haut, bas = essai_h, essai_b
                n_goupilles += 1
            else:
                notes.append(f"Coupe à {'XYZ'[axe]} = {mil:.0f} mm : trop fine pour une goupille à un endroit, "
                             "à coller sans goupille.")
        a_couper.append((haut, faces + [(axe, -1, aire)]))
        a_couper.append((bas, faces + [(axe, +1, aire)]))

    morceaux = []
    for m, faces in finis:
        orient = (0, 0, 0)
        if faces:
            axe, signe, _ = max(faces, key=lambda f: f[2])
            # la face de coupe regarde vers signe·axe : on la tourne vers le bas (-Z)
            orient = {(2, 1): (180, 0, 0), (2, -1): (0, 0, 0), (0, 1): (0, 90, 0), (0, -1): (0, -90, 0),
                      (1, 1): (-90, 0, 0), (1, -1): (90, 0, 0)}[(axe, signe)]
        morceaux.append({"forme": m, "orientation": orient, "coupes": len(faces)})
    morceaux.sort(key=lambda d: (-d["forme"].bounding_box().center().Z, d["forme"].bounding_box().center().X))
    return {"morceaux": morceaux, "goupilles": n_goupilles, "notes": notes}
