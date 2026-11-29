"""Contrôle d'accès.

Principe :
1. les groupes d'un utilisateur viennent de config/utilisateurs.yaml (jamais de la requête) ;
2. la recherche ne peut se faire qu'avec un filtre Qdrant sur `groupes_acces` (pré-filtrage) ;
3. l'ouverture d'une page ou d'une image revérifie les droits à partir de l'inventaire.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from .. import config
from ..ingestion.inventaire import Document, charger_inventaire


class AccesRefuse(PermissionError):
    pass


@dataclass(frozen=True)
class Utilisateur:
    identifiant: str
    nom: str
    groupes: tuple[str, ...]


class Annuaire:
    def __init__(self, fichier: Path | None = None):
        fichier = Path(fichier or config.FICHIER_UTILISATEURS)
        with open(fichier, encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        groupes_connus = set((data.get("groupes") or {}).keys())
        self._u: dict[str, Utilisateur] = {}
        for ident, info in (data.get("utilisateurs") or {}).items():
            gs = tuple(info.get("groupes") or [])
            inconnus = set(gs) - groupes_connus
            if inconnus:
                raise ValueError(f"{ident} : groupes inconnus {inconnus}")
            self._u[ident] = Utilisateur(ident, info.get("nom", ident), gs)

    def utilisateur(self, identifiant: str) -> Utilisateur:
        u = self._u.get((identifiant or "").strip())
        if u is None or not u.groupes:
            raise AccesRefuse(f"utilisateur inconnu ou sans groupe : {identifiant!r}")
        return u

    def identifiants(self) -> list[str]:
        return list(self._u)


class GardeDocuments:
    """Vérifie l'accès à un document à partir de l'inventaire (source de vérité côté serveur)."""

    def __init__(self, annuaire: Annuaire, inventaire: dict[str, Document] | None = None):
        self.annuaire = annuaire
        self.inventaire = inventaire or charger_inventaire(config.CORPUS)

    def peut_voir(self, identifiant: str, document_id: str) -> bool:
        try:
            self.verifier(identifiant, document_id)
            return True
        except AccesRefuse:
            return False

    def verifier(self, identifiant: str, document_id: str) -> Document:
        u = self.annuaire.utilisateur(identifiant)
        doc = self.inventaire.get(document_id)
        if doc is None:
            raise AccesRefuse(f"document inconnu : {document_id}")
        if not set(u.groupes) & set(doc.groupes_acces):
            raise AccesRefuse(f"{u.identifiant} n'a pas accès à {document_id}")
        return doc

    def documents_autorises(self, identifiant: str) -> list[str]:
        u = self.annuaire.utilisateur(identifiant)
        return [d.document_id for d in self.inventaire.values() if set(u.groupes) & set(d.groupes_acces)]
