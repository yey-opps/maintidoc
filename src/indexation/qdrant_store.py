"""Stockage vectoriel Qdrant : une collection texte (BGE-M3) et une collection images (CLIP).

Toutes les métadonnées de l'élément sont en charge utile (payload). `groupes_acces` est indexé
pour que le filtre d'accès soit appliqué par Qdrant pendant la recherche (pré-filtrage).
"""
from __future__ import annotations

import logging

import numpy as np
from qdrant_client import QdrantClient, models

from .. import config
from ..ingestion.elements import Element

log = logging.getLogger("maintidoc.qdrant")

CHAMPS_INDEXES = ("groupes_acces", "document_id", "famille", "type_element", "equipement_id")


def client_qdrant(memoire: bool = False) -> QdrantClient:
    if memoire:
        return QdrantClient(":memory:")
    if config.QDRANT_PATH:
        return QdrantClient(path=config.QDRANT_PATH)
    return QdrantClient(url=config.QDRANT_URL, timeout=60)


class MagasinVectoriel:
    def __init__(self, client: QdrantClient, col_texte: str = None, col_images: str = None):
        self.client = client
        self.col_texte = col_texte or config.COLLECTION_TEXTE
        self.col_images = col_images or config.COLLECTION_IMAGES

    # ------------------------------------------------------------------ création
    def creer(self, dim_texte: int, dim_image: int, reinitialiser: bool = True):
        for nom, dim in ((self.col_texte, dim_texte), (self.col_images, dim_image)):
            if reinitialiser and self.client.collection_exists(nom):
                self.client.delete_collection(nom)
            if not self.client.collection_exists(nom):
                self.client.create_collection(
                    nom, vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE))
                import warnings
                with warnings.catch_warnings():  # le mode local ignore les index de payload
                    warnings.simplefilter("ignore")
                    for champ in CHAMPS_INDEXES:
                        try:
                            self.client.create_payload_index(nom, champ, models.PayloadSchemaType.KEYWORD)
                        except Exception:
                            pass

    def indexer(self, collection: str, elements: list[Element], vecteurs: np.ndarray, lot: int = 128):
        assert len(elements) == len(vecteurs)
        for k in range(0, len(elements), lot):
            self.client.upsert(collection, points=[
                models.PointStruct(id=e.point_id, vector=v.tolist(), payload=e.payload())
                for e, v in zip(elements[k:k + lot], vecteurs[k:k + lot])])

    # ------------------------------------------------------------------ recherche
    @staticmethod
    def filtre_groupes(groupes: list[str]) -> models.Filter:
        if not groupes:
            raise ValueError("aucun groupe : recherche interdite")
        return models.Filter(must=[models.FieldCondition(key="groupes_acces", match=models.MatchAny(any=list(groupes)))])

    def chercher(self, collection: str, vecteur: np.ndarray, filtre: models.Filter, limite: int) -> list[dict]:
        """Recherche avec filtre obligatoire : il n'existe pas de chemin de recherche sans filtre."""
        if filtre is None:
            raise ValueError("filtre d'accès obligatoire")
        res = self.client.query_points(collection, query=vecteur.tolist(), query_filter=filtre,
                                       limit=limite, with_payload=True).points
        return [{"score": float(p.score), **p.payload} for p in res]

    def compter(self, collection: str) -> int:
        return self.client.count(collection, exact=True).count
