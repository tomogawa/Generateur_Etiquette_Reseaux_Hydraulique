"""Impression directe au format de page calculé, à l'échelle 100 % (taille réelle).

- **Windows** : pilote d'impression via l'API Windows (pywin32). Le format de papier est imposé
  au pilote (A4/A3, ou format personnalisé = taille de l'étiquette + marges) et chaque page est
  tramée à la résolution de l'imprimante puis placée au millimètre, sans mise à l'échelle.
- **Linux / macOS** : CUPS (commande ``lp``) avec ``media=Custom.LxHmm`` et mise à l'échelle désactivée.

Les pages de formats différents (mode « une étiquette par page ») sont envoyées en travaux
successifs, un par format, dans l'ordre de la liste.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .rendu_pdf import Page, ecrire_pdf, rotations

# Constantes Windows (wingdi.h), définies ici pour ne pas dépendre de win32con
_LOGPIXELSX, _LOGPIXELSY = 88, 90
_PHYSICALWIDTH, _PHYSICALHEIGHT, _PHYSICALOFFSETX, _PHYSICALOFFSETY = 110, 111, 112, 113
_DM_ORIENTATION, _DM_PAPERSIZE, _DM_PAPERLENGTH, _DM_PAPERWIDTH = 0x1, 0x2, 0x4, 0x8
_DMPAPER = {"A4": 9, "A3": 8}
_DMPAPER_USER = 256
_DMORIENT_PORTRAIT, _DMORIENT_LANDSCAPE = 1, 2
_DM_IN_BUFFER, _DM_OUT_BUFFER = 8, 2
_PRINTER_ENUM_LOCAL, _PRINTER_ENUM_CONNECTIONS = 2, 4
_JOB_FINI = 0x4 | 0x80 | 0x100  # en suppression, imprimé, supprimé
_DPI_MAX = 600
_PIXELS_MAX = 60e6


class ErreurImpression(RuntimeError):
    pass


def disponible() -> tuple[bool, str]:
    """(True, "") si l'impression directe est possible, sinon (False, raison)."""
    if sys.platform == "win32":
        try:
            import win32print  # noqa: F401
            return True, ""
        except ImportError:
            return False, "Module pywin32 absent : installez-le avec « python -m pip install pywin32 »."
    if shutil.which("lp"):
        return True, ""
    return False, "Commande « lp » introuvable : installez CUPS (paquet cups-client)."


def lister_imprimantes() -> tuple[list[str], str | None]:
    """Retourne (imprimantes, imprimante par défaut)."""
    if sys.platform == "win32":
        import win32print
        noms = [p[2] for p in win32print.EnumPrinters(_PRINTER_ENUM_LOCAL | _PRINTER_ENUM_CONNECTIONS)]
        try:
            defaut = win32print.GetDefaultPrinter()
        except Exception:  # noqa: BLE001 — pywin32 lève pywintypes.error s'il n'y a pas d'imprimante par défaut
            defaut = noms[0] if noms else None
        return noms, defaut
    noms, defaut = [], None
    try:
        sortie = subprocess.run(["lpstat", "-e"], capture_output=True, text=True, timeout=10, check=False).stdout
        noms = [l.strip() for l in sortie.splitlines() if l.strip()]
        d = subprocess.run(["lpstat", "-d"], capture_output=True, text=True, timeout=10, check=False).stdout
        if ":" in d:
            defaut = d.split(":", 1)[1].strip() or None
    except (OSError, subprocess.TimeoutExpired):
        pass
    if defaut not in noms:
        defaut = noms[0] if noms else None
    return noms, defaut


def _grouper(pages: list[Page], rots: list[bool] | None = None) -> list[tuple[list[Page], bool]]:
    """Regroupe les pages consécutives de même format et même rotation (un travail par format)."""
    rots = rots if rots is not None else [False] * len(pages)
    groupes: list[tuple[list[Page], bool]] = []
    dernier = None
    for p, rot in zip(pages, rots):
        cle = (p.largeur, p.hauteur, p.format_papier, p.paysage, rot)
        if groupes and cle == dernier:
            groupes[-1][0].append(p)
        else:
            groupes.append(([p], rot))
        dernier = cle
    return groupes


