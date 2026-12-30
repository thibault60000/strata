"""
Découpe le modèle affiché avec Orca Slicer en arrière-plan (CLI, sans fenêtre)
à partir des profils du dossier orca/ (imprimante.json, traitement.json, filament.json).

    python -m engine.slicer models/coffret.py '{"paroi": 2.4}' '{"couche": 0.2, "remplissage": 15}'

Les modèles peuvent définir une constante littérale IMPRESSION pour surcharger localement
une copie des profils sans modifier orca/.
"""
from __future__ import annotations

import ast
import contextlib
import copy
import glob
import html
import io
import json
import zipfile
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from engine import cache
from engine.build import RACINE, lire_config
from engine.export import exporter, nom_fichier

ORCA_DIR = RACINE / "orca"


def reglages_modele(path: Path) -> dict:
    """Constante IMPRESSION du modèle (voir en tête de fichier), {} s'il n'y en a pas."""
    for n in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(n, ast.Assign) and any(getattr(c, "id", None) == "IMPRESSION" for c in n.targets):
            return ast.literal_eval(n.value)
    return {}


def traitement_perso(options: dict) -> dict:
    proc = json.loads((ORCA_DIR / "traitement.json").read_text(encoding="utf-8"))
    o = options or {}
    if o.get("couche"):
        proc["layer_height"] = f"{float(o['couche']):g}"
    if o.get("remplissage") is not None:
        proc["sparse_infill_density"] = f"{float(o['remplissage']):g}%"
    if o.get("motif"):
        proc["sparse_infill_pattern"] = o["motif"]
    if o.get("parois"):
        proc["wall_loops"] = str(int(o["parois"]))
    sup = o.get("supports")
    if sup == "aucun":
        proc["enable_support"] = "0"
    elif sup in ("arbre", "normal"):
        proc["enable_support"] = "1"
        proc["support_type"] = "tree(auto)" if sup == "arbre" else "normal(auto)"
    bord = o.get("bordure")
    if bord:
        proc["brim_type"] = {"aucune": "no_brim", "auto": "auto_brim", "exterieure": "outer_only"}.get(bord, bord)
        if o.get("bordure_mm"):
            proc["brim_width"] = f"{float(o['bordure_mm']):g}"
    # une seule couleur : pas de tour de purge (activée par decouper() en 2 couleurs)
    proc["enable_prime_tower"] = "0"
    return proc


FILAMENTS_DEFAUT = ["#3FA7FF", "#FF8A3D"]
PURGE_DEFAUT = 200


def attribution_pieces(pieces: list[dict], options: dict) -> dict:
    """Filament (1 ou 2) de chaque pièce : choix utilisateur, sinon filament= du modèle, sinon 1."""
    choix = (options or {}).get("attribution") or {}
    res = {}
    for p in pieces:
        f = choix.get(p["nom"], p.get("filament") or 1)
        res[p["nom"]] = 2 if str(f) == "2" else 1
    return res


def ecrire_3mf_filaments(src: Path, dst: Path, attribution: dict) -> None:
    """Copie le 3MF du plateau en y ajoutant Metadata/model_settings.config (nom et extrudeur par objet)."""
    with zipfile.ZipFile(src) as zi:
        modele = zi.read("3D/3dmodel.model").decode("utf-8")
        noms = {i: html.unescape(n) for i, n in re.findall(r'<object id="(\d+)"[^>]*?partnumber="([^"]*)"', modele)}
        items = re.findall(r'<item objectid="(\d+)"', modele)
        lignes = ['<?xml version="1.0" encoding="UTF-8"?>', "<config>"]
        for i in items:
            nom = noms.get(i, f"objet {i}")
            lignes.append(f'  <object id="{i}"><metadata key="name" value="{html.escape(nom)}"/>'
                          f'<metadata key="extruder" value="{attribution.get(nom, 1)}"/></object>')
        lignes.append("</config>")
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zo:
            for n in zi.namelist():
                zo.writestr(n, modele.encode("utf-8") if n == "3D/3dmodel.model" else zi.read(n))
            zo.writestr("Metadata/model_settings.config", "\n".join(lignes))


def place_tour(pieces: list[dict], plateau, largeur: float, profondeur: float, marge: float = 6.0):
    """Coin avant-gauche (x, y) d'une zone libre pour la tour de purge, ou None."""
    lx, ly = plateau[0], plateau[1]
    boites = [p["bbox"] for p in pieces]
    def libre(x, y):
        if x < 2 or y < 2 or x + largeur > lx - 2 or y + profondeur > ly - 2:
            return False
        return all(x + largeur + marge <= b[0] or x >= b[3] + marge or y + profondeur + marge <= b[1] or y >= b[4] + marge
                   for b in boites)
    # d'abord les coins (avant droit en premier : loin de la tête au repos), puis tout le plateau
    coins = [(lx - largeur - 8, 8), (8, 8), (lx - largeur - 8, ly - profondeur - 8), (8, ly - profondeur - 8)]
    for x, y in coins:
        if libre(x, y):
            return x, y
    for y in range(8, int(ly - profondeur), 5):
        for x in range(8, int(lx - largeur), 5):
            if libre(x, y):
                return float(x), float(y)
    return None


