"""
Presse-papiers de Windows (texte et image), sans dépendance : utilisé par l'interface pour « Copier » / « Coller »,
car la fenêtre de l'application (WebView2) et certains navigateurs refusent l'accès direct au presse-papiers.
"""
from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes

CF_UNICODETEXT = 13
CF_DIB = 8
GMEM_MOVEABLE = 0x0002

if sys.platform == "win32":
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u32.OpenClipboard.argtypes = [wintypes.HWND]; u32.OpenClipboard.restype = wintypes.BOOL
    u32.CloseClipboard.restype = wintypes.BOOL
    u32.EmptyClipboard.restype = wintypes.BOOL
    u32.GetClipboardData.argtypes = [wintypes.UINT]; u32.GetClipboardData.restype = wintypes.HANDLE
    u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]; u32.SetClipboardData.restype = wintypes.HANDLE
    k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]; k32.GlobalAlloc.restype = wintypes.HGLOBAL
    k32.GlobalLock.argtypes = [wintypes.HGLOBAL]; k32.GlobalLock.restype = wintypes.LPVOID
    k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]; k32.GlobalUnlock.restype = wintypes.BOOL
    k32.GlobalFree.argtypes = [wintypes.HGLOBAL]; k32.GlobalFree.restype = wintypes.HGLOBAL


def _ouvrir() -> None:
    for _ in range(20):          # une autre appli peut le tenir un court instant
        if u32.OpenClipboard(None):
            return
        time.sleep(0.02)
    raise OSError("presse-papiers occupé")


def lire() -> str:
    if sys.platform != "win32":
        return ""
    _ouvrir()
    try:
        h = u32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return ""
        p = k32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p) if p else ""
        finally:
            k32.GlobalUnlock(h)
    finally:
        u32.CloseClipboard()


def ecrire(texte: str) -> None:
    if sys.platform != "win32":
        return
    donnees = ctypes.create_unicode_buffer(texte)
    taille = ctypes.sizeof(donnees)
    h = k32.GlobalAlloc(GMEM_MOVEABLE, taille)
    if not h:
        raise MemoryError("GlobalAlloc")
    p = k32.GlobalLock(h)
    ctypes.memmove(p, donnees, taille)
    k32.GlobalUnlock(h)
    _ouvrir()
    try:
        u32.EmptyClipboard()
        if not u32.SetClipboardData(CF_UNICODETEXT, h):   # Windows devient propriétaire de h
            k32.GlobalFree(h)
            raise OSError("SetClipboardData")
    finally:
        u32.CloseClipboard()


def _global(donnees: bytes):
    h = k32.GlobalAlloc(GMEM_MOVEABLE, len(donnees))
    if not h:
        raise MemoryError("GlobalAlloc")
    p = k32.GlobalLock(h)
    ctypes.memmove(p, donnees, len(donnees))
    k32.GlobalUnlock(h)
    return h


def ecrire_image(png: bytes) -> None:
    """Met une image PNG dans le presse-papiers : format « PNG » (garde la qualité, collé par la plupart des
    applis) + CF_DIB (Paint, Word, anciennes applis)."""
    if sys.platform != "win32":
        return
    import io
    from PIL import Image
    bmp = io.BytesIO()
    Image.open(io.BytesIO(png)).convert("RGB").save(bmp, "BMP")
    dib = bmp.getvalue()[14:]              # un DIB = le fichier BMP sans son en-tête de 14 octets
    u32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]; u32.RegisterClipboardFormatW.restype = wintypes.UINT
    cf_png = u32.RegisterClipboardFormatW("PNG")
    _ouvrir()
    try:
        u32.EmptyClipboard()
        for fmt, donnees in ((CF_DIB, dib), (cf_png, png)):
            h = _global(donnees)
            if not u32.SetClipboardData(fmt, h):
                k32.GlobalFree(h)
                raise OSError("SetClipboardData")
    finally:
        u32.CloseClipboard()


if __name__ == "__main__":
    ecrire("essai presse-papiers STRATA é ✓")
    print(repr(lire()))
