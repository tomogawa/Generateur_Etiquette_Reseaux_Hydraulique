"""Registre local des identifiants QR : garantit qu'un identifiant n'est attribué qu'une fois.

Fichier : ``~/.etiquettes_hydrauliques/registre_qr.json``

    {"compteurs": {"RH-": 12},
     "ids": {"RH-00012": {"nom": "Acide sulfurique", "contenu": "...", "date": "2026-12-15 10:40"}}}

Pour partager le registre entre plusieurs postes, définissez la variable
d'environnement ``ETIQUETTES_REGISTRE`` vers un fichier sur un partage réseau.
"""
from __future__ import annotations

import csv
import json
import os
import random
import re
import shutil
import socket
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .modele import USER_DIR, Etiquette, cellule_sure

PREFIXE_DEFAUT = "RH-"
CHIFFRES = 5


def chemin_registre() -> Path:
    env = os.environ.get("ETIQUETTES_REGISTRE")
    return Path(env) if env else USER_DIR / "registre_qr.json"


class RegistreOccupe(RuntimeError):
    pass


_verrou_local = threading.Lock()   # threads d'un même poste (interface + tâche de fond)
VERROU_DELAI_S = 15.0              # attente maxi d'un verrou tenu par un autre poste
VERROU_PERIME_S = 60.0             # verrou abandonné (poste planté) : repris après ce délai


@contextmanager
def _verrou():
    """Verrou exclusif inter-postes : fichier ``<registre>.lock`` créé de façon atomique (O_EXCL).

    Fonctionne aussi sur un partage réseau (SMB/NFS), contrairement aux verrous de fichier
    du système. Un verrou plus vieux que ``VERROU_PERIME_S`` est considéré comme abandonné.
    """
    chemin = chemin_registre().with_suffix(".lock")
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with _verrou_local:
        debut, refus = time.monotonic(), 0
        while True:
            try:
                fd = os.open(chemin, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, f"{socket.gethostname()} {os.getpid()} {datetime.now():%Y-%m-%d %H:%M:%S}".encode())
                os.close(fd)
                break
            except PermissionError:
                # Windows : le verrou qu'un autre poste vient de supprimer refuse un instant d'être recréé.
                refus += 1
                if refus > 20:  # environ 2 s : c'est un vrai défaut de droits sur le dossier
                    raise
                time.sleep(0.05 + random.random() * 0.1)
            except FileExistsError:
                try:
                    if time.time() - chemin.stat().st_mtime > VERROU_PERIME_S:
                        chemin.unlink(missing_ok=True)
                        continue
                except OSError:
                    continue
                if time.monotonic() - debut > VERROU_DELAI_S:
                    try:
                        qui = chemin.read_text(errors="replace")
                    except OSError:
                        qui = "?"
                    raise RegistreOccupe(f"Registre QR occupé par un autre poste ({qui}). "
                                         "Réessayez dans un instant.") from None
                time.sleep(0.05 + random.random() * 0.1)
        try:
            yield
        finally:
            chemin.unlink(missing_ok=True)


def _lire() -> dict:
    p = chemin_registre()
    try:
        d = json.loads(p.read_text("utf-8"))
    except FileNotFoundError:
        return {"compteurs": {}, "ids": {}}
    except (OSError, json.JSONDecodeError) as exc:
        # Ne jamais repartir de zéro en silence : ce serait redistribuer des identifiants déjà posés.
        raise RuntimeError(f"Registre QR illisible ({p}) : {exc}. Restaurez-le depuis la copie "
                           f"{p.with_suffix('.bak')} avant de continuer.") from exc
    d.setdefault("compteurs", {})
    d.setdefault("ids", {})
    return d


def _ecrire(d: dict) -> None:
    p = chemin_registre()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f"{p.stem}.{socket.gethostname()}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)  # remplacement atomique : jamais de registre à moitié écrit
    try:
        shutil.copy2(p, p.with_suffix(".bak"))  # copie de secours de la dernière version valide
    except OSError:
        pass