def stats_gcode(chemin: Path) -> dict:
    donnees = chemin.read_bytes()
    # Orca écrit ses statistiques à la fin (avant ses réglages) : inutile de chercher dans 60 Mo de mouvements
    texte = donnees[:65536].decode("utf-8", "replace") + "\n" + donnees[-1048576:].decode("utf-8", "replace")
    def cherche(motif, conv=str):
        m = re.search(motif, texte, re.M)
        return conv(m.group(1).strip()) if m else None
    def liste(motif):   # « 34.32, 51.54 » => [34.32, 51.54] (une valeur par filament)
        v = cherche(motif)
        return [float(x) for x in re.findall(r"[\d.]+", v)] if v else []
    par_fil_g = liste(r"^; filament used \[g\] = (.+)$")
    par_fil_mm = liste(r"^; filament used \[mm\] = (.+)$")
    cout = liste(r"^; (?:total )?filament cost = (.+)$")      # « 1.25, 0.79 » en 2 couleurs
    outil, changements = 0, 0
    for n in re.findall(rb"^T(\d+)", donnees, re.M):
        changements += int(n) != outil
        outil = int(n)
    return {
        "temps": cherche(r"^; estimated printing time \(normal mode\) = (.+)$")
                 or cherche(r"^; model printing time: ([^;]+)"),
        "filament_g": round(sum(par_fil_g), 2) if par_fil_g else cherche(r"^; total filament used \[g\] = ([\d.]+)", float),
        "filament_m": round(sum(par_fil_mm) / 1000, 3) if par_fil_mm else None,
        "par_filament_g": par_fil_g,
        "changements": changements,
        "cout": round(sum(cout), 2) if cout else None,
        "couches": cherche(r"^; total layers count = (\d+)", int) or donnees.count(b";LAYER_CHANGE"),
        "taille_ko": round(chemin.stat().st_size / 1024),
    }


RE_X, RE_Y, RE_E = re.compile(r"X(-?[\d.]+)"), re.compile(r"Y(-?[\d.]+)"), re.compile(r"E(-?[\d.]+)")


def analyser_gcode(chemin: Path) -> dict:
    """Boîtes XY réelles [x0, x1, y0, y1] de chaque objet et de la tour de purge, d'après les extrusions du G-code
    (la tour est tout ce qui est extrudé hors objet après la 1re couche, sauf jupe et bordure)."""
    objets: dict[str, list] = {}
    tour = None
    x = y = 0.0
    objet, typ, couche = None, "", -1

    def etendre(b, x, y):
        return [x, x, y, y] if b is None else [min(b[0], x), max(b[1], x), min(b[2], y), max(b[3], y)]

    with chemin.open(encoding="utf-8", errors="replace") as f:
        for l in f:
            if l.startswith(";"):
                if l.startswith(";LAYER_CHANGE"):
                    couche += 1
                elif l.startswith(";TYPE:"):
                    typ = l[6:].strip()
                elif l.startswith("; printing object "):
                    objet = re.sub(r" id:\d+ copy \d+$", "", l[18:].strip())
                elif l.startswith("; stop printing object"):
                    objet = None
                continue
            if not l.startswith(("G0", "G1", "G2", "G3")):
                continue
            mx, my, me = RE_X.search(l), RE_Y.search(l), RE_E.search(l)
            if mx:
                x = float(mx.group(1))
            if my:
                y = float(my.group(1))
            if couche < 0 or not (me and float(me.group(1)) > 0 and (mx or my)):
                continue
            if objet:
                objets[objet] = etendre(objets.get(objet), x, y)
            elif typ not in ("Skirt", "Brim"):
                tour = etendre(tour, x, y)
    return {"objets": objets, "tour": tour}


def ecart(a: list, b: list) -> float:
    """Distance entre deux boîtes [x0, x1, y0, y1] (négative si elles se chevauchent)."""
    return max(b[0] - a[1], a[0] - b[1], b[2] - a[3], a[2] - b[3])


