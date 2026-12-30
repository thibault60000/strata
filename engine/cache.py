"""
cache.py — caches disque (.cache/) pour la construction, l'export 3MF et le découpage Orca.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
CACHE = RACINE / ".cache"
GARDER_CONSTRUCTIONS = 6


def _hache(*morceaux) -> str:
    return hashlib.sha1(json.dumps(morceaux, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def empreinte_sources(chemin_modele: Path) -> str:
    h = hashlib.sha1()
    fichiers = [
        Path(chemin_modele),
        *sorted((RACINE / "lib").glob("*.py")),
        RACINE / "engine" / "build.py",
        RACINE / "engine" / "export.py",
        RACINE / "config.json",
    ]
    for f in fichiers:
        try:
            h.update(f.name.encode("utf-8"))
            h.update(f.read_bytes())
        except OSError:
            pass
    biblio = RACINE / "bibliotheque"
    if biblio.is_dir():
        for f in sorted(biblio.rglob("*")):
            if f.is_file():
                st = f.stat()
                h.update(f"{f.relative_to(biblio)}|{st.st_size}|{st.st_mtime_ns}".encode("utf-8"))
    return h.hexdigest()


def cle_modele(chemin_modele: Path, valeurs: dict) -> str:
    return _hache(empreinte_sources(chemin_modele), valeurs or {})


def cle_export(chemin_modele: Path, valeurs: dict) -> str:
    return cle_modele(chemin_modele, valeurs)


def _ecrire(chemin: Path, texte: str) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name(chemin.name + f".{os.getpid()}.tmp")
    tmp.write_text(texte, encoding="utf-8")
    os.replace(tmp, chemin)


def _dossier_construction(nom: str) -> Path:
    return CACHE / "construction" / nom


def lire_construction(nom: str, cle: str) -> list[str] | None:
    f = _dossier_construction(nom) / f"{cle}.jsonl"
    try:
        lignes = f.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    os.utime(f)
    return lignes or None


def ecrire_construction(nom: str, cle: str, lignes: list[str]) -> None:
    d = _dossier_construction(nom)
    _ecrire(d / f"{cle}.jsonl", "\n".join(lignes))
    anciens = sorted(d.glob("*.jsonl"), key=lambda f: f.stat().st_mtime, reverse=True)
    for f in anciens[GARDER_CONSTRUCTIONS:]:
        f.unlink(missing_ok=True)


def _signature_fichiers(chemins: list[str]) -> list | None:
    sig = []
    for c in chemins:
        try:
            st = Path(c).stat()
        except OSError:
            return None
        sig.append([c, st.st_size, st.st_mtime_ns])
    return sig


def lire_export(nom: str, cle: str) -> dict | None:
    try:
        d = json.loads((CACHE / "export" / f"{nom}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if d.get("cle") != cle:
        return None
    if _signature_fichiers([pl["fichier"] for pl in d["exp"].get("plateaux", [])]) != d.get("fichiers"):
        return None
    return d["exp"]


def ecrire_export(nom: str, cle: str, exp: dict) -> None:
    sig = _signature_fichiers([pl["fichier"] for pl in exp.get("plateaux", [])])
    if sig is not None:
        _ecrire(CACHE / "export" / f"{nom}.json", json.dumps({"cle": cle, "fichiers": sig, "exp": exp}, ensure_ascii=False))


def empreinte_orca(orca: str) -> str:
    h = hashlib.sha1(str(orca).encode("utf-8"))
    for f in sorted((RACINE / "orca").glob("*.json")):
        h.update(f.read_bytes())
    h.update((RACINE / "engine" / "slicer.py").read_bytes())
    return h.hexdigest()


def cle_decoupe(chemin_modele: Path, valeurs: dict, options: dict, orca: str) -> str:
    o = {k: v for k, v in (options or {}).items() if k not in ("plateau", "extrudeurs")}
    return _hache(cle_export(chemin_modele, valeurs), o, empreinte_orca(orca))


def lire_decoupe(nom: str, cle: str) -> dict | None:
    try:
        d = json.loads((CACHE / "decoupe" / f"{nom}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if d.get("cle") != cle:
        return None
    if _signature_fichiers([r["gcode"] for r in d["plateaux"]]) != d.get("fichiers"):
        return None
    return d


def ecrire_decoupe(nom: str, cle: str, plateaux: list[dict], commun: dict) -> None:
    if not plateaux or not all(r.get("ok") and r.get("gcode") for r in plateaux):
        return
    sig = _signature_fichiers([r["gcode"] for r in plateaux])
    if sig is not None:
        _ecrire(
            CACHE / "decoupe" / f"{nom}.json",
            json.dumps({"cle": cle, "fichiers": sig, "plateaux": plateaux, "commun": commun, "date": time.time()},
                       ensure_ascii=False),
        )


def resultat_plateau(d: dict, n) -> dict:
    nb = len(d["plateaux"])
    idx = min(max(1, int(n or 1)), nb)
    return {**d["plateaux"][idx - 1], **d["commun"]}
