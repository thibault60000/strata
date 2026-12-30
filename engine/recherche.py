"""
Trouver un modèle déjà fait sur internet, le récupérer en un clic et en faire un modèle STRATA.

    python -m engine.recherche chercher "drake vulture"
    python -m engine.recherche recuperer printables 1626335
    python -m engine.recherche telechargements           # fichiers 3D récents du dossier Téléchargements
    python -m engine.recherche importer "C:/Users/.../Downloads/vaisseau.zip"

- Printables (Prusa) : recherche, aperçus et téléchargement directs (modèles gratuits, sans compte).
- Les autres sites (Cults3D, MyMiniFactory, Thangs, MakerWorld, Thingiverse) bloquent les programmes ou
  demandent une clé : on donne un lien de recherche tout prêt ; le fichier téléchargé à la main apparaît
  ensuite dans « Récemment téléchargés » et s'importe en un clic.

Un modèle récupéré va dans bibliotheque/<nom>/ (fichiers + fiche.json avec l'auteur, la licence, le lien)
et devient models/<nom>.py : échelle, découpe en kit pour le plateau, goupilles. Claude le modifie ensuite à la demande.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
BIBLIO = RACINE / "bibliotheque"
MODELES = RACINE / "models"
EXT_3D = (".stl", ".3mf", ".obj")
TAILLE_MAX = 400 * 1024 * 1024        # 400 Mo par modèle
AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) STRATA/1.0"
PRINTABLES_API = "https://api.printables.com/graphql/"
PRINTABLES_MEDIA = "https://media.printables.com/"

LIENS = [   # (site, adresse de recherche) : ouverts dans le navigateur
    ("Printables", "https://www.printables.com/search/models?q={q}"),
    ("Cults3D", "https://cults3d.com/fr/recherche?q={q}&only_free=true"),
    ("MyMiniFactory", "https://www.myminifactory.com/search?query={q}&price=free"),
    ("Thangs", "https://thangs.com/search/{q}?scope=all&freeModels=true"),
    ("MakerWorld", "https://makerworld.com/fr/search/models?keyword={q}"),
    ("Thingiverse", "https://www.thingiverse.com/search?q={q}&type=things"),
]
HOTES_LIENS = {"www.printables.com", "printables.com", "cults3d.com", "www.myminifactory.com", "thangs.com",
               "makerworld.com", "www.thingiverse.com"}


# ---------------------------------------------------------------- outils
def _requete(url, donnees=None, entetes=None, delai=30):
    req = urllib.request.Request(url, data=donnees, headers={"User-Agent": AGENT, **(entetes or {})})
    return urllib.request.urlopen(req, timeout=delai)


def _graphql(requete: str, variables: dict) -> dict:
    corps = json.dumps({"query": requete, "variables": variables}).encode()
    with _requete(PRINTABLES_API, corps, {"Content-Type": "application/json"}) as r:
        d = json.loads(r.read().decode("utf-8"))
    if d.get("errors"):
        raise RuntimeError("Printables : " + "; ".join(e.get("message", "?") for e in d["errors"]))
    return d["data"]


def nom_court(texte: str, maxi: int = 40) -> str:
    s = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:maxi].strip("_")
    return s or "modele"


def _libre(base: str) -> str:
    """Nom de modèle pas encore pris (models/<nom>.py et bibliotheque/<nom>)."""
    nom, i = base, 2
    while (MODELES / f"{nom}.py").exists() or (BIBLIO / nom).exists():
        nom, i = f"{base}_{i}", i + 1
    return nom


def _a_garder(noms: list[str]) -> set[str]:
    """Fichiers 3D à télécharger : STL / 3MF / OBJ, et quand un même nom existe en STL et en 3MF, le STL seul."""
    garde = [n for n in noms if Path(n).suffix.lower() in EXT_3D]
    stl = {Path(n).stem.lower() for n in garde if n.lower().endswith(".stl")}
    return {n for n in garde if not (n.lower().endswith(".3mf") and Path(n).stem.lower() in stl)}


# ---------------------------------------------------------------- recherche
_CHERCHER = """query($q: String!, $n: Int!) { searchPrints2(query: $q, limit: $n) { totalCount items {
  id name slug price premium nsfw likesCount downloadCount datePublished
  image { filePath } user { publicUsername } license { name } stls { name fileSize } } } }"""


def chercher(texte: str, limite: int = 36, prix_max: float = 5.0) -> dict:
    """Modèles qui correspondent à `texte`. Gratuits (ou ≤ prix_max €) seulement."""
    texte = texte.strip()
    res, erreurs = [], []
    try:
        d = _graphql(_CHERCHER, {"q": texte, "n": int(limite)})["searchPrints2"]
        for it in d["items"]:
            if it.get("nsfw"):
                continue
            prix = float(it["price"]) if it.get("price") else 0.0
            if prix > prix_max or it.get("premium"):
                continue
            fichiers = [f for f in it.get("stls") or [] if f["name"] in _a_garder([x["name"] for x in it["stls"]])]
            if not fichiers:
                continue
            res.append({
                "source": "printables", "id": it["id"], "titre": it["name"],
                "auteur": (it.get("user") or {}).get("publicUsername") or "",
                "image": PRINTABLES_MEDIA + it["image"]["filePath"] if it.get("image") else None,
                "lien": f"https://www.printables.com/model/{it['id']}-{it['slug']}",
                "prix": prix, "licence": (it.get("license") or {}).get("name") or "",
                "aime": it.get("likesCount") or 0, "telechargements": it.get("downloadCount") or 0,
                "fichiers": len(fichiers), "taille": sum(f.get("fileSize") or 0 for f in fichiers),
                "date": (it.get("datePublished") or "")[:10],
                "direct": True,        # récupérable en un clic
            })
    except Exception as e:     # réseau coupé, API changée…
        erreurs.append(f"Printables : {e}")
    q = urllib.parse.quote(texte)
    return {"texte": texte, "resultats": res, "erreurs": erreurs,
            "liens": [{"site": s, "url": u.replace("{q}", q)} for s, u in LIENS]}


# ---------------------------------------------------------------- récupération
_DETAIL = """query($id: ID!) { print(id: $id) { id name slug summary user { publicUsername } license { name }
  image { filePath } stls { id name fileSize } } }"""
_LIEN = """mutation($id: ID!, $p: ID!) { getDownloadLink(id: $id, printId: $p, fileType: stl, source: model_detail) {
  ok errors { messages } output { link } } }"""


def _telecharger(url: str, dest: Path, progres=None):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with _requete(url, delai=120) as r, open(dest, "wb") as f:
        while bloc := r.read(1 << 20):
            f.write(bloc)
            if progres:
                progres(len(bloc))


def recuperer(source: str, ident: str, progres=None) -> dict:
    """Télécharge un modèle trouvé par chercher() et crée models/<nom>.py. progres(message) : avancement."""
    if source != "printables":
        raise ValueError(f"Source inconnue : {source}")
    dire = progres or (lambda *_: None)
    p = _graphql(_DETAIL, {"id": str(ident)})["print"]
    if not p:
        raise ValueError("Modèle introuvable sur Printables")
    garder = _a_garder([f["name"] for f in p["stls"]])
    fichiers = [f for f in p["stls"] if f["name"] in garder]
    total = sum(f.get("fileSize") or 0 for f in fichiers)
    if not fichiers:
        raise ValueError("Ce modèle n'a pas de fichier STL / 3MF / OBJ")
    if total > TAILLE_MAX:
        raise ValueError(f"Trop gros ({total / 1e6:.0f} Mo) : à télécharger à la main depuis le site")
    nom = _libre(nom_court(p["name"]))
    dossier = BIBLIO / nom
    try:
        for i, f in enumerate(fichiers, 1):
            lien = _graphql(_LIEN, {"id": f["id"], "p": p["id"]})["getDownloadLink"]
            if not lien.get("ok"):
                raise RuntimeError(f"{f['name']} : téléchargement refusé "
                                   f"({'; '.join(m for e in lien.get('errors') or [] for m in e['messages'])})")
            dire(f"Téléchargement {i}/{len(fichiers)} : {f['name']}")
            _telecharger(lien["output"]["link"], dossier / Path(f["name"]).name)
        if p.get("image"):
            try:
                _telecharger(PRINTABLES_MEDIA + p["image"]["filePath"], dossier / "apercu.jpg")
            except Exception:
                pass
    except Exception:
        shutil.rmtree(dossier, ignore_errors=True)
        raise
    fiche = {"titre": p["name"], "source": "Printables", "auteur": (p.get("user") or {}).get("publicUsername") or "",
             "licence": (p.get("license") or {}).get("name") or "",
             "lien": f"https://www.printables.com/model/{p['id']}-{p['slug']}", "recupere": time.strftime("%Y-%m-%d")}
    return _creer_modele(nom, dossier, fiche)


# ---------------------------------------------------------------- fichiers téléchargés à la main
def dossier_telechargements() -> Path:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders") as k:
            return Path(winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")[0])
    except Exception:
        return Path.home() / "Downloads"


def _contient_3d(p: Path) -> int:
    """Nombre de fichiers 3D dans un fichier / ZIP / dossier."""
    try:
        if p.is_dir():
            return sum(1 for f in p.rglob("*") if f.suffix.lower() in EXT_3D)
        if p.suffix.lower() == ".zip":
            with zipfile.ZipFile(p) as z:
                return sum(1 for n in z.namelist() if Path(n).suffix.lower() in EXT_3D)
        return 1 if p.suffix.lower() in EXT_3D else 0
    except Exception:
        return 0


def telechargements(jours: float = 14, maxi: int = 12) -> list[dict]:
    """Fichiers 3D (STL, 3MF, OBJ, ZIP, dossiers) arrivés récemment dans Téléchargements."""
    d = dossier_telechargements()
    limite = time.time() - jours * 86400
    out = []
    try:
        candidats = sorted(d.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)
    except Exception:
        return []
    for p in candidats:
        try:
            t = p.stat().st_mtime
        except OSError:
            continue
        if t < limite or len(out) >= maxi:
            break
        if p.suffix.lower() not in EXT_3D + (".zip",) and not p.is_dir():
            continue
        n = _contient_3d(p)
        if n:
            out.append({"chemin": str(p), "nom": p.name, "fichiers": n, "date": time.strftime("%d/%m %H:%M", time.localtime(t)),
                        "taille": p.stat().st_size if p.is_file() else None})
    return out


def importer(chemin: str, titre: str | None = None) -> dict:
    """Copie un fichier / ZIP / dossier dans la bibliothèque et en fait un modèle."""
    src = Path(chemin)
    if not src.exists():
        raise FileNotFoundError(chemin)
    if not _contient_3d(src):
        raise ValueError("Aucun fichier STL / 3MF / OBJ là-dedans")
    titre = titre or re.sub(r"[-_ ]*\d{5,}$", "", src.stem if src.is_file() else src.name).replace("_", " ").strip()
    nom = _libre(nom_court(titre))
    dossier = BIBLIO / nom
    dossier.mkdir(parents=True)
    if src.is_dir():
        for f in src.rglob("*"):
            if f.suffix.lower() in EXT_3D or f.name.lower() in ("apercu.jpg",):
                shutil.copy2(f, dossier / f.name)
    elif src.suffix.lower() == ".zip":
        with zipfile.ZipFile(src) as z:
            noms = _a_garder([n for n in z.namelist() if not n.startswith("__MACOSX")])
            for n in noms:
                (dossier / Path(n).name).write_bytes(z.read(n))
    else:
        shutil.copy2(src, dossier / src.name)
    fiche = {"titre": titre, "source": "fichier", "auteur": "", "licence": "", "lien": "", "fichier": str(src),
             "recupere": time.strftime("%Y-%m-%d")}
    return _creer_modele(nom, dossier, fiche)


def importer_octets(nom_fichier: str, donnees: bytes) -> dict:
    """Fichier envoyé par l'interface (glisser-déposer) : écrit dans un dossier temporaire puis importé."""
    nom_fichier = Path(nom_fichier).name
    if Path(nom_fichier).suffix.lower() not in EXT_3D + (".zip",):
        raise ValueError("Formats acceptés : STL, 3MF, OBJ, ZIP")
    tmp = BIBLIO / "_reception"
    tmp.mkdir(parents=True, exist_ok=True)
    f = tmp / nom_fichier
    f.write_bytes(donnees)
    try:
        return importer(str(f))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- le modèle STRATA
