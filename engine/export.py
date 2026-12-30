"""
Exporte les pièces imprimables d'un modèle (STL, 3MF par pièce, 3MF plateau(x), STEP).

    python -m engine.export models/coffret.py '{"paroi": 3.2}'
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import sys
from pathlib import Path

from build123d import Mesher, Pos, Rot, Compound, export_stl, export_step

from engine.build import RACINE, executer, lire_config, mailler

ECART = 6.0
BORD = 4.0


def nom_fichier(s: str) -> str:
    s = re.sub(r"[^\w\- ]", "", s, flags=re.UNICODE).strip().replace(" ", "_")
    return s or "piece"


def est_maillage(forme) -> bool:
    return hasattr(forme, "affichage")


def ajouter_3mf(mesher: Mesher, forme, nom: str):
    if not est_maillage(forme):
        mesher.add_shape(forme, linear_deflection=0.01, angular_deflection=0.1, part_number=nom)
        return
    import ctypes
    from lib3mf import Lib3MF
    v, t = forme.tm.vertices, forme.tm.faces
    obj = mesher.model.AddMeshObject()
    pos = [Lib3MF.Position((ctypes.c_float * 3)(*map(float, p))) for p in v]
    tri = [Lib3MF.Triangle((ctypes.c_uint * 3)(*map(int, f))) for f in t]
    obj.SetGeometry(pos, tri)
    obj.SetType(Lib3MF.ObjectType.Model)
    obj.SetPartNumber(nom)
    mesher.meshes.append(obj)
    mesher.model.AddBuildItem(obj, mesher.wrapper.GetIdentityTransform())


def ecrire_stl(forme, chemin: Path):
    if est_maillage(forme):
        forme.exporter_stl(chemin)
    else:
        export_stl(forme, str(chemin), tolerance=0.01, angular_tolerance=0.1)


def a_plat(forme, rot):
    f = Rot(*rot) * forme if any(rot) else forme
    bb = f.bounding_box()
    return Pos(-bb.center().X, -bb.center().Y, -bb.min.Z) * f


def repartir(poses: list, plateau) -> list[list]:
    """Répartit les pièces sur le minimum de plateaux (étagères + rotation 90°)."""
    lx, ly = plateau[0] - 2 * BORD, plateau[1] - 2 * BORD

    def taille(f):
        bb = f.bounding_box()
        return bb.size.X, bb.size.Y

    plateaux: list[dict] = []

    def essayer(pl, p, f):
        for f2 in (f, Rot(0, 0, 90) * f):
            w, d = taille(f2)
            if w > lx + 1e-6 or d > ly + 1e-6:
                continue
            for et in pl["etageres"]:
                if d <= et[1] + 1e-6 and et[2] + w <= lx + 1e-6:
                    pl["pieces"].append((p, f2, et[2], et[0]))
                    et[2] += w + ECART
                    return True
            if pl["y_libre"] + d <= ly + 1e-6:
                pl["etageres"].append([pl["y_libre"], d, w + ECART])
                pl["pieces"].append((p, f2, 0.0, pl["y_libre"]))
                pl["y_libre"] += d + ECART
                return True
        return False

    def nouveau():
        plateaux.append({"etageres": [], "y_libre": 0.0, "pieces": []})
        return plateaux[-1]

    def cle(pf):
        w, d = taille(pf[1])
        return (-max(w, d), -w * d)

    imposees = sorted((pf for pf in poses if pf[0].meta.get("plateau")), key=lambda pf: int(pf[0].meta["plateau"]))
    libres = sorted((pf for pf in poses if not pf[0].meta.get("plateau")), key=cle)
    for p, f in imposees:
        n = max(1, int(p.meta["plateau"]))
        while len(plateaux) < n:
            nouveau()
        if not essayer(plateaux[n - 1], p, f):
            essayer(nouveau(), p, f) or plateaux[-1]["pieces"].append((p, f, 0.0, 0.0))
    for p, f in libres:
        if not any(essayer(pl, p, f) for pl in plateaux):
            pl = nouveau()
            if not essayer(pl, p, f):
                pl["pieces"].append((p, f, 0.0, 0.0))

    res = []
    for pl in plateaux:
        if not pl["pieces"]:
            continue
        x1 = max(x + taille(f)[0] for _, f, x, _ in pl["pieces"])
        y1 = max(y + taille(f)[1] for _, f, _, y in pl["pieces"])
        ox, oy = (plateau[0] - x1) / 2, (plateau[1] - y1) / 2
        contenu = []
        for p, f, x, y in pl["pieces"]:
            bb = f.bounding_box()
            contenu.append((p, Pos(ox + x - bb.min.X, oy + y - bb.min.Y, -bb.min.Z) * f))
        res.append(contenu)
    return res


def exporter(path: Path, valeurs: dict, maillages: bool = False, complet: bool = True) -> dict:
    with contextlib.redirect_stdout(io.StringIO()):
        model = executer(path, valeurs, flux=False)
    config = lire_config()
    plateau = config.get("plateau", [230, 230, 240])
    places = []
    dossier = RACINE / "exports" / path.stem
    dossier.mkdir(parents=True, exist_ok=True)

    fichiers = []
    imprimables = [p for p in model.pieces.values() if not p.fantome]
    poses = []
    for p in imprimables:
        f = a_plat(p.forme, p.orientation_impression)
        if complet:
            base = dossier / nom_fichier(p.nom)
            ecrire_stl(f, base.with_suffix(".stl"))
            m = Mesher()
            ajouter_3mf(m, f, p.nom)
            m.write(str(base.with_suffix(".3mf")))
            fichiers += [str(base.with_suffix(".stl")), str(base.with_suffix(".3mf"))]
        poses.append((p, f))

    plateaux = repartir(poses, plateau)
    for ancien in dossier.glob(f"{nom_fichier(path.stem)}_plateau*.3mf"):
        ancien.unlink()
    infos_plateaux = []
    for i, contenu in enumerate(plateaux, start=1):
        m = Mesher()
        for p, fp in contenu:
            ajouter_3mf(m, fp, p.nom)
            places.append((p, fp, i))
        chemin = dossier / f"{nom_fichier(path.stem)}_plateau{'' if i == 1 else i}.3mf"
        m.write(str(chemin))
        fichiers.append(str(chemin))
        infos_plateaux.append({"numero": i, "fichier": str(chemin), "pieces": [p.nom for p, _ in contenu]})

    solides = [p.forme for p in imprimables if not est_maillage(p.forme)] if complet else []
    if solides:
        chemin = dossier / f"{nom_fichier(path.stem)}.step"
        try:
            export_step(Compound(solides), str(chemin))
            fichiers.append(str(chemin))
        except Exception as e:
            fichiers.append(f"STEP non exporté : {e}")

    res_maillages = []
    if maillages:
        for p, fp, i in places:
            mm = mailler(fp)
            res_maillages.append({
                "nom": p.nom, "couleur": p.couleur, "bbox": mm["bbox"], "plateau": i,
                "filament": p.meta.get("filament"),
                "maillage": {k: mm[k] for k in ("v", "t", "aretes", "n") if k in mm},
            })
    return {
        "dossier": str(dossier), "fichiers": fichiers, "pieces_plateau": res_maillages,
        "plateaux": infos_plateaux,
        "plateau": infos_plateaux[0]["fichier"] if infos_plateaux else None,
    }


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    res = exporter(Path(sys.argv[1]).resolve(), json.loads(sys.argv[2]) if len(sys.argv) > 2 else {})
    print(json.dumps(res, ensure_ascii=False, indent=2))
