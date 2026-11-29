"""Indexation : éléments → vecteurs texte (BGE-M3) et image (CLIP) → Qdrant."""
from __future__ import annotations

import logging
import time

from .. import config
from ..ingestion.elements import Element
from .qdrant_store import MagasinVectoriel

log = logging.getLogger("maintidoc.indexation")


def elements_texte(elements: list[Element]) -> list[Element]:
    return [e for e in elements if e.texte_index.strip()]


def elements_image(elements: list[Element]) -> list[Element]:
    return [e for e in elements if e.est_visuel and e.image]


def indexer_tout(elements: list[Element], magasin: MagasinVectoriel, enc_texte, enc_image) -> dict:
    stats = {}
    magasin.creer(enc_texte.dim, enc_image.dim, reinitialiser=True)

    et = elements_texte(elements)
    t0 = time.perf_counter()
    vt = enc_texte.encoder([e.texte_index for e in et])
    magasin.indexer(magasin.col_texte, et, vt)
    stats["index_texte"] = {"elements": len(et), "secondes": round(time.perf_counter() - t0, 1),
                            "modele": enc_texte.nom, "dim": enc_texte.dim}

    ei = elements_image(elements)
    t0 = time.perf_counter()
    vi = enc_image.encoder_images([config.RACINE / e.image for e in ei])
    magasin.indexer(magasin.col_images, ei, vi)
    stats["index_images"] = {"elements": len(ei), "secondes": round(time.perf_counter() - t0, 1),
                             "modele": enc_image.nom, "dim": enc_image.dim}
    return stats
