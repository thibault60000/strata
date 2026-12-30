"""
Application bureau de STRATA : fenêtre native (WebView2 sous Windows) avec serveur intégré.

    pythonw -m engine.app
"""
from __future__ import annotations

import json
import socket
import sys
import threading
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
JOURNAL = RACINE / "strata.log"


def port_libre(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def attendre_serveur(port: int, delai=30.0) -> bool:
    t = time.time()
    while time.time() - t < delai:
        if not port_libre(port):
            return True
        time.sleep(0.1)
    return False


def main():
    if sys.stdout is None or "pythonw" in Path(sys.executable).name.lower():
        f = open(JOURNAL, "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = f
    print(f"\n=== STRATA {time.strftime('%Y-%m-%d %H:%M:%S')} ===")

    try:
        port = int(json.loads((RACINE / "config.json").read_text(encoding="utf-8")).get("port", 8765))
    except Exception:
        port = 8765

    serveur = None
    fil_serveur = None

    def demarrer_serveur():
        nonlocal serveur, fil_serveur
        import uvicorn
        from engine.server import app
        serveur = uvicorn.Server(uvicorn.Config(
            app, host="127.0.0.1", port=port, log_level="warning", timeout_graceful_shutdown=3
        ))
        fil_serveur = threading.Thread(target=serveur.run, daemon=True)
        fil_serveur.start()

    if port_libre(port):
        demarrer_serveur()
    else:
        print(f"Connexion au serveur existant sur le port {port}.")

    def veiller():
        while serveur is None:
            time.sleep(2)
            if port_libre(port) and serveur is None:
                print(f"{time.strftime('%H:%M:%S')} Démarrage du serveur intégré.")
                demarrer_serveur()

    threading.Thread(target=veiller, daemon=True).start()

    if not attendre_serveur(port):
        print("Le serveur n'a pas démarré.")
        sys.exit(1)

    url = f"http://127.0.0.1:{port}"
    try:
        import webview
    except ImportError:
        import webbrowser
        webbrowser.open(url)
        while True:
            time.sleep(3600)

    fenetre = webview.create_window(
        "STRATA — 3D CAD Studio", url, width=1600, height=950,
        min_size=(1100, 700), background_color="#070B12", maximized=True, text_select=True,
    )
    icone = RACINE / "web" / "icone.ico"
    webview.start(
        private_mode=False,
        storage_path=str(RACINE / ".webview"),
        icon=str(icone) if icone.exists() else None,
    )
    if serveur is not None:
        serveur.should_exit = True
        if fil_serveur is not None:
            fil_serveur.join(timeout=15)
    del fenetre


if __name__ == "__main__":
    main()
