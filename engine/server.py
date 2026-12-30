"""
Serveur local de STRATA :
- sert l'interface web (web/)
- surveille models/ et lib/ et reconstruit en direct à chaque enregistrement
- diffuse les étapes par WebSocket, gère exports, Orca Slicer et le panneau Claude Code

    python -m engine.server
"""
from __future__ import annotations

import asyncio
import base64
import time
import uuid
import json
import os
import re
import shutil
import subprocess
import sys
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from watchfiles import awatch

from engine import cache

RACINE = Path(__file__).resolve().parent.parent
MODELES = RACINE / "models"
ETAT = RACINE / ".etat.json"
ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}


CONFIG_DEFAUT = {
    "port": 8765,
    "plateau": [230, 230, 240],
    "imprimante": "Generic FDM 230",
    "modele_imprimante": "generique",
    "buse": 0.4,
    "filament": "PLA",
    "orca": r"C:\Program Files\OrcaSlicer\orca-slicer.exe",
    "jeu_min": 0.1,
    "remplissage_estime": 0.15,
    "densite": {"PLA": 1.24, "PETG": 1.27, "ABS": 1.04, "TPU": 1.21},
}


def config() -> dict:
    chemin = RACINE / "config.json"
    if not chemin.exists():
        exemple = RACINE / "config.example.json"
        if exemple.exists():
            shutil.copy2(exemple, chemin)
    try:
        return {**CONFIG_DEFAUT, **json.loads(chemin.read_text(encoding="utf-8"))}
    except Exception:
        return dict(CONFIG_DEFAUT)