def envoyer_brut(imprimante: str, donnees: bytes, titre: str = "Étiquettes") -> None:
    """Envoie des données déjà dans le langage de l'imprimante (TSPL…) sans passer par le pilote."""
    ok, raison = disponible()
    if not ok:
        raise ErreurImpression(raison)
    if not imprimante:
        raise ErreurImpression("Aucune imprimante sélectionnée.")
    if sys.platform == "win32":
        import win32print
        h = win32print.OpenPrinter(imprimante)
        try:
            win32print.StartDocPrinter(h, 1, (titre, None, "RAW"))
            try:
                win32print.StartPagePrinter(h)
                win32print.WritePrinter(h, donnees)
                win32print.EndPagePrinter(h)
            finally:
                win32print.EndDocPrinter(h)
        finally:
            win32print.ClosePrinter(h)
        return
    with tempfile.NamedTemporaryFile(prefix="etiquettes_", suffix=".prn", delete=False) as f:
        f.write(donnees)
        chemin = f.name
    try:
        r = subprocess.run(["lp", "-d", imprimante, "-o", "raw", "-t", titre, chemin],
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise ErreurImpression(f"Échec de l'envoi à « {imprimante} » : {(r.stderr or r.stdout).strip()}")
    finally:
        Path(chemin).unlink(missing_ok=True)


def travail_en_attente(imprimante: str, titre: str) -> bool | None:
    """Le travail ``titre`` est-il encore dans la file de l'imprimante ? (None : impossible de le savoir)

    La file se vide quand les données sont transmises : l'imprimante peut encore finir son tampon.
    """
    if sys.platform != "win32":
        return None
    import win32print
    try:
        h = win32print.OpenPrinter(imprimante)
        try:
            travaux = win32print.EnumJobs(h, 0, 999, 1)
        finally:
            win32print.ClosePrinter(h)
    except Exception:  # noqa: BLE001 — pywintypes.error : file inaccessible
        return None
    return any(t.get("pDocument") == titre and not t.get("Status", 0) & _JOB_FINI for t in travaux)


def imprimer(pages: list[Page], imprimante: str, copies: int = 1, rotation=False,
             titre: str = "Étiquettes") -> list[str]:
    """Envoie les pages à l'imprimante. Retourne la liste des avertissements (format refusé…)."""
    if not pages:
        raise ErreurImpression("Rien à imprimer.")
    if not imprimante:
        raise ErreurImpression("Aucune imprimante sélectionnée.")
    copies = max(1, int(copies))
    ok, raison = disponible()
    if not ok:
        raise ErreurImpression(raison)
    if sys.platform == "win32":
        return _imprimer_windows(pages, imprimante, copies, rotation, titre)
    return _imprimer_cups(pages, imprimante, copies, rotation, titre)


# ---------------------------------------------------------------------------
# Windows
# ---------------------------------------------------------------------------
def _devmode_pour(win32print, imprimante: str, page: Page, rotation: bool):
    h = win32print.OpenPrinter(imprimante)
    try:
        dm = win32print.GetPrinter(h, 2)["pDevMode"]
        if dm is None:
            raise ErreurImpression(f"Le pilote de « {imprimante} » ne fournit pas de paramètres (DEVMODE).")
        if page.format_papier in _DMPAPER:
            dm.PaperSize = _DMPAPER[page.format_papier]
            dm.Orientation = _DMORIENT_LANDSCAPE if (page.paysage != rotation) else _DMORIENT_PORTRAIT
            dm.Fields |= _DM_PAPERSIZE | _DM_ORIENTATION
        else:
            l, h_mm = (page.hauteur, page.largeur) if rotation else (page.largeur, page.hauteur)
            dm.PaperSize = _DMPAPER_USER
            dm.PaperWidth = int(round(l * 10))     # dixièmes de mm
            dm.PaperLength = int(round(h_mm * 10))
            dm.Orientation = _DMORIENT_PORTRAIT
            dm.Fields |= _DM_PAPERSIZE | _DM_PAPERWIDTH | _DM_PAPERLENGTH | _DM_ORIENTATION
        win32print.DocumentProperties(0, h, imprimante, dm, dm, _DM_IN_BUFFER | _DM_OUT_BUFFER)
        return dm
    finally:
        win32print.ClosePrinter(h)


def _imprimer_windows(pages: list[Page], imprimante: str, copies: int, rotation_globale, titre: str) -> list[str]:
    import win32gui
    import win32print
    from PIL import ImageWin

    from .rendu_image import rendre_page

    avert: list[str] = []
    total = len(pages)
    numeros = {id(p): i for i, p in enumerate(pages, 1)}
    for groupe, rotation in _grouper(pages, rotations(pages, rotation_globale)):
        p0 = groupe[0]
        dm = _devmode_pour(win32print, imprimante, p0, rotation)
        hdc = win32gui.CreateDC("WINSPOOL", imprimante, dm)
        try:
            dpi_x = win32print.GetDeviceCaps(hdc, _LOGPIXELSX)
            dpi_y = win32print.GetDeviceCaps(hdc, _LOGPIXELSY)
            off_x = win32print.GetDeviceCaps(hdc, _PHYSICALOFFSETX)
            off_y = win32print.GetDeviceCaps(hdc, _PHYSICALOFFSETY)
            papier_l = win32print.GetDeviceCaps(hdc, _PHYSICALWIDTH) / dpi_x * 25.4
            papier_h = win32print.GetDeviceCaps(hdc, _PHYSICALHEIGHT) / dpi_y * 25.4
            l_mm, h_mm = (p0.hauteur, p0.largeur) if rotation else (p0.largeur, p0.hauteur)
            if abs(papier_l - l_mm) > 2 or abs(papier_h - h_mm) > 2:
                avert.append(f"L'imprimante a utilisé un papier de {papier_l:.0f} × {papier_h:.0f} mm au lieu de "
                             f"{l_mm:.0f} × {h_mm:.0f} mm : l'impression reste à 100 %, mais peut être rognée. "
                             "Définissez ce format dans les préférences du pilote ou utilisez l'option de rotation.")
            # placement 1:1 au mm, en compensant la marge non imprimable
            x0, y0 = -off_x, -off_y
            cadre = (x0, y0, x0 + round(l_mm / 25.4 * dpi_x), y0 + round(h_mm / 25.4 * dpi_y))

            def trame(pg, rotation=rotation, dpi_x=dpi_x):
                # résolution de tramage : celle de l'imprimante, plafonnée (mémoire)
                dpi = min(dpi_x, _DPI_MAX)
                while (pg.largeur * pg.hauteur / 645.16) * dpi * dpi > _PIXELS_MAX and dpi > 150:
                    dpi -= 50
                return ImageWin.Dib(rendre_page(pg, dpi, rotation, numeros[id(pg)], total))

            def sortir(dib, hdc=hdc, cadre=cadre) -> None:
                win32print.StartPage(hdc)
                dib.draw(int(hdc), cadre)
                win32print.EndPage(hdc)

            win32print.StartDoc(hdc, (titre, None, None, 0))
            try:
                if len(groupe) == 1 or not p0.format_papier:
                    # étiquettes : chaque page est tramée une seule fois puis répétée (copies non assemblées)
                    for pg in groupe:
                        dib = trame(pg)
                        for _ in range(copies):
                            sortir(dib)
                else:
                    # planches de plusieurs pages : copies assemblées (1-2-3, 1-2-3…)
                    for _ in range(copies):
                        for pg in groupe:
                            sortir(trame(pg))
            finally:
                win32print.EndDoc(hdc)
        finally:
            win32gui.DeleteDC(hdc)
    return avert


# ---------------------------------------------------------------------------
# CUPS (Linux, macOS)
# ---------------------------------------------------------------------------
def commande_cups(pdf: Path, imprimante: str, page: Page, copies: int, rotation: bool, titre: str) -> list[str]:
    if page.format_papier:
        media = page.format_papier
    else:
        l, h = (page.hauteur, page.largeur) if rotation else (page.largeur, page.hauteur)
        media = f"Custom.{l:g}x{h:g}mm"
    return ["lp", "-d", imprimante, "-n", str(copies), "-t", titre,
            "-o", f"media={media}", "-o", "fit-to-page=false", "-o", "print-scaling=none",
            "-o", "scaling=100", "-o", "collate=true", str(pdf)]


def _imprimer_cups(pages: list[Page], imprimante: str, copies: int, rotation_globale, titre: str) -> list[str]:
    avert: list[str] = []
    with tempfile.TemporaryDirectory(prefix="etiquettes_") as tmp:
        for i, (groupe, rotation) in enumerate(_grouper(pages, rotations(pages, rotation_globale)), 1):
            pdf = ecrire_pdf(groupe, Path(tmp) / f"travail_{i}.pdf", titre, rotation=rotation)
            cmd = commande_cups(pdf, imprimante, groupe[0], copies, rotation, titre)
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if r.returncode != 0:
                raise ErreurImpression(f"Échec de l'envoi à « {imprimante} » : {(r.stderr or r.stdout).strip()}")
    return avert
