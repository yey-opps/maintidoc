"""Fixtures : un index Qdrant en mémoire construit à partir du vrai corpus.

Les tests utilisent des encodeurs déterministes sans modèle (sac de mots haché, vignettes d'images) :
ils vérifient le contrôle d'accès, pas la qualité de la recherche. Ils tournent sans GPU, sans Docker
et sans téléchargement, et n'écrasent pas data/ (dossier temporaire).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from src import config  # noqa: E402

DOCS_TEST = [
    # famille_1 — groupes électrogènes
    "manuel_ge_a", "codes_alarme_ge_a", "proc_vidange_ge_a_v2", "schema_electrique_ge_a", "photo_panneau_ge_a",
    # famille_2 — onduleurs
    "manuel_ups_a", "codes_alarme_ups_b", "proc_bypass_ups_a_v1", "proc_bypass_ups_a_v2",
    "photo_ecran_alarme_ups_b", "photo_batteries_ups_b",
    # réservé aux responsables
    "note_service_onduleurs_piegee",
]


class OcrTest:
    """OCR factice : renvoie le texte d'origine (eval/ocr_verite) pour ne pas dépendre de Tesseract."""
    nom = "test"

    def __init__(self):
        self._pages = sorted((RACINE / "eval" / "ocr_verite").glob("*.txt"))
        self._i = 0

    def lire(self, png: bytes) -> str:
        t = self._pages[self._i % len(self._pages)].read_text(encoding="utf-8")
        self._i += 1
        return t


@pytest.fixture(scope="session")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("data")
    sauvegarde = (config.DONNEES, config.FICHIER_ELEMENTS, config.DOSSIER_FIGURES, config.DOSSIER_PAGES)
    config.DONNEES = tmp
    config.FICHIER_ELEMENTS = tmp / "elements.jsonl"
    config.DOSSIER_FIGURES = tmp / "figures"
    config.DOSSIER_PAGES = tmp / "pages"

    from src.acces import Annuaire, GardeDocuments
    from src.indexation.encodeurs import EncodeurImageTest, EncodeurTexteTest
    from src.indexation.indexer import indexer_tout
    from src.indexation.qdrant_store import MagasinVectoriel, client_qdrant
    from src.ingestion.pipeline import ingerer_corpus
    from src.recherche.acces_fichiers import ServiceFichiers
    from src.recherche.moteur import MoteurRecherche

    elements, _ = ingerer_corpus(config.CORPUS, documents=DOCS_TEST, ocr=OcrTest())
    magasin = MagasinVectoriel(client_qdrant(memoire=True), "test_texte", "test_images")
    enc_t, enc_i = EncodeurTexteTest(), EncodeurImageTest()
    indexer_tout(elements, magasin, enc_t, enc_i)
    annuaire = Annuaire()
    garde = GardeDocuments(annuaire)
    yield {
        "elements": elements, "magasin": magasin, "annuaire": annuaire, "garde": garde,
        "moteur": MoteurRecherche(magasin, enc_t, enc_i, annuaire),
        "fichiers": ServiceFichiers(garde),
    }
    config.DONNEES, config.FICHIER_ELEMENTS, config.DOSSIER_FIGURES, config.DOSSIER_PAGES = sauvegarde