def corriger_debut_fin(chemin: Path, plateau, objets: dict | None = None) -> list[str]:
    """Mono Dual (2 filaments, 1 buse) : Orca suppose que le filament du 1er objet est déjà dans la buse,
    mais le démarrage purge le filament 1 (T0) et rien n'est déchargé à la fin. On rend le G-code cohérent :
    - si l'impression commence par T1 : vrai changement (retrait de T0, T1, chargement, purge à côté de celle du démarrage) ;
    - si elle finit sur T1 : la tête va au coin avant gauche et remet le filament 1 (T0), comme après une impression 1 couleur.
    Retrait / chargement : mêmes valeurs que les changements d'Orca dans ce G-code."""
    texte = chemin.read_text(encoding="utf-8", errors="replace")
    L = texte.split("\n")
    notes = []
    m = re.search(r"^G1 E-([\d.]+) F(\d+)[ \t]*\n; filament end gcode", texte, re.M)
    retrait, f_retrait = (m.group(1), m.group(2)) if m else ("70", "1800")
    m = re.search(rf"^G1 E{re.escape(retrait)} F(\d+)[ \t]*$", texte, re.M)
    f_charge = m.group(1) if m else "1500"
    if objets is None:
        objets = analyser_gcode(chemin)["objets"]

    # ---- début
    i_couche = next((i for i, l in enumerate(L) if l.startswith(";LAYER_CHANGE")), len(L))
    i_t = next((i for i, l in enumerate(L[:i_couche]) if re.match(r"^T\d+\s*$", l)), None)
    if i_t is not None and L[i_t].strip() != "T0":
        outil = L[i_t].strip()
        xa, xb = plateau[0] / 2 - 20, plateau[0] / 2 + 20
        bloc = ["; STRATA : le démarrage a purgé le filament 1 (T0) => vrai changement de filament",
                "M83", f"G1 E-{retrait} F{f_retrait}", outil, f"G1 E{retrait} F{f_charge}"]
        zone = [xa - 2, xb + 2, 2, 6]
        if all(ecart(zone, b) > 2 for b in objets.values()):
            bloc += ["; purge du nouveau filament, à côté de la ligne de purge du démarrage",
                     f"G1 X{xa:g} Y3 Z0.3 F5000", f"G1 X{xb:g} Y3 E24 F750",
                     f"G1 X{xa:g} Y4 F5000", f"G1 X{xb:g} Y4 E24 F750", "G1 E-5 F1800"]
        else:
            notes.append("Pas de place pour purger le 2e filament au démarrage : la 1re couche peut mal démarrer.")
        bloc += ["G1 Z1.0 F3000", "; STRATA : fin du changement"]
        L[i_t:i_t + 1] = bloc

    # ---- fin
    outils = [l.strip() for l in L if re.match(r"^T\d+\s*$", l)]
    if outils and outils[-1] != "T0":
        m = re.search(r"^; machine_end_gcode = (.*)$", texte, re.M)
        premiere = m.group(1).split("\\n")[0].strip() if m else ""
        i_fin = max((i for i, l in enumerate(L) if premiere and l.strip() == premiere), default=None)
        if i_fin is None:
            notes.append("Fin d'impression sur le filament 2 : recharge le filament 1 avant la prochaine impression.")
        else:
            L[i_fin:i_fin] = ["; STRATA : remettre le filament 1 (T0) dans la buse pour la prochaine impression",
                              "M83", "G1 E-2 F1800", "G91", "G1 Z5 F1200", "G90", "G1 X0 Y0 F6000",
                              f"G1 E-{retrait} F{f_retrait}", "T0", f"G1 E{retrait} F{f_charge}", "G1 E-2 F1800",
                              "; STRATA : fin du changement"]
    chemin.write_text("\n".join(L), encoding="utf-8")
    return notes


# Récupération sur plantage interne d'Orca (0xE06D7363) : lorsqu'une pièce a une 1re couche
# plus fine que la buse, on l'enfonce jusqu'à la première section imprimable.
CODE_PLANTAGE = 0xE06D7363
LARGEUR_BUSE = 0.4
AIRE_MIN = 0.3          # mm² imprimables (après érosion d'une demi-largeur de buse) pour qu'une couche ne soit pas vide
RE_OBJET_3MF = re.compile(r'<object\b[^>]*?\bid="(\d+)"[^>]*>.*?</object>', re.S)


def texte_code(code: int | None) -> str:
    if code is None:
        return "aucun code"
    c = code & 0xFFFFFFFF
    if c == CODE_PLANTAGE:
        return "plantage interne d'Orca (exception 0xE06D7363)"
    return f"code {code}"


def _lire_3mf(chemin: Path) -> tuple[dict, str]:
    with zipfile.ZipFile(chemin) as z:
        fichiers = {n: z.read(n) for n in z.namelist()}
    return fichiers, fichiers["3D/3dmodel.model"].decode("utf-8")