def nettoyer_prefixe(prefixe: str) -> str:
    p = re.sub(r"[^A-Za-z0-9_.\-/]", "", prefixe.strip().upper())
    return p or PREFIXE_DEFAUT


def reserver(n: int = 1, prefixe: str = PREFIXE_DEFAUT, nom: str | list[str] = "",
             exclus: set[str] | None = None) -> list[str]:
    """Réserve ``n`` nouveaux identifiants consécutifs (ex. RH-00013, RH-00014), en une seule
    opération verrouillée : deux postes ne peuvent jamais obtenir le même identifiant.

    ``nom`` : un libellé commun ou une liste d'un libellé par identifiant.
    """
    if n <= 0:
        return []
    prefixe = nettoyer_prefixe(prefixe)
    exclus = exclus or set()
    noms = nom if isinstance(nom, list) else [nom] * n
    with _verrou():
        d = _lire()
        k = int(d["compteurs"].get(prefixe, 0))
        date = datetime.now().strftime("%Y-%m-%d %H:%M")
        ids: list[str] = []
        while len(ids) < n:
            k += 1
            ident = f"{prefixe}{k:0{CHIFFRES}d}"
            if ident in d["ids"] or ident in exclus:
                continue
            d["ids"][ident] = {"nom": noms[len(ids)], "contenu": "", "date": date, "statut": "réservé",
                               "poste": socket.gethostname()}
            ids.append(ident)
        d["compteurs"][prefixe] = k
        _ecrire(d)
    return ids


def info(ident: str) -> dict | None:
    try:
        return _lire()["ids"].get(ident)
    except RuntimeError:
        return None


def conflit(e: Etiquette) -> str | None:
    """Message si l'identifiant est déjà pris par un AUTRE fluide/équipement.

    - identifiant seulement réservé : conflit si le nom noté à la réservation est différent
      (une réservation faite pour cette étiquette n'est pas un conflit) ;
    - identifiant déjà imprimé : conflit si l'étiquette imprimée était différente.
    """
    if not e.identifiant:
        return None
    i = info(e.identifiant)
    if not i:
        return None
    if i.get("statut") == "imprimé" and i.get("signature"):
        autre = i["signature"] if i["signature"] != e.signature else None
    else:
        nom = i.get("nom", "")
        autre = nom if nom and nom not in (e.nom, e.libelle) else None
    if autre:
        return f"L'identifiant {e.identifiant} est déjà attribué à « {autre} » ({i.get('date', '')})."
    return None


def doublons(etiquettes: list[Etiquette]) -> list[str]:
    """Identifiants utilisés par plusieurs lignes différentes de la liste."""
    vus: dict[str, str] = {}
    out = []
    for e in etiquettes:
        if not e.avec_qr or not e.identifiant:
            continue
        if e.identifiant in vus and vus[e.identifiant] != e.signature:
            out.append(e.identifiant)
        vus.setdefault(e.identifiant, e.signature)
    return sorted(set(out))


def enregistrer(etiquettes: list[Etiquette]) -> None:
    """Consigne les identifiants réellement imprimés (avec leur contenu encodé)."""
    a_noter = [e for e in etiquettes if e.avec_qr and e.identifiant]
    if not a_noter:
        return
    with _verrou():
        d = _lire()
        date = datetime.now().strftime("%Y-%m-%d %H:%M")
        for e in a_noter:
            d["ids"][e.identifiant] = {"nom": e.nom, "signature": e.signature, "contenu": e.donnees_qr(),
                                       "legende": e.legende, "date": date, "statut": "imprimé",
                                       "poste": socket.gethostname()}
        _ecrire(d)


def exporter_csv(chemin: str | Path) -> Path:
    """Export du registre complet (pour import en GMAO par exemple)."""
    chemin = Path(chemin)
    with chemin.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["identifiant", "nom", "contenu_qr", "legende", "statut", "date", "poste"])
        for ident, i in sorted(_lire()["ids"].items()):
            w.writerow([cellule_sure(v) for v in (ident, i.get("nom", ""), i.get("contenu", ""), i.get("legende", ""),
                                                  i.get("statut", ""), i.get("date", ""), i.get("poste", ""))])
    return chemin