GABARIT = '''"""
{titre} : modèle récupéré ({source}{auteur}).
{lien}Licence : {licence}
Fichiers : bibliotheque/{nom}/ (ne pas les modifier : tout se règle ici).
"""
from build123d import *  # noqa: F401,F403
from strata import param
from composants import *  # noqa: F401,F403
from maillage import importer, kit, fichiers_de, ensemble

TITRE = {titre_r}
DESCRIPTION = {description_r}
DOSSIER = "bibliotheque/{nom}"

PARAMS = {{
    "echelle": param(100, 5, 1000, 1, unite="%", label="Échelle", groupe="Modèle"),
    "decouper": param(False, label="Découper en kit pour le plateau", groupe="Kit"),
    "goupille": param(4.0, 2.5, 6.0, 0.5, label="Côté des goupilles", groupe="Kit"),
}}


def build(p, m):
    morceaux = ensemble(fichiers_de(DOSSIER))      # [(nom, Maillage)] : chaque fichier, posé sur z = 0
    m.note({note_r})
    for nom, forme in morceaux:
        for n in forme.notes:
            m.note(f"{{nom}} : {{n}}")
        m.part(nom, forme.echelle(p.echelle / 100))
    m.step("Fichiers chargés")

    tout = [m.pieces[nom].forme for nom, _ in morceaux]
    bx = [f.bounding_box() for f in tout]
    x0, x1 = min(b.min.X for b in bx), max(b.max.X for b in bx)
    y0, z1 = min(b.min.Y for b in bx), max(b.max.Z for b in bx)
    m.dim((x0, y0, 0), (x1, y0, 0), decalage=(0, -12, 0))
    m.dim((x1, y0, 0), (x1, y0, z1), decalage=(12, 0, 0))

    if p.decouper:
        n_goupilles = 0
        for nom, _ in morceaux:
            forme = m.pieces[nom].forme
            k = kit(forme, cote_goupille=p.goupille)
            if len(k["morceaux"]) == 1:
                continue
            m.remove(nom)
            for i, d in enumerate(k["morceaux"], 1):
                m.part(f"{{nom}} {{i}}", d["forme"], orientation_impression=d["orientation"])
            n_goupilles += k["goupilles"]
            for t in k["notes"]:
                m.note(t)
        if n_goupilles:
            g = grappe([goupille(p.goupille, 12) for _ in range(n_goupilles + 2)])   # 2 de rechange
            bb = g.bounding_box()
            m.part("Goupilles", Pos(x1 + 20 - bb.min.X, y0 - bb.min.Y, 0) * g, couleur="#ffd166")
        m.step("Découpé pour le plateau")
'''