def _ecrire_3mf(chemin: Path, fichiers: dict, modele: str) -> None:
    fichiers = dict(fichiers)
    fichiers["3D/3dmodel.model"] = modele.encode("utf-8")
    tmp = chemin.with_name(chemin.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in fichiers.items():
            z.writestr(n, d)
    os.replace(tmp, chemin)


def _objets_3mf(modele: str) -> list[dict]:
    """Objets du 3MF : id, nom, position du texte, sommets et triangles (numpy)."""
    import numpy as np
    out = []
    for m in RE_OBJET_3MF.finditer(modele):
        txt = m.group(0)
        nom = re.search(r'\bpartnumber="([^"]*)"', txt)
        v = re.findall(r'<vertex\s+x="([^"]+)"\s+y="([^"]+)"\s+z="([^"]+)"', txt)
        t = re.findall(r'<triangle\s+v1="(\d+)"\s+v2="(\d+)"\s+v3="(\d+)"', txt)
        if not v or not t:
            continue
        out.append({"id": m.group(1), "nom": html.unescape(nom.group(1)) if nom else f"objet {m.group(1)}",
                    "debut": m.start(), "fin": m.end(), "texte": txt,
                    "V": np.array(v, dtype=float), "T": np.array(t, dtype=np.int64)})
    return out


def _manifold(V, T):
    """Solide manifold3d du maillage (morceaux réunis), ou None. Renvoie aussi le nombre de morceaux rejetés."""
    import numpy as np
    import manifold3d as mf

    def essai(v, t):
        m = mf.Manifold(mf.Mesh(vert_properties=np.asarray(v, np.float32), tri_verts=np.asarray(t, np.uint32)))
        return m if m.status() == mf.Error.NoError and not m.is_empty() else None

    m = essai(V, T)
    if m is not None:
        return m, 0
    import trimesh
    morceaux = trimesh.Trimesh(V, T, process=True).split(only_watertight=False)
    bons = [x for x in (essai(c.vertices, c.faces) for c in morceaux) if x is not None]
    if not bons:
        return None, len(morceaux)
    return mf.Manifold.batch_boolean(bons, mf.OpType.Add), len(morceaux) - len(bons)


def _imprimable(m, z: float) -> float:
    """Aire (mm²) de la tranche à la hauteur z qui reste après érosion d'une demi-largeur de buse."""
    import manifold3d as mf
    return m.slice(z).offset(-LARGEUR_BUSE * 0.45, mf.JoinType.Miter).area()


def reparer_premieres_couches(chemin: Path, couche1: float) -> tuple[list[str], list[str]]:
    """Enfonce dans le plateau les pièces dont la 1re couche serait vide. Réécrit le 3MF.
    Renvoie (corrections faites, pièces impossibles à imprimer)."""
    fichiers, modele = _lire_3mf(chemin)
    corrections, impossibles, remplacements = [], [], []
    for o in _objets_3mf(modele):
        V, T = o["V"], o["T"]
        z0, z1 = float(V[:, 2].min()), float(V[:, 2].max())
        m, rejetes = _manifold(V, T)
        if m is None or rejetes:
            continue                     # maillage trop abîmé pour être recoupé proprement : on n'y touche pas
        if _imprimable(m, z0 + couche1 / 2) >= AIRE_MIN:
            continue
        zc = None
        z = z0 + couche1 / 2 + 0.05
        while z < min(z1, z0 + 15):
            if _imprimable(m, z) >= AIRE_MIN:
                zc = z
                break
            z += 0.05
        if zc is None:
            impossibles.append(o["nom"])
            continue
        enfonce = round(zc - (z0 + couche1 / 2) + 0.05, 2)       # + une marge d'un pas
        coupe = m.trim_by_plane([0.0, 0.0, 1.0], z0 + enfonce).translate([0.0, 0.0, -enfonce])
        me = coupe.to_mesh()
        v, t = me.vert_properties[:, :3], me.tri_verts
        if not len(t):
            impossibles.append(o["nom"])
            continue
        maillage = ("<mesh><vertices>" + "".join(f'<vertex x="{a:.5f}" y="{b:.5f}" z="{c:.5f}"/>' for a, b, c in v)
                    + "</vertices><triangles>" + "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in t)
                    + "</triangles></mesh>")
        nouveau = re.sub(r"<mesh>.*</mesh>", lambda _m: maillage, o["texte"], count=1, flags=re.S)
        remplacements.append((o["debut"], o["fin"], nouveau))
        corrections.append(f"« {o['nom']} » : le bas était trop fin pour la buse (1re couche vide), "
                           f"pièce enfoncée de {enfonce:.2f} mm dans le plateau")
    for debut, fin, nouveau in sorted(remplacements, reverse=True):
        modele = modele[:debut] + nouveau + modele[fin:]
    if remplacements:
        _ecrire_3mf(chemin, fichiers, modele)
    return corrections, impossibles


def pieces_qui_plantent(chemin: Path, lancer) -> list[str]:
    """Découpe chaque pièce du plateau seule (en parallèle) : noms de celles qui font planter Orca.
    lancer(entree_3mf, dossier) -> True si un G-code a été produit."""
    fichiers, modele = _lire_3mf(chemin)
    objets = _objets_3mf(modele)
    if len(objets) < 2:
        return [o["nom"] for o in objets]
    build = re.search(r"<build\b[^>]*>.*?</build>", modele, re.S)
    if not build:
        return []

    def seul(o):
        d = chemin.parent / f"_seul_{o['id']}"
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir()
        items = re.findall(r'<item\b[^>]*\bobjectid="(\d+)"[^>]*/>', build.group(0))
        if o["id"] not in items:
            return None
        b = re.sub(r'<item\b[^>]*\bobjectid="(\d+)"[^>]*/>',
                   lambda m: m.group(0) if m.group(1) == o["id"] else "", build.group(0))
        entree = d / "seul.3mf"
        _ecrire_3mf(entree, fichiers, modele[:build.start()] + b + modele[build.end():])
        ok = lancer(entree, d)
        shutil.rmtree(d, ignore_errors=True)
        return None if ok else o["nom"]

    with ThreadPoolExecutor(max_workers=min(len(objets), 4)) as ex:
        return [n for n in ex.map(seul, objets) if n]


def annoncer(etape: str, **infos):
    """Étape en cours, sur stderr (le serveur la relaie à l'interface : squelette et progression du mode Impression).
    stdout reste réservé au résultat JSON final."""
    try:
        print("@etape " + json.dumps({"etape": etape, **infos}, ensure_ascii=False), file=sys.stderr, flush=True)
    except Exception:
        pass


def decouper(path: Path, valeurs: dict, options: dict) -> dict:
    """Découpe tous les plateaux (en parallèle) et renvoie le résultat du plateau demandé (option « plateau »)."""
    t0 = time.time()
    options = dict(options or {})
    nom = path.stem
    cle_exp = cache.cle_export(path, valeurs)
    exp = cache.lire_export(nom, cle_exp)
    export_cache = exp is not None
    annoncer("export", cache=export_cache)
    if exp is None:
        with contextlib.redirect_stdout(io.StringIO()):
            exp = exporter(path, valeurs, maillages=True, complet=False)
        cache.ecrire_export(nom, cle_exp, exp)
    duree_export = round(time.time() - t0, 1)
    plateaux = exp.get("plateaux") or []
    resume = [{"numero": pl["numero"], "pieces": pl["pieces"]} for pl in plateaux]
    if not plateaux:
        return {"ok": False, "erreur": "Aucune pièce imprimable dans ce modèle.", "options": options, "plateaux": []}
    nb = len(plateaux)
    annoncer("orca", plateaux=nb, duree_export_s=duree_export,
             pieces=[{"nom": pp["nom"], "bbox": pp["bbox"], "plateau": pp.get("plateau", 1)}
                     for pp in exp.get("pieces_plateau", [])])
    t1 = time.time()

    def un_plateau(n):
        r = decouper_plateau(path, exp, options, n, t1)
        annoncer("plateau_fini", numero=n, ok=bool(r.get("ok")))
        return r

    if nb == 1:
        tous = [un_plateau(1)]
    else:
        # Orca est surtout mono-tâche pour écrire le G-code : plusieurs Orca à la fois vont presque aussi vite qu'un seul
        with ThreadPoolExecutor(max_workers=min(nb, max(2, (os.cpu_count() or 4) // 3))) as ex:
            tous = list(ex.map(un_plateau, range(1, nb + 1)))
    commun = {"plateaux": resume, "export_cache": export_cache, "duree_export_s": duree_export,
              "duree_s": round(time.time() - t0, 1)}
    if nb > 1:
        commun["par_plateau"] = [{"numero": n, "ok": r["ok"], "stats": r.get("stats"), "gcode": r.get("gcode"),
                                  "gcode_id": r.get("gcode_id"), "erreur": r.get("erreur")}
                                 for n, r in enumerate(tous, start=1)]
        ok = [r["stats"] for r in tous if r.get("ok")]
        commun["total"] = {"plateaux": nb, "reussis": len(ok),
                           "filament_g": round(sum(st.get("filament_g") or 0 for st in ok), 1),
                           "temps_s": sum(secondes(st.get("temps")) for st in ok),
                           "cout": round(sum(st.get("cout") or 0 for st in ok), 2)}
        if len(ok) < nb:
            commun["erreur_kit"] = " · ".join(f"plateau {n} : {r.get('erreur')}" for n, r in enumerate(tous, start=1)
                                              if not r["ok"])
    cache.ecrire_decoupe(nom, cache.cle_decoupe(path, valeurs, options, lire_config().get("orca", "")), tous, commun)
    return cache.resultat_plateau({"plateaux": tous, "commun": commun}, options.get("plateau") or 1)


def secondes(temps: str | None) -> int:
    """« 1d 2h 3m 4s » (format d'Orca) => secondes."""
    if not temps:
        return 0
    k = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    return sum(int(v) * k[u] for v, u in re.findall(r"(\d+)\s*([dhms])", temps))


def decouper_plateau(path: Path, exp: dict, options: dict, n: int, t0: float) -> dict:
    plateau_n = exp["plateaux"][n - 1]
    nb = len(exp["plateaux"])
    res = {"ok": False, "pieces_plateau": [pp for pp in exp.get("pieces_plateau", []) if pp.get("plateau", 1) == n],
           "plateau_3mf": plateau_n["fichier"], "plateau_num": n, "options": options, "profils": {}}

    config = lire_config()
    orca = config.get("orca", r"C:\Program Files\OrcaSlicer\orca-slicer.exe")
    if not Path(orca).exists():
        res["erreur"] = f"Orca Slicer introuvable : {orca} (régler \"orca\" dans config.json)"
        return res

    travail = RACINE / "exports" / path.stem / ("_orca" if n == 1 else f"_orca{n}")
    shutil.rmtree(travail, ignore_errors=True)
    travail.mkdir(parents=True)
    proc = traitement_perso(options)
    machine, filament = ORCA_DIR / "imprimante.json", ORCA_DIR / "filament.json"
    perso = reglages_modele(path)
    proc.update(perso.get("traitement") or {})
    if perso.get("parois_min"):
        proc["wall_loops"] = str(max(int(proc.get("wall_loops") or 2), int(perso["parois_min"])))
    plateau = config.get("plateau", [230, 230, 240])
    m_data = {**json.loads(machine.read_text(encoding="utf-8")), **(perso.get("imprimante") or {})}
    m_data["printable_area"] = ["0x0", f"{int(plateau[0])}x0", f"{int(plateau[0])}x{int(plateau[1])}", f"0x{int(plateau[1])}"]
    m_data["printable_height"] = str(int(plateau[2]))
    if config.get("imprimante"):
        m_data["name"] = config["imprimante"]
    if config.get("buse"):
        m_data["nozzle_diameter"] = [str(config["buse"])]
    machine = travail / "imprimante.json"
    machine.write_text(json.dumps(m_data, ensure_ascii=False, indent=1), encoding="utf-8")

    # ---- couleurs : 1 filament, ou 2 filaments dans la même buse avec tour de purge
    pieces = res["pieces_plateau"]
    couleurs_fil = [(c or d).upper() for c, d in zip(list(options.get("filaments") or []) + [None, None], FILAMENTS_DEFAUT)]
    attribution = attribution_pieces(pieces, options)
    deux = int(options.get("couleurs") or 1) == 2
    if deux and len(set(attribution.values())) < 2:
        deux = False
        res["note"] = "2 couleurs demandées, mais toutes les pièces utilisent le même filament : découpé en 1 couleur."
    if not deux:
        attribution = {nom: 1 for nom in attribution}
    res.update({"couleurs": 2 if deux else 1, "filaments": couleurs_fil, "attribution": attribution})

    base_fil = {**json.loads(filament.read_text(encoding="utf-8")), **(perso.get("filament") or {})}
    fichiers_fil = []
    for i, coul in enumerate(couleurs_fil[: 2 if deux else 1], start=1):
        f = copy.deepcopy(base_fil)
        f["filament_colour"] = [coul]
        if deux:
            f["name"] = f"{base_fil['name']} · filament {i}"
            f["filament_settings_id"] = [f["name"]]
        chemin_f = travail / f"filament{i}.json"
        chemin_f.write_text(json.dumps(f, ensure_ascii=False, indent=1), encoding="utf-8")
        fichiers_fil.append(str(chemin_f))

    purge = float(options.get("purge") or PURGE_DEFAUT)
    couche = float(proc.get("layer_height") or 0.2)

    def positions_tour():
        """Positions (x, y, côté) à essayer pour la tour de purge, dans l'ordre. Orca plante si la tour sort du plateau
        ou chevauche une pièce, et on ne connaît sa taille qu'après coup. Tour « type2 » : à peu près carrée, mesurée
        avec Orca 2.5.3 (couche 0.2) à 43 mm de côté pour 200 mm³, 50 pour 300, 57 pour 400, 63 pour 500
        => côté² ≈ purge × 1.4 / couche + 450 ; mais jusqu'à 57 mm pour 200 mm³ selon les pièces => 2e essai en double.
        Avec « disposer », Orca déplace les pièces après coup : on essaie aussi les quatre coins."""
        vus = set()
        for facteur in (1, 2):
            cote = min(150.0, (facteur * purge * 1.4 / couche + 450) ** 0.5 + 4)
            essais = [place_tour(pieces, plateau, cote, cote)]
            if options.get("disposer"):
                essais += [(plateau[0] - cote - 8, 8), (8, 8), (plateau[0] - cote - 8, plateau[1] - cote - 8), (8, plateau[1] - cote - 8)]
            for e in essais:
                if e is not None and (round(e[0]), round(e[1]), round(cote)) not in vus:
                    vus.add((round(e[0]), round(e[1]), round(cote)))
                    yield e[0], e[1], cote
        if not vus:
            cote = min(150.0, (purge * 1.4 / couche + 450) ** 0.5 + 4)
            res["erreur"] = ("Pas de place pour la tour de purge (≈ %d × %d mm) sur le plateau : "
                             "réduis les pièces, la purge, ou imprime en 1 couleur." % (cote, cote))

    def placer_tour(x: float, y: float, cote: float):
        # wipe_tower_x/y = coin de la tour sans sa bordure (3 mm) : décalé pour que la bordure reste dans la zone libre
        x, y = x + 3.5, y + 3.5
        proc.update({"enable_prime_tower": "1", "wipe_tower_x": [f"{x:g}"], "wipe_tower_y": [f"{y:g}"],
                     "flush_volumes_matrix": ["0", f"{purge:g}", f"{purge:g}", "0"], "flush_multiplier": "1"})
        res["tour_purge"] = {"x": x, "y": y, "largeur": round(cote, 1), "profondeur": round(cote, 1)}

    entree = str(travail / "plateau_noms.3mf")
    ecrire_3mf_filaments(Path(plateau_n["fichier"]), Path(entree), attribution)

    res["profils"] = {"imprimante": json.loads(machine.read_text(encoding="utf-8"))["name"],
                      "traitement": proc["name"], "filament": base_fil["name"]}

    def orca_brut(fichier: Path | str, sortie: Path) -> tuple[str | None, int | None, str]:
        """Lance Orca sur un 3MF ; renvoie (G-code ou None, code de retour, message d'erreur d'Orca)."""
        for g in glob.glob(str(sortie / "*.gcode")):
            os.remove(g)
        (sortie / "result.json").unlink(missing_ok=True)
        proc_json = travail / "traitement.json"
        proc_json.write_text(json.dumps(proc, ensure_ascii=False, indent=1), encoding="utf-8")
        cmd = [orca,
               "--load-settings", f"{machine};{proc_json}",
               "--load-filaments", ";".join(fichiers_fil),
               "--arrange", "1" if options.get("disposer") else "0",
               "--orient", "1" if options.get("orienter") else "0",
               "--slice", "0",
               "--outputdir", str(sortie),
               str(fichier)]
        if sortie == travail:
            res["commande"] = " ".join(f'"{c}"' if " " in c else c for c in cmd)
        try:
            p = subprocess.run(cmd, cwd=str(Path(orca).parent), capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=600,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            return None, None, "Orca n'a pas fini en 10 minutes."
        if sortie == travail:
            res["journal"] = (p.stdout + "\n" + p.stderr)[-3000:]
        try:
            r_orca = json.loads((sortie / "result.json").read_text(encoding="utf-8"))
            if sortie == travail:
                res["resultat_orca"] = r_orca
        except Exception:
            r_orca = {}
        gcodes = sorted(glob.glob(str(sortie / "*.gcode")), key=os.path.getmtime)
        if gcodes:
            return gcodes[-1], p.returncode, ""
        return None, p.returncode, r_orca.get("error_string") or ""

    reparation = {"faite": False}

    def lancer_orca() -> str | None:
        """Découpe avec `proc` ; renvoie le chemin du G-code produit, ou None (res["erreur"] rempli).
        Si Orca plante, une fois par plateau : pièces à la 1re couche vide enfoncées dans le plateau, puis nouvel essai ;
        si ça plante encore, chaque pièce est découpée seule pour nommer la coupable dans le message."""
        gcode, code, msg = orca_brut(entree, travail)
        if gcode:
            return gcode
        if code is None or msg or reparation["faite"]:
            res["erreur"] = msg or f"Orca a échoué ({texte_code(code)})."
            return None
        reparation["faite"] = True
        try:
            corrections, impossibles = reparer_premieres_couches(Path(entree), float(proc.get("initial_layer_print_height") or 0.2))
        except Exception as e:           # l'analyse est un bonus : ne jamais masquer l'erreur d'Orca
            corrections, impossibles = [], []
            res.setdefault("diagnostic", f"analyse impossible : {e}")
        if corrections:
            res["corrections"] = corrections
            gcode, code, msg = orca_brut(entree, travail)
            if gcode:
                return gcode
        if deux:
            # 2 couleurs : un plantage vient le plus souvent de la tour de purge, que l'appelant replace ailleurs
            res["erreur"] = msg or f"Orca a échoué ({texte_code(code)})."
            return None
        if not corrections:
            gcode, code, msg = orca_brut(entree, travail)       # un plantage passager (rare) : un 2e essai
            if gcode:
                res["corrections"] = ["Orca avait planté une fois : 2e essai réussi"]
                return gcode
        coupables = pieces_qui_plantent(Path(entree), lambda f, d: orca_brut(f, d)[0] is not None)
        cause = f"Orca a planté ({texte_code(code)})"
        if impossibles:
            res["erreur"] = (f"{cause} : {', '.join('« ' + n + ' »' for n in impossibles)} n'a aucune couche assez épaisse "
                             f"pour une buse de {LARGEUR_BUSE} mm (pièce trop fine). Épaissis-la ou retire-la du plateau.")
        elif coupables:
            res["erreur"] = (f"{cause} sur {', '.join('« ' + n + ' »' for n in coupables)} (les autres pièces passent). "
                             "Correction automatique sans effet : ouvre ce plateau dans Orca (bouton Orca) pour voir son message, "
                             "ou simplifie/répare cette pièce.")
        else:
            res["erreur"] = (f"{cause}. Chaque pièce se découpe seule, mais pas le plateau entier : "
                             "essaie « Disposer automatiquement » ou un réglage différent.")
        if corrections:
            res["erreur"] += " (Déjà tenté : " + " ; ".join(corrections) + ".)"
        return None

    gcode = None
    if deux:
        for x, y, cote in positions_tour():
            placer_tour(x, y, cote)
            gcode = lancer_orca()
            if gcode:
                res.pop("erreur", None)
                break
        if not gcode:
            if "Pas de place" not in res.get("erreur", ""):
                res["erreur"] = ("Orca n'a pas réussi à placer la tour de purge (elle sortait du plateau ou touchait une pièce). "
                                 "Réduis la purge, rapproche les pièces, ou imprime en 1 couleur. Détail : " + res.get("erreur", ""))
            return res
    else:
        gcode = lancer_orca()
        if not gcode:
            return res
    notes = [res["note"]] if res.get("note") else []
    if perso.get("note"):
        notes.append(perso["note"])
    if res.get("corrections"):
        notes.append("Correction automatique (Orca plantait) : " + " ; ".join(res["corrections"]) + ".")
    if deux:
        # la taille réelle de la tour n'est connue qu'après le découpage (l'estimation peut être trop courte) :
        # si elle frôle une pièce, on la replace avec sa vraie taille et on redécoupe une fois
        a = analyser_gcode(Path(gcode))
        if a["tour"] and any(ecart(a["tour"], b) < 3 for b in a["objets"].values()):
            t = a["tour"]
            dx, dy = t[0] - float(proc["wipe_tower_x"][0]), t[2] - float(proc["wipe_tower_y"][0])
            boites = [{"bbox": [b[0], b[2], 0, b[1], b[3], 0]} for b in a["objets"].values()]
            place = place_tour(boites, plateau, t[1] - t[0], t[3] - t[2])
            garde = travail / "precedent.gcode.bak"
            shutil.copyfile(gcode, garde)
            nouveau = None
            if place is not None:
                proc.update({"wipe_tower_x": [f"{place[0] - dx:g}"], "wipe_tower_y": [f"{place[1] - dy:g}"]})
                nouveau = lancer_orca()
            if nouveau:
                gcode = nouveau
                a = analyser_gcode(Path(gcode))
                notes.append("Tour de purge déplacée : elle touchait presque une pièce.")
            else:   # on garde le découpage précédent, valide mais serré
                gcode = str(travail / "precedent.gcode")
                shutil.copyfile(garde, gcode)
                res.pop("erreur", None)
                notes.append("La tour de purge est à moins de 3 mm d'une pièce (pas d'autre place) : surveille le début de l'impression.")
        if a["tour"]:
            t = a["tour"]
            res["tour_purge"] = {"x": round(t[0], 1), "y": round(t[2], 1), "largeur": round(t[1] - t[0], 1),
                                 "profondeur": round(t[3] - t[2], 1)}
            if any(ecart(t, b) < 1 for b in a["objets"].values()):
                notes.append("Attention : la tour de purge est collée à une pièce.")
        notes += corriger_debut_fin(Path(gcode), plateau, a["objets"])
    if notes:
        res["note"] = " ".join(notes)
    # position réelle de chaque pièce dans le G-code [x0, x1, y0, y1] (l'aperçu y recale les pièces 3D).
    # Sans « disposer » ni « orienter », Orca garde les positions du 3MF (vérifié : < 0,3 mm) : pas besoin de relire
    # tout le G-code (2 à 3 s pour une grosse maquette).
    if deux:
        objets = a["objets"]
    elif options.get("disposer") or options.get("orienter"):
        objets = analyser_gcode(Path(gcode))["objets"]
    else:
        objets = {}
    res["objets_gcode"] = {k: [round(v, 2) for v in b] for k, b in objets.items()}

    final = RACINE / "exports" / path.stem / f"{nom_fichier(path.stem)}{'' if nb == 1 else f'_plateau{n}'}.gcode"
    os.replace(gcode, final)          # déplacé, pas copié : 60 Mo de moins à écrire
    st = final.stat()
    res.update({"ok": True, "gcode": str(final), "stats": stats_gcode(final), "duree_s": round(time.time() - t0, 1),
                # identifie CE G-code (l'interface garde en mémoire les aperçus déjà lus)
                "gcode_id": f"{st.st_mtime_ns:x}-{st.st_size:x}"})
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = decouper(Path(sys.argv[1]).resolve(),
                 json.loads(sys.argv[2]) if len(sys.argv) > 2 else {},
                 json.loads(sys.argv[3]) if len(sys.argv) > 3 else {})
    print(json.dumps(r, ensure_ascii=False))
