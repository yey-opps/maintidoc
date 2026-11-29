"""Ouverture protégée des pages et des images citées : les droits sont revérifiés à chaque ouverture."""
from __future__ import annotations

from pathlib import Path

from .. import config
from ..acces import AccesRefuse, GardeDocuments
from ..ingestion.extraction import rendre_page
from ..ingestion.stockage import lire_elements


class ServiceFichiers:
    def __init__(self, garde: GardeDocuments):
        self.garde = garde
        self._elements = {e.element_id: e for e in lire_elements()}

    def page_png(self, utilisateur: str, document_id: str, page: int) -> bytes:
        doc = self.garde.verifier(utilisateur, document_id)        # AccesRefuse si interdit
        if doc.est_image:
            return (config.CORPUS / doc.fichier).read_bytes()
        if not 1 <= page <= doc.nb_pages:
            raise ValueError(f"page {page} hors du document ({doc.nb_pages} pages)")
        cache = config.DOSSIER_PAGES / document_id / f"p{page}.png"
        if not cache.exists():
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_bytes(rendre_page(config.CORPUS / doc.fichier, page))
        return cache.read_bytes()

    def image_element(self, utilisateur: str, element_id: str) -> bytes:
        e = self._elements.get(element_id)
        if e is None:
            # même réponse que pour un refus : on ne révèle pas l'existence d'un élément
            raise AccesRefuse(f"élément introuvable ou interdit : {element_id}")
        self.garde.verifier(utilisateur, e.document_id)
        if not e.image:
            raise ValueError(f"{element_id} n'a pas d'image")
        return Path(config.RACINE / e.image).read_bytes()