def _creer_modele(nom: str, dossier: Path, fiche: dict) -> dict:
    (dossier / "fiche.json").write_text(json.dumps(fiche, ensure_ascii=False, indent=2), encoding="utf-8")
    auteur = f", par {fiche['auteur']}" if fiche.get("auteur") else ""
    note = (f"Modèle de {fiche['auteur']} ({fiche['source']}), licence : {fiche['licence']}. Usage perso, "
            "garder le nom de l'auteur si tu le partages." if fiche.get("auteur") else
            "Modèle importé depuis un fichier : vérifie sa licence avant de le partager.")
    code = GABARIT.format(
        titre=fiche["titre"], source=fiche["source"], auteur=auteur, nom=nom,
        lien=f"{fiche['lien']}\n" if fiche.get("lien") else "", licence=fiche.get("licence") or "inconnue",
        titre_r=repr(fiche["titre"][:80]),
        description_r=repr(f"Récupéré sur {fiche['source']}{auteur}." if fiche["source"] != "fichier"
                           else "Importé depuis un fichier."),
        note_r=repr(note))
    chemin = MODELES / f"{nom}.py"
    chemin.write_text(code, encoding="utf-8")
    fichiers = sorted(f.name for f in dossier.iterdir() if f.suffix.lower() in EXT_3D)
    return {"ok": True, "modele": nom, "fichier": str(chemin.relative_to(RACINE)), "dossier": str(dossier.relative_to(RACINE)),
            "fichiers": fichiers, "fiche": fiche}


# ---------------------------------------------------------------- ligne de commande
def main():
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        return
    if a[0] == "chercher":
        r = chercher(" ".join(a[1:]))
    elif a[0] == "recuperer":
        r = recuperer(a[1], a[2], progres=lambda t: print(t, file=sys.stderr))
    elif a[0] == "telechargements":
        r = telechargements()
    elif a[0] == "importer":
        r = importer(a[1], a[2] if len(a) > 2 else None)
    else:
        raise SystemExit(f"Commande inconnue : {a[0]}")
    print(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