def sauver_config(donnees: dict) -> dict:
    actuelle = config()
    for cle in ("imprimante", "modele_imprimante", "orca", "filament", "claude"):
        if cle in donnees and isinstance(donnees[cle], str):
            actuelle[cle] = donnees[cle].strip()
    if "plateau" in donnees and isinstance(donnees["plateau"], list) and len(donnees["plateau"]) == 3:
        actuelle["plateau"] = [max(50, min(1000, int(round(float(x))))) for x in donnees["plateau"]]
    for cle, lo, hi in (("buse", 0.1, 2.0), ("jeu_min", 0.0, 2.0), ("remplissage_estime", 0.0, 1.0)):
        if cle in donnees:
            try:
                actuelle[cle] = round(max(lo, min(hi, float(donnees[cle]))), 3)
            except (TypeError, ValueError):
                pass
    if "densite" in donnees and isinstance(donnees["densite"], dict):
        dens = dict(actuelle.get("densite") or {})
        for k, v in donnees["densite"].items():
            try:
                dens[str(k)[:20]] = round(max(0.1, min(20.0, float(v))), 3)
            except (TypeError, ValueError):
                pass
        actuelle["densite"] = dens
    chemin = RACINE / "config.json"
    tmp = chemin.with_name(chemin.name + ".tmp")
    tmp.write_text(json.dumps(actuelle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, chemin)
    return actuelle


def titres_modeles() -> dict[str, str]:
    """Lit la constante TITRE de chaque modèle (rapide, sans exécuter le fichier)."""
    import ast
    out = {}
    for p in MODELES.glob("*.py"):
        if p.name.startswith("_"):
            continue
        titre = p.stem
        try:
            for n in ast.parse(p.read_text(encoding="utf-8")).body:
                if isinstance(n, ast.Assign) and any(getattr(c, "id", None) == "TITRE" for c in n.targets):
                    v = ast.literal_eval(n.value)
                    if isinstance(v, str) and v.strip():
                        titre = v.strip()
                    break
        except Exception:
            pass
        out[p.stem] = titre
    return out


def lire_etat() -> dict:
    try:
        return json.loads(ETAT.read_text(encoding="utf-8"))
    except Exception:
        return {"modele": None, "valeurs": {}}


def ecrire_etat():
    # écrit à côté puis remplace : un arrêt brutal au milieu ne laisse jamais un .etat.json tronqué
    tmp = ETAT.with_name(ETAT.name + ".tmp")
    tmp.write_text(json.dumps(etat, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, ETAT)


def liste_modeles() -> list[str]:
    return sorted(p.stem for p in MODELES.glob("*.py") if not p.name.startswith("_"))


etat = lire_etat()
if etat.get("modele") not in liste_modeles():
    etat["modele"] = (liste_modeles() or [None])[0]

clients: set[WebSocket] = set()
derniers: list[dict] = []          # derniers messages de la construction en cours (pour un nouveau client)
tache: asyncio.Task | None = None
proc: asyncio.subprocess.Process | None = None
numero = 0                         # numéro de la dernière construction lancée
termine = 0                        # numéro de la dernière construction terminée
captures: dict[str, asyncio.Future] = {}
vue_courante: dict = {}            # derniers réglages de vue envoyés par le pilote
impression: dict = {}              # dernier résultat de découpage (mode Impression)
options_impression: dict = {"couche": 0.2, "remplissage": 15, "motif": "grid", "parois": 2,
                            "supports": "aucun", "bordure": "aucune", "orienter": False, "disposer": False,
                            "couleurs": 1, "filaments": ["#3FA7FF", "#FF8A3D"], "attribution": {}, "purge": 200}


async def diffuser(msg: dict):
    texte = json.dumps(msg, ensure_ascii=False, separators=(",", ":"))
    for ws in list(clients):
        try:
            await ws.send_text(texte)
        except Exception:
            clients.discard(ws)


# ---------------------------------------------------------------- construction
async def construire(raison: str = ""):
    global proc, numero, termine
    numero += 1
    mon_numero = numero
    try:
        await _construire(raison)
    finally:
        if numero == mon_numero:
            termine = mon_numero


async def _construire(raison: str = ""):
    global proc
    nom = etat.get("modele")
    if not nom:
        await diffuser({"event": "vide", "modeles": liste_modeles()})
        return
    chemin = MODELES / f"{nom}.py"
    valeurs = etat.get("valeurs", {}).get(nom, {})
    derniers.clear()
    # même fichier, même lib/, mêmes paramètres qu'une construction déjà faite : on la rejoue depuis .cache/
    # (« Reconstruire » force le calcul)
    try:
        cle = await asyncio.to_thread(cache.cle_modele, chemin, valeurs)
    except Exception:
        cle = None
    memoire = None
    if cle and not raison.startswith("Reconstruction demandée"):     # bouton ou `pilote reconstruire` : on recalcule
        memoire = await asyncio.to_thread(cache.lire_construction, nom, cle)
    debut = {"event": "start", "modele": nom, "raison": raison, "modeles": liste_modeles(),
             "titres": titres_modeles(), "cache": bool(memoire)}
    derniers.append(debut)
    await diffuser(debut)
    if memoire:
        for ligne in memoire:
            try:
                msg = json.loads(ligne)
            except json.JSONDecodeError:
                continue
            derniers.append(msg)
            await diffuser(msg)
        return

    proc = p = await prendre_processus()
    try:
        p.stdin.write((json.dumps({"chemin": str(chemin), "valeurs": valeurs}) + "\n").encode("utf-8"))
        await p.stdin.drain()
        p.stdin.close()
    except (BrokenPipeError, ConnectionResetError):
        pass                    # le processus est mort : son erreur est lue plus bas
    # stderr lu en parallèle : les print() d'un modèle y partent, et un tuyau plein bloquerait le modèle
    t_err = asyncio.create_task(p.stderr.read())
    a_garder: list[str] = []
    try:
        while True:
            ligne = await p.stdout.readline()
            if not ligne:
                break
            try:
                msg = json.loads(ligne)
            except json.JSONDecodeError:
                await diffuser({"event": "log", "texte": ligne.decode(errors="replace")})
                continue
            a_garder.append(ligne.decode("utf-8").strip())
            derniers.append(msg)
            await diffuser(msg)
        err = (await t_err).decode(errors="replace").strip()
        code = await p.wait()
        reussi = code == 0 and any(m.get("event") == "done" for m in derniers)             and not any(m.get("event") == "error" for m in derniers)
        if cle and reussi:
            asyncio.create_task(asyncio.to_thread(cache.ecrire_construction, nom, cle, a_garder))
        if code != 0 and not any(m.get("event") == "error" for m in derniers):
            msg = {"event": "error", "message": "Le modèle s'est arrêté", "traceback": err}
            derniers.append(msg)
            await diffuser(msg)
        elif err:
            await diffuser({"event": "log", "texte": err[-4000:]})
    except asyncio.CancelledError:
        # « p » et pas « proc » : une nouvelle construction a pu déjà remplacer la variable globale
        t_err.cancel()
        await tuer_arbre(p)
        raise


# Processus Python en réserve avec build123d préchargé pour accélérer la construction suivante.
reserve: asyncio.subprocess.Process | None = None


def version_code() -> tuple:
    """Signature du code qu'un processus de construction importe (engine/build.py, lib/*.py) : une réserve lancée
    avant une modification garderait l'ancien code, et son résultat finirait dans le cache sous la nouvelle clé."""
    fichiers = [RACINE / "engine" / "build.py", *sorted((RACINE / "lib").glob("*.py"))]
    sig = []
    for f in fichiers:
        try:
            st = f.stat()
            sig.append((f.name, st.st_mtime_ns, st.st_size))
        except OSError:
            pass
    return tuple(sig)


async def nouveau_processus() -> asyncio.subprocess.Process:
    version = version_code()            # avant le lancement : une modification pendant le démarrage le rend périmé
    p = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "engine.build", "--attente",
        cwd=str(RACINE), env=ENV, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE, limit=256 * 1024 * 1024,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    p.version_code = version            # type: ignore[attr-defined]
    return p


async def preparer_reserve():
    global reserve
    if reserve is not None and reserve.returncode is None:
        return
    p = await nouveau_processus()
    if reserve is not None and reserve.returncode is None:   # une autre tâche a été plus rapide
        await tuer_arbre(p)
        return
    reserve = p


async def prendre_processus() -> asyncio.subprocess.Process:
    global reserve
    p, reserve = reserve, None
    if p is not None and p.returncode is None and getattr(p, "version_code", None) != version_code():
        await tuer_arbre(p)             # lancée avant une modification de engine/build.py ou de lib/ : périmée
        p = None
    if p is None or p.returncode is not None:
        p = await nouveau_processus()
    asyncio.create_task(preparer_reserve())
    return p


async def jeter_reserve():
    """lib/ a changé : la réserve a importé l'ancien vide.py, on en prépare une neuve."""
    global reserve
    p, reserve = reserve, None
    if p is not None:
        await tuer_arbre(p)


def relancer(raison: str = ""):
    global tache
    if tache and not tache.done():
        tache.cancel()
    tache = asyncio.create_task(construire(raison))


async def surveiller():
    async for changements in awatch(MODELES, RACINE / "lib", debounce=250, step=50):
        chemins = [Path(c[1]) for c in changements if c[1].endswith(".py")]
        if not chemins:
            continue
        lib = any(c.parent.name == "lib" for c in chemins)
        if lib:
            await jeter_reserve()
        modele_avant = etat.get("modele")
        if modele_avant not in liste_modeles():     # modèle affiché supprimé ou renommé
            etat["modele"] = (liste_modeles() or [None])[0]
            ecrire_etat()
        await diffuser({"event": "modeles", "modeles": liste_modeles(), "titres": titres_modeles(), "modele": etat.get("modele")})
        # reconstruire seulement si le changement touche le modèle affiché (son fichier, ou lib/ qu'il utilise) :
        # écrire un autre modèle ne doit pas relancer celui qu'on regarde
        if lib or etat.get("modele") != modele_avant or any(c.stem == etat.get("modele") for c in chemins):
            relancer("Fichier modifié : " + ", ".join(sorted({c.name for c in chemins})))


# ---------------------------------------------------------------- application
@asynccontextmanager
async def cycle_de_vie(_app):
    surveillance = asyncio.create_task(surveiller())
    relancer("Démarrage")
    yield
    # fermeture : ne laisser tourner ni construction, ni Orca, ni Claude Code (et ses commandes)
    surveillance.cancel()
    if tache and not tache.done():
        tache.cancel()
    for p in (proc, proc_decoupe, claude_proc, reserve):
        if p:
            await tuer_arbre(p)


app = FastAPI(title="STRATA", lifespan=cycle_de_vie)


# ---------------------------------------------------------------- sécurité
# Le serveur n'écoute que sur 127.0.0.1, mais une page web ouverte dans un navigateur du PC peut quand même
# l'appeler : un WebSocket n'est pas protégé par CORS, un <form> peut envoyer un POST, et un nom de domaine
# piégé peut pointer vers 127.0.0.1 (« DNS rebinding »). Or ce serveur exécute les modèles Python et lance
# Claude Code. On n'accepte donc que :
#   - un en-tête Host local (127.0.0.1, localhost, ::1) : bloque le DNS rebinding ;
#   - pas d'en-tête Origin (pilote, curl : pas un navigateur) ou la même origine que le serveur (l'interface).
def hote_local(hote: str | None) -> bool:
    try:
        return urlsplit("//" + (hote or "")).hostname in ("127.0.0.1", "localhost", "::1")
    except ValueError:
        return False


def requete_autorisee(entetes) -> bool:
    hote = entetes.get("host", "")
    if not hote_local(hote):
        return False
    origine = entetes.get("origin")
    return origine is None or origine.lower() == f"http://{hote.lower()}"


@app.middleware("http")
async def garde_et_cache(request: Request, call_next):
    if not requete_autorisee(request.headers):
        return JSONResponse({"ok": False, "erreur": "Requête refusée : origine étrangère à STRATA"}, 403)
    rep = await call_next(request)
    rep.headers["Cache-Control"] = "no-cache"
    return rep


@app.websocket("/ws")
async def ws_route(ws: WebSocket):
    if not requete_autorisee(ws.headers):   # le middleware http ne voit pas les WebSocket
        await ws.close(code=1008)
        return
    await ws.accept()
    clients.add(ws)
    try:
        await ws.send_text(json.dumps({"event": "hello", "modeles": liste_modeles(), "titres": titres_modeles(),
                                       "modele": etat.get("modele"), "config": config()}, ensure_ascii=False))
        for m in list(derniers):
            await ws.send_text(json.dumps(m, ensure_ascii=False, separators=(",", ":")))
        # la discussion avec Claude Code en cours (si la fenêtre a été rechargée)
        await ws.send_text(json.dumps(etat_claude(), ensure_ascii=False))
        for m in list(claude_fil):
            await ws.send_text(json.dumps({**m, "rejeu": True}, ensure_ascii=False, separators=(",", ":")))
        while True:
            try:
                msg = json.loads(await ws.receive_text())
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue                    # message illisible : on l'ignore au lieu de couper la connexion
            if not isinstance(msg, dict):
                continue
            t = msg.get("type")
            if t == "modele" and msg.get("nom") in liste_modeles():
                etat["modele"] = msg["nom"]
                ecrire_etat()
                relancer("Modèle choisi")
            elif t == "valeurs" and etat.get("modele") and isinstance(msg.get("valeurs"), dict):
                etat.setdefault("valeurs", {})[etat["modele"]] = msg["valeurs"]
                ecrire_etat()
                relancer("Paramètres modifiés")
            elif t == "reinitialiser":
                etat.setdefault("valeurs", {}).pop(etat["modele"], None)
                ecrire_etat()
                relancer("Paramètres par défaut")
            elif t == "reconstruire":
                relancer("Reconstruction demandée")
            elif t == "claude":
                # tâche à part : ne pas bloquer cette boucle (Claude peut demander une capture à cette fenêtre)
                await demander_claude(str(msg.get("texte", "")))
            elif t == "claude_stop":
                await arreter_claude()
            elif t == "claude_nouveau":
                await nouvelle_conversation()
            elif t == "capture" and msg.get("id") in captures:
                fut = captures.pop(msg["id"])
                if not fut.done():
                    fut.set_result(msg)
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(ws)


async def lancer_export() -> dict:
    nom = etat.get("modele")
    valeurs = etat.get("valeurs", {}).get(nom, {})
    p = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "engine.export", str(MODELES / f"{nom}.py"), json.dumps(valeurs),
        cwd=str(RACINE), env=ENV, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, err = await p.communicate()
    if p.returncode != 0:
        return {"ok": False, "erreur": err.decode(errors="replace")[-3000:]}
    return {"ok": True, **json.loads(out)}


@app.get("/api/config")
async def api_config_lire():
    return {"ok": True, "config": config()}


@app.post("/api/config")
async def api_config_ecrire(req: Request):
    if not _depuis_interface(req):
        return JSONResponse({"ok": False}, 403)
    avant = config()
    nouvelle = sauver_config(await corps(req))
    await diffuser({"event": "config", "config": nouvelle})
    if nouvelle.get("plateau") != avant.get("plateau"):
        await jeter_reserve()
        relancer("Configuration du plateau modifiée")
    return {"ok": True, "config": nouvelle}


@app.post("/api/export")
async def api_export():
    return JSONResponse(await lancer_export())


@app.post("/api/orca")
async def api_orca():
    res = await lancer_export()
    if not res.get("ok") or not res.get("plateau"):
        return JSONResponse(res)
    # maquette sur plusieurs plateaux : ouvrir celui choisi dans le mode Impression
    plateaux = res.get("plateaux") or []
    choix = options_impression.get("plateau") or 1
    if len(plateaux) > 1 and str(choix).isdigit() and 1 <= int(choix) <= len(plateaux):
        res["plateau"] = plateaux[int(choix) - 1]["fichier"]
    orca = config().get("orca", r"C:\Program Files\OrcaSlicer\orca-slicer.exe")
    if not Path(orca).exists():
        return JSONResponse({**res, "ok": False, "erreur": f"Orca Slicer introuvable : {orca} (à régler dans config.json)"})
    subprocess.Popen([orca, res["plateau"]], cwd=str(Path(orca).parent))
    return JSONResponse({**res, "orca": True})


@app.post("/api/dossier")
async def api_dossier(req: Request):
    """Ouvre un dossier du projet dans l'Explorateur : exports du modèle (défaut), captures ou modèles."""
    quoi = (await corps(req)).get("quoi", "exports")
    d = {"captures": RACINE / "captures", "modeles": MODELES}.get(quoi, RACINE / "exports" / (etat.get("modele") or ""))
    d.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(d)  # type: ignore[attr-defined]
    return {"ok": True, "dossier": str(d)}


@app.post("/api/image")
async def api_image(req: Request):
    """Image de la vue envoyée par l'interface : enregistrée dans captures/ ou copiée dans le presse-papiers."""
    if not _depuis_interface(req):
        return JSONResponse({"ok": False}, 403)
    b = await corps(req)
    data = str(b.get("data", ""))
    try:
        image = base64.b64decode(data.split(",", 1)[-1], validate=True)
    except ValueError:
        return JSONResponse({"ok": False, "erreur": "Image reçue illisible"}, 400)
    if not image.startswith(b"\x89PNG"):
        return JSONResponse({"ok": False, "erreur": "Image reçue illisible"}, 400)
    if b.get("action") == "copier":
        from engine import presse_papiers
        try:
            await asyncio.to_thread(presse_papiers.ecrire_image, image)
            return {"ok": True}
        except Exception as e:
            return JSONResponse({"ok": False, "erreur": str(e)}, 500)
    dossier = RACINE / "captures"
    dossier.mkdir(exist_ok=True)
    nom = re.sub(r"[^\w\-]+", "_", str(etat.get("modele") or "vue")).strip("._")[:60] or "vue"
    chemin = dossier / f"{nom}_{time.strftime('%Y-%m-%d_%H-%M-%S')}.png"
    chemin.write_bytes(image)
    return {"ok": True, "fichier": str(chemin), "nom": chemin.name}


@app.post("/api/code")
async def api_code():
    """Ouvre le fichier du modèle affiché dans un éditeur (VS Code s'il est installé, sinon le Bloc-notes).
    Jamais os.startfile tout court : sur un .py, l'action par défaut peut être de l'exécuter."""
    chemin = MODELES / f"{etat.get('modele')}.py"
    if not chemin.exists():
        return JSONResponse({"ok": False, "erreur": "Aucun modèle affiché"}, 404)
    code = shutil.which("code")
    if code:
        subprocess.Popen([code, str(RACINE), "--goto", str(chemin)], cwd=str(RACINE), env=ENV,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return {"ok": True, "editeur": "VS Code", "fichier": str(chemin)}
    subprocess.Popen(["notepad.exe", str(chemin)])
    return {"ok": True, "editeur": "Bloc-notes", "fichier": str(chemin)}


# ---------------------------------------------------------------- trouver un modèle déjà fait (engine/recherche.py)
@app.post("/api/recherche")
async def api_recherche(req: Request):
    """Cherche sur internet (Printables en direct, liens vers les autres sites) + fichiers récents de Téléchargements.
    afficher=true (pilote chercher) : ouvre aussi la fenêtre de recherche dans l'interface avec les résultats."""
    from engine import recherche
    b = await corps(req)
    texte = str(b.get("texte", "")).strip()[:200]
    res = await asyncio.to_thread(recherche.chercher, texte) if texte else {"texte": "", "resultats": [], "erreurs": [],
                                                                            "liens": []}
    res["telechargements"] = await asyncio.to_thread(recherche.telechargements)
    if b.get("afficher"):
        await diffuser({"event": "recherche", **res})
    return res


@app.get("/api/telechargements")
async def api_telechargements():
    from engine import recherche
    return {"telechargements": await asyncio.to_thread(recherche.telechargements),
            "dossier": str(recherche.dossier_telechargements())}


async def _afficher_modele(nom: str, raison: str):
    etat["modele"] = nom
    ecrire_etat()
    await diffuser({"event": "modeles", "modeles": liste_modeles(), "titres": titres_modeles(), "modele": nom})
    relancer(raison)


async def _recuperation(fonction, *args) -> JSONResponse | dict:
    """Lance une récupération / un import (long) en signalant l'avancement, puis affiche le nouveau modèle."""
    boucle = asyncio.get_running_loop()

    def progres(texte):
        asyncio.run_coroutine_threadsafe(diffuser({"event": "recuperation", "texte": texte}), boucle)

    await diffuser({"event": "recuperation", "texte": "Récupération…"})
    try:
        res = await asyncio.to_thread(fonction, *args, progres) if fonction.__name__ == "recuperer" \
            else await asyncio.to_thread(fonction, *args)
    except Exception as e:
        await diffuser({"event": "recuperation", "texte": f"Échec : {e}", "fin": True, "ok": False})
        return JSONResponse({"ok": False, "erreur": str(e)}, 400)
    await diffuser({"event": "recuperation", "texte": f"« {res['fiche']['titre']} » est prêt", "fin": True, "ok": True,
                    "modele": res["modele"]})
    await _afficher_modele(res["modele"], "Modèle récupéré")
    await attendre_construction(180)
    return {**res, "etat": resume()}


@app.post("/api/recuperer")
async def api_recuperer(req: Request):
    """Télécharge un résultat de recherche (source + id) dans bibliotheque/ et l'affiche (models/<nom>.py)."""
    from engine import recherche
    b = await corps(req)
    return await _recuperation(recherche.recuperer, str(b.get("source", "")), str(b.get("id", "")))


@app.post("/api/importer")
async def api_importer(req: Request):
    """Importe un fichier 3D (STL, 3MF, OBJ, ZIP, dossier) du dossier Téléchargements."""
    from engine import recherche
    b = await corps(req)
    chemin = Path(str(b.get("chemin", ""))).resolve()
    dl = recherche.dossier_telechargements().resolve()
    if dl not in chemin.parents:
        return JSONResponse({"ok": False, "erreur": "Seuls les fichiers du dossier Téléchargements s'importent ainsi"}, 403)
    return await _recuperation(recherche.importer, str(chemin))


@app.post("/api/importer-fichier")
async def api_importer_fichier(req: Request):
    """Fichier glissé dans la fenêtre (corps brut, nom dans l'en-tête X-Nom, encodé URI)."""
    from urllib.parse import unquote
    from engine import recherche
    if not _depuis_interface(req):
        return JSONResponse({"ok": False}, 403)
    donnees = await req.body()
    if len(donnees) > recherche.TAILLE_MAX:
        return JSONResponse({"ok": False, "erreur": "Fichier trop gros (400 Mo maximum)"}, 413)
    return await _recuperation(recherche.importer_octets, unquote(req.headers.get("x-nom", "modele.stl")), donnees)


@app.post("/api/lien")
async def api_lien(req: Request):
    """Ouvre une page d'un site de modèles dans le navigateur système."""
    from engine import recherche
    url = str((await corps(req)).get("url", ""))
    u = urlsplit(url)
    if u.scheme != "https" or u.hostname not in recherche.HOTES_LIENS:
        return JSONResponse({"ok": False, "erreur": "Adresse non autorisée"}, 403)
    webbrowser.open(url)
    return {"ok": True}


# ---------------------------------------------------------------- pilotage (pour Claude Code)
def resume() -> dict:
    """État courant, lisible par un programme : ce que l'interface affiche."""
    spec = next((m for m in derniers if m.get("event") == "spec"), {})
    fin = next((m for m in derniers if m.get("event") == "done"), None)
    err = next((m for m in derniers if m.get("event") == "error"), None)
    etapes = [m for m in derniers if m.get("event") == "step"]
    pieces = []
    if etapes:
        for p in etapes[-1]["pieces"]:
            b = p["bbox"]
            pieces.append({"nom": p["nom"], "reference": p["fantome"], "couleur": p["couleur"], "groupe": p.get("groupe"),
                           "taille_mm": [round(b[3] - b[0], 2), round(b[4] - b[1], 2), round(b[5] - b[2], 2)],
                           "bbox": b, "volume_mm3": p["volume"]})
    return {
        "modele": etat.get("modele"), "modeles": liste_modeles(), "titre": spec.get("titre"),
        "en_cours": termine < numero, "construction": numero,
        "params": spec.get("params", []), "valeurs": spec.get("valeurs", {}),
        "etapes": [e["label"] for e in etapes], "pieces": pieces,
        "alertes": fin["alertes"] if fin else [], "stats": fin["stats"] if fin else None,
        "duree_s": fin["duree"] if fin else None,
        "erreur": {k: err.get(k) for k in ("message", "ligne", "traceback")} if err else None,
        "interfaces_ouvertes": len(clients), "vue": vue_courante,
        "impression": resume_impression() if impression else None,
    }


async def attendre_construction(delai=120.0):
    t = 0.0
    await asyncio.sleep(0.05)
    while termine < numero and t < delai:
        await asyncio.sleep(0.1)
        t += 0.1


async def corps(req: Request) -> dict:
    try:
        b = await req.json()
    except Exception:
        return {}
    return b if isinstance(b, dict) else {}


@app.get("/api/etat")
async def api_etat(attendre: bool = False):
    if attendre:
        await attendre_construction()
    return resume()


@app.post("/api/modele")
async def api_modele(req: Request):
    nom = (await corps(req)).get("nom")
    if nom not in liste_modeles():
        return JSONResponse({"ok": False, "erreur": f"Modèle inconnu : {nom}", "modeles": liste_modeles()}, 404)
    etat["modele"] = nom
    ecrire_etat()
    await diffuser({"event": "modeles", "modeles": liste_modeles(), "titres": titres_modeles(), "modele": nom})
    relancer("Modèle choisi par Claude")
    await attendre_construction()
    return resume()


@app.post("/api/valeurs")
async def api_valeurs(req: Request):
    b = await corps(req)
    actuelles = {} if b.get("remplacer") else dict(etat.get("valeurs", {}).get(etat["modele"], {}))
    actuelles.update(b.get("valeurs", {}))
    etat.setdefault("valeurs", {})[etat["modele"]] = actuelles
    ecrire_etat()
    relancer("Paramètres modifiés par Claude")
    await attendre_construction()
    return resume()


@app.post("/api/reinitialiser")
async def api_reinit():
    etat.setdefault("valeurs", {}).pop(etat["modele"], None)
    ecrire_etat()
    relancer("Paramètres par défaut")
    await attendre_construction()
    return resume()


@app.post("/api/reconstruire")
async def api_reconstruire():
    relancer("Reconstruction demandée par Claude")
    await attendre_construction()
    return resume()


@app.post("/api/vue")
async def api_vue(req: Request):
    """Règle la vue de toutes les interfaces ouvertes (éclaté, coupe, caméra, pièces cachées…)."""
    opts = await corps(req)
    vue_courante.update(opts)
    await diffuser({"event": "vue", "options": opts})
    return {"ok": True, "interfaces_ouvertes": len(clients)}


@app.post("/api/dire")
async def api_dire(req: Request):
    """Affiche un message de Claude dans l'interface."""
    b = await corps(req)
    await diffuser({"event": "claude", "texte": b.get("texte", ""), "niveau": b.get("niveau", "info")})
    return {"ok": True, "interfaces_ouvertes": len(clients)}


@app.post("/api/capture")
async def api_capture(req: Request):
    """Demande une image de la vue à l'interface ouverte et l'enregistre en PNG."""
    opts = await corps(req)
    if not clients:
        return JSONResponse({"ok": False, "erreur": "Aucune interface ouverte : lance start.bat ou ouvre http://127.0.0.1:%s" % config().get("port", 8765)}, 409)
    await attendre_construction()
    ident = uuid.uuid4().hex[:8]
    fut = asyncio.get_running_loop().create_future()
    captures[ident] = fut
    ws = next(iter(clients))
    await ws.send_text(json.dumps({"event": "capture", "id": ident, "options": opts.get("vue", {})}, ensure_ascii=False))
    try:
        rep = await asyncio.wait_for(fut, timeout=30)
    except asyncio.TimeoutError:
        captures.pop(ident, None)
        return JSONResponse({"ok": False, "erreur": "L'interface n'a pas répondu (onglet en arrière-plan ?)"}, 504)
    data = rep.get("data", "")
    if "," in data:
        data = data.split(",", 1)[1]
    dossier = RACINE / "captures"
    dossier.mkdir(exist_ok=True)
    # nom de fichier simple, toujours dans captures/ (pas de « ../ », de chemin absolu ni de lecteur « C: »)
    nom = re.sub(r"\.png$", "", str(opts.get("nom") or ""), flags=re.I)
    nom = re.sub(r"[^\w\-]+", "_", nom).strip("._")[:80]
    nom = nom or f"{etat.get('modele')}_{time.strftime('%Y%m%d-%H%M%S')}_{ident}"
    chemin = dossier / f"{nom}.png"
    try:
        image = base64.b64decode(data, validate=True)
    except ValueError:
        return JSONResponse({"ok": False, "erreur": "Image reçue illisible"}, 500)
    chemin.write_bytes(image)
    return {"ok": True, "fichier": str(chemin), "largeur": rep.get("w"), "hauteur": rep.get("h"),
            "etiquettes": rep.get("etiquettes", [])}


# ---------------------------------------------------------------- mode Impression (Orca en arrière-plan)
# un seul Orca à la fois : deux découpages simultanés (fenêtre + pilote, deux fenêtres…) écrivent dans le même
# exports/<modèle>/_orca et mélangeaient leurs G-code et leurs statistiques
verrou_decoupe = asyncio.Lock()
proc_decoupe: asyncio.subprocess.Process | None = None


async def lancer_decoupe(options: dict) -> dict:
    global impression, proc_decoupe
    async with verrou_decoupe:
        nom = etat.get("modele")
        options_impression.update(options or {})
        opts = json.loads(json.dumps(options_impression))
        valeurs = etat.get("valeurs", {}).get(nom, {})
        chemin = MODELES / f"{nom}.py"
        # déjà découpé avec ces réglages (autre plateau du même kit, retour à des réglages déjà vus) : immédiat
        try:
            cle = await asyncio.to_thread(cache.cle_decoupe, chemin, valeurs, opts, config().get("orca", ""))
            deja = await asyncio.to_thread(cache.lire_decoupe, nom, cle)
        except Exception:
            deja = None
        if deja:
            res = cache.resultat_plateau(deja, opts.get("plateau") or 1)
            res["depuis_cache"] = True
        else:
            await diffuser({"event": "decoupe_debut", "options": opts, "modele": nom})
            proc_decoupe = p = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "engine.slicer", str(chemin), json.dumps(valeurs),
                json.dumps(opts), cwd=str(RACINE), env=ENV,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, limit=256 * 1024 * 1024)
            async def lire_erreurs():
                # « @etape {...} » : étape du découpage (squelette et progression dans l'interface) ; le reste
                # est le journal, gardé pour le message d'erreur
                journal = []
                while ligne := await p.stderr.readline():
                    if ligne.startswith(b"@etape "):
                        try:
                            await diffuser({"event": "decoupe_etape", **json.loads(ligne[7:].decode("utf-8"))})
                        except Exception:
                            pass
                    else:
                        journal.append(ligne)
                return b"".join(journal)

            try:
                out, err, _ = await asyncio.gather(p.stdout.read(), lire_erreurs(), p.wait())
            except asyncio.CancelledError:
                await tuer_arbre(p)          # le découpage lance Orca : tuer aussi l'enfant
                raise
            finally:
                if proc_decoupe is p:
                    proc_decoupe = None
            try:
                res = json.loads(out.decode("utf-8").strip().splitlines()[-1])
            except Exception:
                res = {"ok": False, "erreur": "Le découpage a planté", "journal": err.decode(errors="replace")[-3000:]}
        res["modele"] = nom
        res["numero"] = int(time.time() * 1000)
        impression = res
        await diffuser({"event": "impression", **res})
        return res


def resume_impression(res: dict | None = None) -> dict:
    res = impression if res is None else res
    r = {k: v for k, v in res.items() if k != "pieces_plateau"}
    r["pieces"] = [{"nom": p["nom"], "bbox": p["bbox"]} for p in res.get("pieces_plateau", [])]
    return r


@app.post("/api/decouper")
async def api_decouper(req: Request):
    await attendre_construction()
    return resume_impression(await lancer_decoupe(await corps(req)))   # son propre résultat, pas celui d'un autre


@app.get("/api/impression")
async def api_impression():
    return {**resume_impression(), "options_courantes": options_impression}


@app.get("/api/gcode")
async def api_gcode(id: str | None = None):
    """G-code du dernier découpage ; ?id=… : celui d'un plateau précis du dernier découpage (aperçu en mémoire)."""
    g = impression.get("gcode")
    if id:
        connus = [impression, *(impression.get("par_plateau") or [])]
        g = next((r.get("gcode") for r in connus if r.get("gcode_id") == id), None)
    if not g or not Path(g).exists():
        return JSONResponse({"ok": False, "erreur": "Pas encore de G-code : lance un découpage."}, 404)
    return FileResponse(g, media_type="text/plain", filename=Path(g).name)


def _depuis_interface(req: Request) -> bool:
    return req.headers.get("x-strata") == "1"


@app.get("/api/presse-papiers")
async def api_presse_papiers_lire(req: Request):
    if not _depuis_interface(req):
        return JSONResponse({"ok": False}, 403)
    from engine import presse_papiers
    try:
        return {"ok": True, "texte": await asyncio.to_thread(presse_papiers.lire)}
    except Exception as e:
        return JSONResponse({"ok": False, "erreur": str(e)}, 500)


@app.post("/api/presse-papiers")
async def api_presse_papiers_ecrire(req: Request):
    if not _depuis_interface(req):
        return JSONResponse({"ok": False}, 403)
    from engine import presse_papiers
    try:
        await asyncio.to_thread(presse_papiers.ecrire, str((await corps(req)).get("texte", "")))
        return {"ok": True}
    except Exception as e:
        return JSONResponse({"ok": False, "erreur": str(e)}, 500)


@app.post("/api/mode")
async def api_mode(req: Request):
    b = await corps(req)
    await diffuser({"event": "vue", "options": {"mode": b.get("mode", "modele")}})
    vue_courante["mode"] = b.get("mode", "modele")
    return {"ok": True, "interfaces_ouvertes": len(clients)}


# ---------------------------------------------------------------- discussion avec Claude Code (panneau « Claude »)
MODULES_PROJET = ("pilote", "check", "export", "build", "slicer")
CONSIGNE_CLAUDE = (
    "Tu es lancé depuis le panneau de discussion de l'application STRATA. L'utilisateur lit tes réponses dans ce panneau, "
    "à côté de la vue 3D, et voit le modèle se reconstruire en direct à chaque enregistrement d'un fichier de models/ ou lib/. "
    "Personne ne peut accepter une demande d'autorisation : un outil non autorisé est refusé automatiquement. "
    "Pour les commandes du projet, utilise l'outil Bash avec exactement la forme `.venv/Scripts/python -m engine.<module> ...` "
    "(barres obliques, depuis la racine, sans `cd`, sans `&&` ni `;`). L'interface est déjà ouverte : ne lance pas de serveur. "
    "Réponds dans la langue de l'utilisateur, de façon concise."
)
claude_proc: asyncio.subprocess.Process | None = None
claude_fil: list[dict] = []        # événements de la conversation, rejoués à une fenêtre qui se (re)connecte
claude_arret_demande = False
claude_generation = 0              # change à chaque « Nouvelle conversation » (ignore la fin d'une ancienne)


def exe_claude() -> str:
    return (config().get("claude") or shutil.which("claude")
            or str(Path.home() / ".local" / "bin" / ("claude.exe" if os.name == "nt" else "claude")))


def env_claude() -> dict:
    """Environnement propre : pas de variables héritées d'une autre session Claude Code ni de clé API
    (sinon la CLI facturerait l'API au lieu d'utiliser l'abonnement)."""
    return {k: v for k, v in ENV.items()
            if not ((k.startswith("CLAUDE") and k != "CLAUDE_CONFIG_DIR") or k.startswith("ANTHROPIC_"))}


def regles_autorisees() -> list[str]:
    """Autorisations données à `claude -p` : celles de .claude/settings*.json + les commandes du projet."""
    regles: list[str] = []
    for f in ("settings.json", "settings.local.json"):
        try:
            d = json.loads((RACINE / ".claude" / f).read_text(encoding="utf-8"))
            regles += d.get("permissions", {}).get("allow", [])
        except Exception:
            pass
    for mod in MODULES_PROJET:
        for py in (".venv/Scripts/python", ".venv\\Scripts\\python", ".venv/Scripts/python.exe"):
            regles.append(f"Bash({py} -m engine.{mod}:*)")
        regles.append(f"PowerShell(.venv/Scripts/python -m engine.{mod}:*)")
        regles.append(f"PowerShell(.venv\\Scripts\\python -m engine.{mod}:*)")
    for dossier in ("models", "lib"):
        regles += [f"Read({dossier}/**)", f"Edit({dossier}/**)", f"Write({dossier}/**)"]
    # lecture : Claude Code lit déjà librement dans le dossier du projet (Read, Glob, Grep) ; pas de « Read » nu,
    # qui l'autoriserait à lire n'importe quel fichier du PC (clés SSH, identifiants…)
    regles += ["Read(captures/**)", "Read(exports/**)", "TodoWrite"]
    # recherche web en lecture seule : cotes d'un objet de référence, fiches techniques, docs build123d
    regles += ["WebSearch", "WebFetch"]
    return list(dict.fromkeys(regles))


def etat_claude() -> dict:
    return {"event": "claude_etat", "travaille": bool(claude_proc and claude_proc.returncode is None),
            "session": etat.get("claude_session"), "regles": regles_autorisees()}


async def diffuser_claude(msg: dict, garder: bool = True):
    """Diffuse un événement de la discussion et le garde pour les fenêtres qui se reconnectent."""
    if garder:
        if (msg.get("event") == "claude_texte" and not msg.get("nouveau")
                and claude_fil and claude_fil[-1].get("event") == "claude_texte"):
            claude_fil[-1] = {**claude_fil[-1], "delta": claude_fil[-1]["delta"] + msg["delta"]}
        else:
            claude_fil.append(dict(msg))
        del claude_fil[:-1500]
    await diffuser(msg)


def chemin_court(p: str) -> str:
    try:
        return Path(p).resolve().relative_to(RACINE).as_posix()
    except Exception:
        return str(p)


def coupe(txt, n: int) -> str:
    txt = txt if isinstance(txt, str) else json.dumps(txt, ensure_ascii=False)
    return txt if len(txt) <= n else txt[:n] + " …"


def decrire_outil(nom: str, e: dict) -> dict:
    """Résumé lisible d'un appel d'outil : ce que Claude fait (fichier modifié, commande lancée…)."""
    e = e or {}
    fichier = chemin_court(e.get("file_path") or e.get("notebook_path") or "") if (e.get("file_path") or e.get("notebook_path")) else None
    if nom in ("Edit", "MultiEdit"):
        if nom == "Edit":
            detail = f"− {coupe(e.get('old_string', ''), 500)}\n+ {coupe(e.get('new_string', ''), 500)}"
        else:
            detail = "\n".join(f"− {coupe(x.get('old_string', ''), 200)}\n+ {coupe(x.get('new_string', ''), 200)}" for x in e.get("edits", []))
        return {"genre": "modif", "resume": f"Modifie {fichier}", "fichier": fichier, "detail": detail}
    if nom == "Write":
        return {"genre": "modif", "resume": f"Écrit {fichier}", "fichier": fichier, "detail": coupe(e.get("content", ""), 1200)}
    if nom == "NotebookEdit":
        return {"genre": "modif", "resume": f"Modifie {fichier}", "fichier": fichier, "detail": coupe(e.get("new_source", ""), 800)}
    if nom == "Read":
        return {"genre": "lecture", "resume": f"Lit {fichier}", "fichier": fichier}
    if nom in ("Bash", "PowerShell"):
        cmd = e.get("command", "")
        return {"genre": "commande", "resume": e.get("description") or coupe(cmd, 120), "detail": cmd}
    if nom == "Glob":
        return {"genre": "lecture", "resume": f"Cherche les fichiers {e.get('pattern', '')}"}
    if nom == "Grep":
        return {"genre": "lecture", "resume": f"Cherche « {coupe(e.get('pattern', ''), 60)} »"}
    if nom in ("Task", "Agent"):
        return {"genre": "agent", "resume": f"Sous-agent : {e.get('description', '')}", "detail": coupe(e.get("prompt", ""), 800)}
    if nom == "TodoWrite":
        taches = e.get("todos", [])
        return {"genre": "taches", "resume": "Met à jour sa liste de tâches",
                "detail": "\n".join(("✔ " if t.get("status") == "completed" else "▸ " if t.get("status") == "in_progress" else "· ")
                                    + str(t.get("content", "")) for t in taches)}
    if nom == "Skill":
        return {"genre": "agent", "resume": f"Commande /{e.get('skill', '')}", "detail": coupe(e.get("args", ""), 600) or None}
    if nom == "ToolSearch":
        return {"genre": "autre", "resume": "Charge des outils supplémentaires", "detail": coupe(e.get("query", ""), 200)}
    if nom in ("WebSearch", "WebFetch"):
        return {"genre": "lecture", "resume": f"Recherche sur le web : {coupe(e.get('query') or e.get('url', ''), 80)}"}
    return {"genre": "autre", "resume": nom, "detail": coupe(e, 600)}


RE_REFUS = re.compile(r"permission|haven't granted|not allowed|n'est pas autoris|was blocked|denied", re.I)


def texte_resultat(contenu) -> str:
    if isinstance(contenu, list):
        return "\n".join(c.get("text", "") if isinstance(c, dict) else str(c) for c in contenu)
    return str(contenu or "")


async def tuer_arbre(p: asyncio.subprocess.Process):
    """Tue un processus et ses enfants (`claude` et ses commandes, le découpage et Orca…), puis attend sa fin."""
    if p.returncode is not None:
        return
    if os.name == "nt":
        await asyncio.to_thread(subprocess.run, ["taskkill", "/PID", str(p.pid), "/T", "/F"],
                                capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        p.kill()
    except ProcessLookupError:
        pass
    try:
        await asyncio.wait_for(p.wait(), 5)      # sinon processus zombie et tuyaux jamais fermés
    except (asyncio.TimeoutError, ProcessLookupError):
        pass


async def demander_claude(texte: str):
    texte = texte.strip()
    if not texte:
        return
    if claude_proc and claude_proc.returncode is None:
        await diffuser({"event": "claude_info", "texte": "Claude travaille déjà : attends la fin ou clique Stop."})
        return
    asyncio.create_task(conversation_claude(texte))


async def conversation_claude(texte: str):
    global claude_proc, claude_arret_demande
    claude_arret_demande = False
    generation = claude_generation
    session_avant = etat.get("claude_session")
    exe = exe_claude()
    await diffuser_claude({"event": "claude_moi", "texte": texte})
    if not Path(exe).exists() and not shutil.which(exe):
        await diffuser_claude({"event": "claude_erreur", "texte": f"Claude Code introuvable : {exe} (chemin réglable dans config.json, clé \"claude\")."})
        await diffuser(etat_claude())
        return
    args = [exe, "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
            "--permission-mode", "acceptEdits", "--append-system-prompt", CONSIGNE_CLAUDE]
    if etat.get("claude_session"):
        args += ["--resume", etat["claude_session"]]
    args += ["--allowedTools", *regles_autorisees()]   # liste variable : en dernier
    debut = time.time()
    try:
        claude_proc = await asyncio.create_subprocess_exec(
            *args, cwd=str(RACINE), env=env_claude(), stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, limit=64 * 1024 * 1024,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:
        await diffuser_claude({"event": "claude_erreur", "texte": f"Impossible de lancer Claude Code : {e}"})
        return
    p = claude_proc
    await diffuser(etat_claude())
    # le texte passe par l'entrée standard (pas de souci de guillemets ni de longueur de ligne de commande)
    try:
        p.stdin.write(texte.encode("utf-8"))
        await p.stdin.drain()
        p.stdin.close()
    except (BrokenPipeError, ConnectionResetError):
        pass        # claude s'est arrêté tout de suite : son erreur est lue plus bas
    erreurs: list[bytes] = []

    async def lire_erreurs():
        while ligne := await p.stderr.readline():
            erreurs.append(ligne)
            del erreurs[:-200]

    t_err = asyncio.create_task(lire_erreurs())
    messages_en_direct: set[str] = set()    # messages dont le texte est déjà arrivé morceau par morceau
    outils: dict[str, dict] = {}
    fichiers: list[str] = []
    fin: dict | None = None
    id_msg = None
    try:
        while ligne := await p.stdout.readline():
            try:
                m = json.loads(ligne)
            except json.JSONDecodeError:
                continue
            typ = m.get("type")
            sous_agent = bool(m.get("parent_tool_use_id"))
            if typ == "system" and m.get("subtype") == "init":
                if generation == claude_generation and m.get("session_id") and m["session_id"] != etat.get("claude_session"):
                    etat["claude_session"] = m["session_id"]
                    ecrire_etat()
                await diffuser({"event": "claude_init", "modele": m.get("model"), "permissions": m.get("permissionMode")})
            elif typ == "stream_event" and not sous_agent:
                ev = m.get("event", {})
                if ev.get("type") == "message_start":
                    id_msg = ev.get("message", {}).get("id")
                elif ev.get("type") == "content_block_delta" and ev.get("delta", {}).get("type") == "text_delta":
                    if id_msg:
                        messages_en_direct.add(id_msg)
                    await diffuser_claude({"event": "claude_texte", "delta": ev["delta"].get("text", "")})
                elif ev.get("type") == "content_block_start" and ev.get("content_block", {}).get("type") == "text":
                    await diffuser_claude({"event": "claude_texte", "delta": "", "nouveau": True})
            elif typ == "assistant":
                msg = m.get("message", {})
                if m.get("error"):
                    txt = " ".join(c.get("text", "") for c in msg.get("content", []) if c.get("type") == "text")
                    if m["error"] == "authentication_failed" or "login" in txt.lower():
                        if not session_avant and generation == claude_generation:
                            etat.pop("claude_session", None)    # conversation vide : rien à reprendre
                            ecrire_etat()
                        txt = ("Claude Code n'est pas connecté sur ce PC. Ouvre PowerShell, lance `claude auth login` "
                               "et connecte-toi avec ton compte Claude, puis renvoie ton message.")
                    await diffuser_claude({"event": "claude_erreur", "texte": txt or m["error"]})
                    continue
                for c in msg.get("content", []):
                    if c.get("type") == "text" and not sous_agent and msg.get("id") not in messages_en_direct and c.get("text"):
                        await diffuser_claude({"event": "claude_texte", "delta": c["text"], "nouveau": True})
                    elif c.get("type") == "tool_use":
                        d = {"event": "claude_outil", "id": c.get("id"), "nom": c.get("name"),
                             "sous_agent": sous_agent, **decrire_outil(c.get("name", ""), c.get("input", {}))}
                        outils[c.get("id")] = d
                        await diffuser_claude(d)
            elif typ == "user":
                contenu = m.get("message", {}).get("content", [])
                for c in contenu if isinstance(contenu, list) else []:
                    if c.get("type") != "tool_result":
                        continue
                    txt = texte_resultat(c.get("content"))
                    err = bool(c.get("is_error"))
                    refus = err and bool(RE_REFUS.search(txt[:400]))
                    o = outils.get(c.get("tool_use_id"), {})
                    if not err and o.get("genre") == "modif" and o.get("fichier") and o["fichier"] not in fichiers:
                        fichiers.append(o["fichier"])
                    await diffuser_claude({"event": "claude_resultat", "id": c.get("tool_use_id"), "erreur": err,
                                           "refus": refus, "texte": coupe(txt, 1500)})
            elif typ == "result":
                fin = m
        await p.wait()
    except asyncio.CancelledError:
        await tuer_arbre(p)
        raise
    finally:
        t_err.cancel()
    refus = []
    for r in (fin or {}).get("permission_denials", []):
        d = decrire_outil(r.get("tool_name", ""), r.get("tool_input", {}))
        refus.append({"outil": r.get("tool_name"), "detail": coupe(d.get("detail") or d["resume"], 300)})
    resultat = {"event": "claude_fin", "duree_s": round(time.time() - debut, 1), "fichiers": fichiers, "refus": refus,
                "arrete": claude_arret_demande}
    if fin:
        resultat.update({"ok": not fin.get("is_error"), "cout_usd": fin.get("total_cost_usd"), "tours": fin.get("num_turns"),
                         "duree_s": round((fin.get("duration_ms") or 0) / 1000, 1) or resultat["duree_s"]})
        if fin.get("is_error") and fin.get("subtype") != "success":
            resultat["texte"] = coupe(fin.get("result") or fin.get("subtype", ""), 800)
    else:
        resultat["ok"] = False
        if not claude_arret_demande:
            resultat["texte"] = coupe(b"".join(erreurs).decode(errors="replace").strip() or f"Claude Code s'est arrêté (code {p.returncode}).", 1500)
    if "No conversation found" in (resultat.get("texte") or "") and generation == claude_generation:
        etat.pop("claude_session", None)
        ecrire_etat()
        resultat["texte"] = "La conversation précédente est introuvable : renvoie ton message, il partira dans une nouvelle conversation."
    if claude_proc is p:
        claude_proc = None
    if generation == claude_generation:
        await diffuser_claude(resultat)
    await diffuser(etat_claude())


async def arreter_claude():
    global claude_arret_demande
    if claude_proc and claude_proc.returncode is None:
        claude_arret_demande = True
        await tuer_arbre(claude_proc)


async def nouvelle_conversation():
    global claude_generation
    claude_generation += 1
    await arreter_claude()
    etat.pop("claude_session", None)
    ecrire_etat()
    claude_fil.clear()
    await diffuser({"event": "claude_nouveau"})
    await diffuser(etat_claude())


@app.get("/")
async def index():
    return FileResponse(RACINE / "web" / "index.html")


app.mount("/", StaticFiles(directory=RACINE / "web"), name="web")


def main():
    port = int(config().get("port", 8765))
    if "--no-browser" not in sys.argv:
        webbrowser.open(f"http://127.0.0.1:{port}")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", timeout_graceful_shutdown=3)


if __name__ == "__main__":
    main()
