"""
Contrôle d'un modèle en ligne de commande, lisible par un humain ou par Claude Code :

    python -m engine.check models/coffret.py
    python -m engine.check models/coffret.py '{"paroi": 2.4}'

Affiche les étapes, les pièces (taille, volume, masse) et les alertes
(collisions, jeux trop faibles, pièce trop grande pour le plateau, géométrie invalide).
Code de sortie 1 s'il y a une erreur, 0 sinon.
"""
from __future__ import annotations

import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

from engine.build import executer


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    path = Path(sys.argv[1]).resolve()
    valeurs = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
    flux = io.StringIO()
    try:
        with redirect_stdout(flux):
            executer(path, valeurs)
    except Exception as e:
        import traceback
        print(f"ERREUR : {type(e).__name__}: {e}\n")
        traceback.print_exc()
        sys.exit(1)

    evts = []
    for ligne in flux.getvalue().splitlines():
        try:
            evts.append(json.loads(ligne))
        except json.JSONDecodeError:
            if ligne.strip():
                print(ligne)          # texte écrit par le modèle : on le montre tel quel
    evts = [e for e in evts if isinstance(e, dict)]
    spec = next(e for e in evts if e["event"] == "spec")
    etapes = [e for e in evts if e["event"] == "step"]
    fin = next(e for e in evts if e["event"] == "done")

    print(f"# {spec['titre']}  ({fin['duree']} s, {len(etapes)} étapes)")
    for e in etapes:
        print(f"  {e['index'] + 1:02d}. {e['label']}")
    print("\n## Pièces")
    stats = {s["nom"]: s for s in fin["stats"]["pieces"]}
    for p in etapes[-1]["pieces"] if etapes else []:
        b = p["bbox"]
        taille = f"{b[3] - b[0]:.1f} × {b[4] - b[1]:.1f} × {b[5] - b[2]:.1f} mm"
        extra = f"{stats[p['nom']]['masse_g']} g" if p["nom"] in stats else "référence (non imprimée)"
        print(f"  - {p['nom']:<24} {taille:<26} {extra}")
    print(f"  Total estimé : {fin['stats']['masse_totale_g']} g")
    print("\n## Alertes")
    if not fin["alertes"]:
        print("  aucune")
    icones = {"erreur": "✗", "attention": "!", "info": "·"}
    for a in fin["alertes"]:
        print(f"  {icones.get(a['niveau'], '·')} [{a['niveau']}] {a['texte']}")
    sys.exit(1 if any(a["niveau"] == "erreur" for a in fin["alertes"]) else 0)


if __name__ == "__main__":
    main()
