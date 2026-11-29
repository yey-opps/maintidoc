"""Relance toute l'ingestion et l'indexation depuis le dossier du corpus.

    python scripts/ingest.py --corpus corpus/
    python scripts/ingest.py --corpus corpus/ --documents manuel_ge_a,photo_panneau_ge_a   # essai rapide
    python scripts/ingest.py --corpus corpus/ --sans-index                                 # extraction seule

Étapes : inventaire → extraction PyMuPDF / OCR → éléments + métadonnées (data/elements.jsonl, figures PNG)
→ MinIO + PostgreSQL (si disponibles) → embeddings BGE-M3 et CLIP → Qdrant.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
sys.stdout.reconfigure(encoding="utf-8")

from src import config  # noqa: E402
from src.ingestion.pipeline import ingerer_corpus  # noqa: E402
from src.ingestion.stockage import StockageDistant  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", default=str(config.CORPUS))
    ap.add_argument("--documents", default="", help="liste de document_id séparés par des virgules")
    ap.add_argument("--limite", type=int, default=0, help="n'ingérer que les N premiers documents")
    ap.add_argument("--ocr", default=config.OCR_MOTEUR, help="tesseract (retenu) ou easyocr")
    ap.add_argument("--encodeurs", default="", help="'test' = encodeurs sans modèle (tests uniquement)")
    ap.add_argument("--sans-index", action="store_true", help="extraction seule, sans embeddings ni Qdrant")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for bruyant in ("httpx", "sentence_transformers", "urllib3", "PIL"):
        logging.getLogger(bruyant).setLevel(logging.WARNING)

    config.CORPUS = Path(args.corpus).resolve()
    t0 = time.perf_counter()
    docs = [d for d in args.documents.split(",") if d.strip()] or None
    elements, stats = ingerer_corpus(config.CORPUS, ocr_nom=args.ocr, limite=args.limite or None, documents=docs)
    stats["secondes_extraction"] = round(time.perf_counter() - t0, 1)
    print(f"\n{stats['elements']} éléments extraits de {stats['documents']} documents "
          f"en {stats['secondes_extraction']} s → {config.FICHIER_ELEMENTS.relative_to(RACINE)}")

    # --- conservation des originaux et des métadonnées (MinIO + PostgreSQL)
    distant = StockageDistant()
    if distant.actif:
        uris = {}
        for f in sorted({e.source for e in elements}):
            distant.deposer_fichier(RACINE / f, "originaux/" + f.split("corpus/", 1)[-1])
        for e in elements:
            if not e.image:
                continue
            if e.type_element == "photo":   # la photo est elle-même un original
                cle = "originaux/" + e.image.split("corpus/", 1)[-1]
            else:                            # figure ou page scannée extraite
                cle = f"elements/{e.document_id}/{Path(e.image).name}"
            uris[e.element_id] = distant.deposer_fichier(RACINE / e.image, cle)
        if not docs and not args.limite:
            distant.vider()                  # ingestion complète : on repart d'une table propre
        distant.enregistrer_elements(elements, uris)
    stats["stockage_distant"] = distant.etat()
    print(f"Stockage : fichiers locaux + {distant.etat()}")

    if not args.sans_index:
        from src.indexation.encodeurs import encodeur_image, encodeur_texte
        from src.indexation.indexer import indexer_tout
        from src.indexation.qdrant_store import MagasinVectoriel, client_qdrant
        t1 = time.perf_counter()
        enc_t = encodeur_texte("test" if args.encodeurs == "test" else None)
        enc_i = encodeur_image("test" if args.encodeurs == "test" else None)
        stats["secondes_chargement_modeles"] = round(time.perf_counter() - t1, 1)
        print(f"Modèles : texte={enc_t.nom}, image={enc_i.nom} (device={config.device()}) "
              f"chargés en {stats['secondes_chargement_modeles']} s")
        magasin = MagasinVectoriel(client_qdrant())
        stats.update(indexer_tout(elements, magasin, enc_t, enc_i))
        it, ii = stats["index_texte"], stats["index_images"]
        print(f"Index texte  : {it['elements']} éléments en {it['secondes']} s ({magasin.col_texte}, dim {it['dim']})")
        print(f"Index images : {ii['elements']} éléments en {ii['secondes']} s ({magasin.col_images}, dim {ii['dim']})")
    stats["secondes_total"] = round(time.perf_counter() - t0, 1)
    stats["device"] = config.device()
    (config.DONNEES / "ingestion_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Terminé en {stats['secondes_total']} s (détail : data/ingestion_stats.json)")


if __name__ == "__main__":
    main()
