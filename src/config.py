"""Configuration centrale de MaintiDoc (lue depuis les variables d'environnement / .env)."""
from __future__ import annotations

import os
from pathlib import Path

try:  # .env optionnel
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except Exception:  # pragma: no cover
    pass

RACINE = Path(__file__).resolve().parents[1]


def _env(nom: str, defaut: str = "") -> str:
    v = os.getenv(nom)
    return defaut if v is None or v.strip() == "" else v.strip()


# --- chemins -----------------------------------------------------------------
CORPUS = Path(_env("CORPUS_DIR", str(RACINE / "corpus")))
DONNEES = Path(_env("DATA_DIR", str(RACINE / "data")))
FICHIER_ELEMENTS = DONNEES / "elements.jsonl"
DOSSIER_FIGURES = DONNEES / "figures"
DOSSIER_PAGES = DONNEES / "pages"
FICHIER_UTILISATEURS = Path(_env("UTILISATEURS_FILE", str(RACINE / "config" / "utilisateurs.yaml")))

# --- Qdrant ------------------------------------------------------------------
QDRANT_URL = _env("QDRANT_URL", "http://localhost:6333")
QDRANT_PATH = _env("QDRANT_PATH", "")  # si renseigné : mode local embarqué (sans Docker)
COLLECTION_TEXTE = _env("COLLECTION_TEXTE", "maintidoc_texte")
COLLECTION_IMAGES = _env("COLLECTION_IMAGES", "maintidoc_images")

# --- modèles -----------------------------------------------------------------
ENCODEUR_TEXTE = _env("ENCODEUR_TEXTE", "bge-m3")
ENCODEUR_IMAGE = _env("ENCODEUR_IMAGE", "")  # vide -> choix du benchmark (data/encodeur_image_retenu.txt)
ENCODEUR_IMAGE_DEFAUT = "st-clip-multilingue"
OCR_MOTEUR = _env("OCR_MOTEUR", "tesseract")
DEVICE = _env("DEVICE", "auto")  # auto | cpu | cuda

# --- recherche ---------------------------------------------------------------
TOP_K_LISTE = int(_env("TOP_K_LISTE", "20"))   # candidats par liste avant fusion
RRF_K = int(_env("RRF_K", "10"))     # rangs de tête privilégiés (listes courtes) ; k=60 comparé dans l'évaluation
POIDS_TEXTE = float(_env("POIDS_TEXTE", "1.0"))
POIDS_IMAGE_TEXTE = float(_env("POIDS_IMAGE_TEXTE", "0.5"))
POIDS_PHOTO = float(_env("POIDS_PHOTO", "1.0"))

# --- stockage distant (PostgreSQL + MinIO, lancés par docker-compose) ---------
STOCKAGE_DISTANT = _env("STOCKAGE_DISTANT", "1") == "1"
_PG = (_env("POSTGRES_USER", "maintidoc"), _env("POSTGRES_PASSWORD"), _env("POSTGRES_HOST", "localhost"),
       _env("POSTGRES_PORT", "5432"), _env("POSTGRES_DB", "maintidoc"))
POSTGRES_DSN = _env("POSTGRES_DSN", f"postgresql://{_PG[0]}:{_PG[1]}@{_PG[2]}:{_PG[3]}/{_PG[4]}" if _PG[1] else "")
MINIO_ENDPOINT = _env("MINIO_ENDPOINT", "localhost:9000")
MINIO_ACCESS_KEY = _env("MINIO_ACCESS_KEY", _env("MINIO_ROOT_USER"))
MINIO_SECRET_KEY = _env("MINIO_SECRET_KEY", _env("MINIO_ROOT_PASSWORD"))
MINIO_BUCKET = _env("MINIO_BUCKET", "maintidoc")
TESSERACT_CMD = _env("TESSERACT_CMD", "")


def encodeur_image_actif() -> str:
    """ENCODEUR_IMAGE si défini, sinon le modèle retenu par le benchmark, sinon le défaut."""
    if ENCODEUR_IMAGE:
        return ENCODEUR_IMAGE
    f = DONNEES / "encodeur_image_retenu.txt"
    if f.exists() and f.read_text(encoding="utf-8").strip():
        return f.read_text(encoding="utf-8").strip()
    return ENCODEUR_IMAGE_DEFAUT


def device() -> str:
    if DEVICE != "auto":
        return DEVICE
    try:
        import torch
        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"
