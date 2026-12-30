"""
Exécute un modèle et écrit le résultat en JSON, une ligne par événement :
    {"event": "spec", ...}      paramètres du modèle
    {"event": "step", ...}      instantané (pièces maillées + cotes)
    {"event": "done", ...}      contrôles + statistiques
    {"event": "error", ...}     erreur Python avec traceback

Lancé par le serveur dans un processus séparé (un modèle qui plante ne bloque rien).
Utilisable à la main :  python -m engine.build models/coffret.py '{"longueur": 90}'
"""
from __future__ import annotations

import importlib.util
import json
import math
import sys
import time
import traceback
from contextlib import redirect_stdout
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "lib"))

from build123d import Rot  # noqa: E402
from strata import Model, Param, Valeurs  # noqa: E402

TOLERANCE = 0.05       # finesse du maillage (mm)
ANGLE = 0.12           # finesse angulaire (rad) : silhouettes rondes sans facettes visibles


def trianguler(forme, tolerance=TOLERANCE, angle=ANGLE):
    """Triangles de chaque face + normale EXACTE de la surface en chaque sommet (pas une moyenne des triangles,
    qui marbre l'éclairage des surfaces courbes). Sommets propres à chaque face : arêtes vives nettes."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepLib import BRepLib_ToolTriangulatedShape
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    BRepMesh_IncrementalMesh(forme.wrapped, tolerance, False, angle, True)
    v, n, t = [], [], []
    exp = TopExp_Explorer(forme.wrapped, TopAbs_FACE)
    while exp.More():
        face = TopoDS.Face(exp.Current())
        exp.Next()
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        if tri is None:
            continue
        if not tri.HasNormals():
            BRepLib_ToolTriangulatedShape.ComputeNormals_s(face, tri)
        trsf = loc.Transformation()
        inverse = face.Orientation() == TopAbs_REVERSED
        base = len(v) // 3
        for i in range(1, tri.NbNodes() + 1):
            p = tri.Node(i).Transformed(trsf)
            d = tri.Normal(i).Transformed(trsf)
            sg = -1 if inverse else 1
            v += (p.X(), p.Y(), p.Z())
            n += (sg * d.X(), sg * d.Y(), sg * d.Z())
        for j in range(1, tri.NbTriangles() + 1):
            i1, i2, i3 = tri.Triangle(j).Get()
            if inverse:
                i2, i3 = i3, i2
            t += (base + i1 - 1, base + i2 - 1, base + i3 - 1)
    return v, n, t


def r3(x):
    return round(float(x), 3)


def charger(path: Path):
    spec = importlib.util.spec_from_file_location(f"modele_{path.stem}_{time.time_ns()}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def lire_config():
    try:
        return json.loads((RACINE / "config.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


# ---------------------------------------------------------------- maillage
_cache: dict[int, dict] = {}


def mailler(forme) -> dict:
    cle = id(forme)
    if cle in _cache:
        return _cache[cle]
    if hasattr(forme, "affichage"):          # Maillage (fichier téléchargé, lib/maillage.py) : déjà en triangles
        import numpy as np
        sv, st = forme.affichage()
        bb = forme.bounding_box()
        res = {"v": np.round(np.asarray(sv, float), 3).ravel().tolist(), "t": np.asarray(st).ravel().tolist(),
               "aretes": [],
               "bbox": [r3(bb.min.X), r3(bb.min.Y), r3(bb.min.Z), r3(bb.max.X), r3(bb.max.Y), r3(bb.max.Z)],
               "volume": r3(forme.volume)}
        _cache[cle] = res
        _garder.append(forme)
        return res
    try:
        v, nrm, t = trianguler(forme)
        v = [r3(c) for c in v]
        nrm = [round(c, 3) for c in nrm]
    except Exception:                         # repli : triangles seuls, normales calculées par l'interface
        verts, tris = forme.tessellate(TOLERANCE, ANGLE)
        v = [r3(c) for p in verts for c in (p.X, p.Y, p.Z)]
        t = [i for tri in tris for i in tri]
        nrm = None
    aretes = []
    for e in forme.edges():
        try:
            n = 2 if e.geom_type.name == "LINE" else max(8, min(96, int(e.length / 1.5)))
            pts = [e.position_at(i / (n - 1)) for i in range(n)]
            aretes.append([r3(c) for p in pts for c in (p.X, p.Y, p.Z)])
        except Exception:
            pass
    bb = forme.bounding_box()
    res = {
        "v": v, "t": t, "aretes": aretes, **({"n": nrm} if nrm else {}),
        "bbox": [r3(bb.min.X), r3(bb.min.Y), r3(bb.min.Z), r3(bb.max.X), r3(bb.max.Y), r3(bb.max.Z)],
        "volume": r3(getattr(forme, "volume", 0.0)),
    }
    _cache[cle] = res
    _garder.append(forme)  # garde la forme vivante pour que id() reste unique
    return res


_garder: list = []


def instantane(model: Model, envoyees: dict | None = None) -> dict:
    """Pièces et cotes d'une étape. Une pièce dont la forme n'a pas changé depuis l'étape précédente
    est envoyée sans maillage, avec "meme": true : l'interface reprend celui qu'elle a déjà."""
    pieces = []
    for p in model.pieces.values():
        m = mailler(p.forme)
        d = {"nom": p.nom, "couleur": p.couleur, "eclate": p.eclate, "fantome": p.fantome,
             "opacite": p.opacite, "materiau": p.materiau, "groupe": p.groupe, "bbox": m["bbox"], "volume": m["volume"]}
        if envoyees is not None and envoyees.get(p.nom) == id(p.forme):
            d["meme"] = True
        else:
            d["maillage"] = {k: m[k] for k in ("v", "t", "aretes", "n") if k in m}
        if envoyees is not None:
            envoyees[p.nom] = id(p.forme)
        pieces.append(d)
    return {"pieces": pieces, "cotes": model.cotes}


# ---------------------------------------------------------------- contrôles
def controles(model: Model, config: dict) -> list[dict]:
    alertes = []
    plateau = config.get("plateau", [230, 230, 240])
    jeu_min = config.get("jeu_min", 0.1)
    for n in model.notes:
        alertes.append({"niveau": "info", "texte": n})

    pieces = list(model.pieces.values())
    for p in pieces:
        if p.fantome:
            continue
        # taille dans l'orientation d'impression (celle de l'export), pas dans la vue
        rot = p.orientation_impression
        bb = (Rot(*rot) * p.forme if any(rot) else p.forme).bounding_box()
        x, y, z = bb.size.X, bb.size.Y, bb.size.Z
        tient = z <= plateau[2] and ((x <= plateau[0] and y <= plateau[1]) or (y <= plateau[0] and x <= plateau[1]))
        if not tient:
            ailleurs = all(d <= l for d, l in zip(sorted([x, y, z]), sorted(plateau)))
            alertes.append({"niveau": "attention" if ailleurs else "erreur", "piece": p.nom,
                            "texte": f"{p.nom} : {x:.0f}×{y:.0f}×{z:.0f} mm posée pour l'impression, ne tient pas "
                                     f"sur le plateau {plateau[0]}×{plateau[1]}×{plateau[2]}"
                                     + (" (elle tiendrait tournée : régler orientation_impression)" if ailleurs else "")})
        try:
            if not p.forme.is_valid:
                alertes.append({"niveau": "erreur", "piece": p.nom, "texte": f"{p.nom} : géométrie invalide (solide cassé)"})
        except Exception:
            pass

    # collisions et jeux entre toutes les paires
    for i in range(len(pieces)):
        for j in range(i + 1, len(pieces)):
            a, b = pieces[i], pieces[j]
            if hasattr(b.forme, "affichage") and not hasattr(a.forme, "affichage"):
                a, b = b, a        # un Maillage à gauche : ses booléens acceptent une forme build123d, pas l'inverse
            if a.fantome and b.fantome:
                continue      # deux morceaux de l'objet de référence : rien à vérifier (et c'est le plus lent)
            ba, bb = a.forme.bounding_box(), b.forme.bounding_box()
            if (ba.min.X > bb.max.X + 1 or bb.min.X > ba.max.X + 1 or ba.min.Y > bb.max.Y + 1
                    or bb.min.Y > ba.max.Y + 1 or ba.min.Z > bb.max.Z + 1 or bb.min.Z > ba.max.Z + 1):
                continue
            try:
                inter = a.forme & b.forme
                vol = inter.volume if inter is not None else 0
            except Exception:
                vol = 0
            if vol > 0.01 and hasattr(a.forme, "affichage") and hasattr(b.forme, "affichage") \
                    and vol < 0.002 * min(a.forme.volume, b.forme.volume):
                # deux morceaux d'un fichier téléchargé, faits pour être collés : ils s'emboîtent un peu, c'est normal
                alertes.append({"niveau": "info", "pieces": [a.nom, b.nom],
                                "texte": f"{a.nom} et {b.nom} s'emboîtent ({vol:.1f} mm³) : morceaux à coller"})
                continue
            if vol > 0.01:
                alertes.append({"niveau": "erreur", "pieces": [a.nom, b.nom],
                                "texte": f"Collision {a.nom} ↔ {b.nom} : {vol:.1f} mm³ se chevauchent"})
                continue
            try:
                d = a.forme.distance_to(b.forme)
            except Exception:
                continue
            if 1e-6 < d < jeu_min:
                alertes.append({"niveau": "attention", "pieces": [a.nom, b.nom],
                                "texte": f"Jeu très faible {a.nom} ↔ {b.nom} : {d:.2f} mm (min conseillé {jeu_min} mm)"})
            elif d <= 1e-6:
                alertes.append({"niveau": "info", "pieces": [a.nom, b.nom],
                                "texte": f"{a.nom} et {b.nom} se touchent (contact sans jeu)"})
    return alertes


def stats(model: Model, config: dict) -> dict:
    dens = config.get("densite", {"PLA": 1.24})
    remp = config.get("remplissage_estime", 0.35)
    out = []
    for p in model.pieces.values():
        if p.fantome:
            continue
        vol = p.forme.volume
        # estimation grossière : parois pleines + remplissage partiel
        masse = vol / 1000 * dens.get(p.materiau, 1.24) * (0.45 + 0.55 * remp)
        out.append({"nom": p.nom, "volume_cm3": round(vol / 1000, 2), "masse_g": round(masse, 1)})
    return {"pieces": out, "masse_totale_g": round(sum(x["masse_g"] for x in out), 1)}


# ---------------------------------------------------------------- exécution
_sortie = None   # flux des événements JSON (les print() d'un modèle partent sur stderr)


def emit(obj):
    out = _sortie or sys.stdout
    out.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")
    out.flush()


def preparer(path: Path, valeurs: dict):
    mod = charger(path)
    params = getattr(mod, "PARAMS", {}) or {}
    p = Valeurs()
    for nom, prm in params.items():
        if not isinstance(prm, Param):
            prm = Param(prm)
            params[nom] = prm
        p[nom] = prm.clamp(valeurs[nom]) if nom in valeurs else prm.defaut
    return mod, params, p


def executer(path: Path, valeurs: dict, flux=True):
    global _sortie
    t0 = time.time()
    config = lire_config()
    _sortie = sys.stdout
    # un print() dans un modèle ne doit pas se mêler aux lignes JSON : il part sur stderr (journal)
    with redirect_stdout(sys.stderr):
        mod, params, p = preparer(path, valeurs)
    emit({"event": "spec", "modele": path.stem, "titre": getattr(mod, "TITRE", path.stem),
          "description": getattr(mod, "DESCRIPTION", ""),
          "params": [prm.spec(n) for n, prm in params.items()], "valeurs": dict(p)})
    n = {"i": 0}
    envoyees: dict[str, int] = {}     # pièce -> forme déjà envoyée à l'interface (son maillage n'est pas renvoyé)

    def on_step(label, model):
        if flux:
            emit({"event": "step", "index": n["i"], "label": label, **instantane(model, envoyees)})
        n["i"] += 1

    model = Model(on_step)
    with redirect_stdout(sys.stderr):
        mod.build(p, model)
    if model._modifie or n["i"] == 0:
        model.step("Terminé")
    emit({"event": "done", "alertes": controles(model, config), "stats": stats(model, config),
          "duree": round(time.time() - t0, 2), "etapes": n["i"]})
    return model


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["--attente"]:
        # processus « en réserve » du serveur : build123d est déjà importé (≈ 1,8 s gagnées),
        # il attend sur l'entrée standard une ligne {"chemin": ..., "valeurs": {...}}, construit puis s'arrête
        ligne = sys.stdin.readline()
        if not ligne.strip():
            return
        tache = json.loads(ligne)
        path, valeurs = Path(tache["chemin"]).resolve(), tache.get("valeurs") or {}
    else:
        path = Path(sys.argv[1]).resolve()
        valeurs = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
    try:
        executer(path, valeurs)
    except Exception as e:
        tb = traceback.format_exc()
        ligne = None
        for fr in traceback.extract_tb(e.__traceback__):
            if Path(fr.filename).resolve() == path:
                ligne = fr.lineno
        emit({"event": "error", "message": f"{type(e).__name__}: {e}", "traceback": tb, "ligne": ligne})
        sys.exit(1)


if __name__ == "__main__":
    main()
