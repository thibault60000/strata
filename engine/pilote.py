"""
pilote.py — commande l'interface STRATA depuis le terminal (fait pour Claude Code).
Le serveur doit tourner (start.bat). Sortie en JSON, facile à lire pour un programme.

    python -m engine.pilote etat                       # ce qui est affiché : pièces, alertes, étapes, erreur
    python -m engine.pilote modele coffret             # affiche un modèle (attend la fin de construction)
    python -m engine.pilote params '{"paroi": 2.4}'    # change des paramètres (fusion avec les actuels)
    python -m engine.pilote params '{...}' --remplacer
    python -m engine.pilote defaut                     # paramètres par défaut
    python -m engine.pilote reconstruire
    python -m engine.pilote vue --vue face --eclate 0.6 --coupe y --pos 0.5 --cacher Couvercle
    python -m engine.pilote capture --vue iso --eclate 1 --nom eclate_iso   # PNG dans captures/
    python -m engine.pilote dire "J'ajoute les inserts M3"                  # message dans l'interface
    python -m engine.pilote export
    python -m engine.pilote orca                       # ouvre Orca Slicer (fenêtre) avec le plateau
    python -m engine.pilote decouper '{"couche": 0.2, "remplissage": 20, "supports": "arbre"}'
                                                       # Orca en arrière-plan : temps, filament, couches
    python -m engine.pilote impression                 # dernier résultat de découpage
    python -m engine.pilote mode impression|modele     # bascule l'interface
    python -m engine.pilote capture --mode impression --couche 40
    python -m engine.pilote chercher "drake vulture"    # modèles déjà faits sur internet (gratuits), affichés
                                                       # dans la fenêtre « Trouver un modèle » de l'interface
    python -m engine.pilote recuperer printables:1626335  # télécharge un résultat, en fait models/<nom>.py, l'affiche
    python -m engine.pilote telechargements            # fichiers 3D récents du dossier Téléchargements
    python -m engine.pilote importer "C:/Users/.../Downloads/vaisseau.zip"

Options de vue (pour `vue` et `capture`) :
    --vue iso|dessus|face|cote     --eclate 0..1        --coupe x|y|z|non   --pos 0..1   --inverse
    --cacher "A,B"   --montrer "A,B"|tout   --etape N (1 = première, -1 = dernière)
    --cotes oui|non  --aretes oui|non  --noms oui|non  --plateau oui|non  --transp 0..0.85
    --fil oui|non (fil de fer : les triangles, sans les lignes cachées ; avec --transp : tout en transparence)
    --zoom 3 (gros plan : 3 fois plus près)  --cible "x,y,z" (point visé, en mm ; avec --zoom)
    --mode modele|impression   --couche N (mode impression, -1 = dernière)  --deplacements oui|non
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent


def url(chemin: str) -> str:
    try:
        port = json.loads((RACINE / "config.json").read_text(encoding="utf-8")).get("port", 8765)
    except Exception:
        port = 8765
    return f"http://127.0.0.1:{port}{chemin}"


def appel(chemin: str, donnees: dict | None = None, methode: str | None = None, delai=180):
    corps = json.dumps(donnees or {}).encode() if donnees is not None or methode == "POST" else None
    req = urllib.request.Request(url(chemin), data=corps, method=methode or ("POST" if corps else "GET"),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=delai) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8"))
        except Exception:
            return {"ok": False, "erreur": f"HTTP {e.code}"}
    except urllib.error.URLError:
        print(json.dumps({"ok": False, "erreur": "Serveur STRATA éteint : lance start.bat (ou `python -m engine.server`)"},
                         ensure_ascii=False))
        sys.exit(2)


def oui(v):
    return None if v is None else v.lower() in ("oui", "o", "1", "true", "on", "yes")


def options_vue(a) -> dict:
    o = {}
    if a.vue: o["vue"] = a.vue
    if a.eclate is not None: o["eclate"] = a.eclate
    if a.coupe: o["coupe"] = False if a.coupe in ("non", "off", "0") else a.coupe
    if a.pos is not None: o["pos"] = a.pos
    if a.inverse: o["inverse"] = True
    if a.cacher: o["cacher"] = [x.strip() for x in a.cacher.split(",")]
    if a.montrer: o["montrer"] = "tout" if a.montrer == "tout" else [x.strip() for x in a.montrer.split(",")]
    if a.etape is not None: o["etape"] = a.etape
    if a.transp is not None: o["transp"] = a.transp
    if a.mode: o["mode"] = a.mode
    if a.couche is not None: o["couche"] = a.couche
    if a.deplacements is not None: o["deplacements"] = oui(a.deplacements)
    if a.zoom is not None: o["zoom"] = a.zoom
    if a.cible: o["cible"] = [float(x) for x in a.cible.split(",")]
    for k in ("cotes", "aretes", "noms", "plateau", "fil"):
        if getattr(a, k) is not None: o[k] = oui(getattr(a, k))
    return o


def resume_court(r: dict) -> dict:
    """Retire les champs volumineux pour garder une sortie lisible."""
    if not isinstance(r, dict):
        return r
    r = dict(r)
    if r.get("erreur") and isinstance(r["erreur"], dict) and r["erreur"].get("traceback"):
        r["erreur"]["traceback"] = r["erreur"]["traceback"][-2500:]
    r.pop("params", None) if "--complet" not in sys.argv else None
    return r


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m engine.pilote", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("commande", choices=["etat", "modele", "params", "defaut", "reconstruire", "vue",
                                         "capture", "dire", "export", "orca",
                                         "decouper", "impression", "mode",
                                         "chercher", "recuperer", "telechargements", "importer"])
    ap.add_argument("argument", nargs="?")
    ap.add_argument("--remplacer", action="store_true")
    ap.add_argument("--complet", action="store_true", help="inclure la description des paramètres")
    ap.add_argument("--nom", help="nom du fichier de capture")
    ap.add_argument("--niveau", default="info", choices=["info", "ok", "erreur"])
    ap.add_argument("--vue", choices=["iso", "dessus", "face", "cote"])
    ap.add_argument("--eclate", type=float)
    ap.add_argument("--coupe")
    ap.add_argument("--pos", type=float)
    ap.add_argument("--inverse", action="store_true")
    ap.add_argument("--cacher")
    ap.add_argument("--montrer")
    ap.add_argument("--etape", type=int)
    ap.add_argument("--transp", type=float)
    ap.add_argument("--mode", choices=["modele", "impression"])
    ap.add_argument("--couche", type=int)
    ap.add_argument("--deplacements")
    ap.add_argument("--zoom", type=float, help="gros plan : facteur (2 = deux fois plus près)")
    ap.add_argument("--cible", help="point visé \"x,y,z\" en mm (avec --zoom)")
    for k in ("cotes", "aretes", "noms", "plateau", "fil"):
        ap.add_argument(f"--{k}")
    a = ap.parse_args()

    c = a.commande
    if c == "etat":
        r = appel("/api/etat?attendre=true")
    elif c == "modele":
        r = appel("/api/modele", {"nom": a.argument})
    elif c == "params":
        r = appel("/api/valeurs", {"valeurs": json.loads(a.argument or "{}"), "remplacer": a.remplacer})
    elif c == "defaut":
        r = appel("/api/reinitialiser", methode="POST")
    elif c == "reconstruire":
        r = appel("/api/reconstruire", methode="POST")
    elif c == "vue":
        r = appel("/api/vue", options_vue(a))
    elif c == "capture":
        r = appel("/api/capture", {"vue": options_vue(a), "nom": a.nom})
    elif c == "dire":
        r = appel("/api/dire", {"texte": a.argument or "", "niveau": a.niveau})
    elif c == "export":
        r = appel("/api/export", methode="POST")
    elif c == "orca":
        r = appel("/api/orca", methode="POST")
    elif c == "decouper":
        r = appel("/api/decouper", json.loads(a.argument or "{}"), delai=900)
    elif c == "impression":
        r = appel("/api/impression")
    elif c == "mode":
        r = appel("/api/mode", {"mode": a.argument or "modele"})
    elif c == "chercher":
        r = appel("/api/recherche", {"texte": a.argument or "", "afficher": True}, delai=60)
        for x in r.get("resultats", []):
            x.pop("image", None)          # sortie plus courte (les aperçus sont dans l'interface)
    elif c == "recuperer":
        source, _, ident = (a.argument or "").partition(":")
        r = appel("/api/recuperer", {"source": source, "id": ident}, delai=900)
    elif c == "telechargements":
        r = appel("/api/telechargements")
    elif c == "importer":
        r = appel("/api/importer", {"chemin": a.argument or ""}, delai=900)
    print(json.dumps(resume_court(r), ensure_ascii=False, indent=1))
    if isinstance(r, dict) and (r.get("ok") is False or r.get("erreur")):
        sys.exit(1)


if __name__ == "__main__":
    main()
