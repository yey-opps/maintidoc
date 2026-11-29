"""Encodeurs : BGE-M3 (texte) et encodeurs texte-image compatibles CLIP (figures, photos).

Les modèles sont téléchargés depuis Hugging Face au premier lancement puis mis en cache.
`EncodeurTest*` : encodeurs déterministes sans modèle, utilisés uniquement par les tests
automatiques (pytest) pour qu'un clone neuf puisse vérifier le contrôle d'accès sans GPU ni téléchargement.
"""
from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path

import numpy as np
from PIL import Image

from .. import config

# nom court -> (description, licence, dépôt Hugging Face)
ENCODEURS_IMAGE = {
    "st-clip-multilingue": ("sentence-transformers clip-ViT-B-32-multilingual-v1 (texte, 50+ langues) "
                            "+ clip-ViT-B-32 (image)", "Apache 2.0 (poids OpenAI CLIP : MIT)",
                            "sentence-transformers/clip-ViT-B-32-multilingual-v1"),
    "openclip-xlmr-b32": ("OpenCLIP xlm-roberta-base-ViT-B-32, poids laion5b_s13b_b90k", "MIT",
                          "laion/CLIP-ViT-B-32-xlm-roberta-base-laion5B-s13B-b90k"),
}
MODELE_TEXTE = {"bge-m3": ("BAAI/bge-m3", "MIT")}


def _normaliser(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v, dtype=np.float32)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.clip(n, 1e-12, None)


def _ouvrir(img) -> Image.Image:
    if isinstance(img, Image.Image):
        return img.convert("RGB")
    if isinstance(img, (bytes, bytearray)):
        return Image.open(io.BytesIO(img)).convert("RGB")
    return Image.open(Path(img)).convert("RGB")


# ----------------------------------------------------------------------------- texte
class EncodeurTexteBGEM3:
    nom = "bge-m3"
    dim = 1024

    def __init__(self, device: str | None = None, max_len: int = 512):
        from sentence_transformers import SentenceTransformer
        self.device = device or config.device()
        self.modele = SentenceTransformer(MODELE_TEXTE["bge-m3"][0], device=self.device)
        self.modele.max_seq_length = max_len  # passages ≤ 220 mots : 512 jetons suffisent

    def encoder(self, textes: list[str], batch: int = 16) -> np.ndarray:
        return _normaliser(self.modele.encode(textes, batch_size=batch, normalize_embeddings=True,
                                              show_progress_bar=len(textes) > 64))


# ----------------------------------------------------------------------------- images
class EncodeurSTClip:
    nom = "st-clip-multilingue"
    dim = 512

    def __init__(self, device: str | None = None):
        from sentence_transformers import SentenceTransformer
        self.device = device or config.device()
        self.texte = SentenceTransformer("sentence-transformers/clip-ViT-B-32-multilingual-v1", device=self.device)
        self.image = SentenceTransformer("sentence-transformers/clip-ViT-B-32", device=self.device)

    def encoder_textes(self, textes: list[str]) -> np.ndarray:
        return _normaliser(self.texte.encode(textes, batch_size=32, normalize_embeddings=True))

    def encoder_images(self, images: list) -> np.ndarray:
        return _normaliser(self.image.encode([_ouvrir(i) for i in images], batch_size=16, normalize_embeddings=True))


class EncodeurOpenClipXLMR:
    nom = "openclip-xlmr-b32"
    dim = 512

    def __init__(self, device: str | None = None):
        import open_clip
        import torch
        self.torch = torch
        self.device = device or config.device()
        self.modele, _, self.preprocess = open_clip.create_model_and_transforms(
            "xlm-roberta-base-ViT-B-32", pretrained="laion5b_s13b_b90k", device=self.device)
        self.modele.eval()
        self.tokenizer = open_clip.get_tokenizer("xlm-roberta-base-ViT-B-32")

    def encoder_textes(self, textes: list[str]) -> np.ndarray:
        with self.torch.no_grad():
            tok = self.tokenizer(textes).to(self.device)
            return _normaliser(self.modele.encode_text(tok).float().cpu().numpy())

    def encoder_images(self, images: list) -> np.ndarray:
        out = []
        with self.torch.no_grad():
            for k in range(0, len(images), 16):
                lot = self.torch.stack([self.preprocess(_ouvrir(i)) for i in images[k:k + 16]]).to(self.device)
                out.append(self.modele.encode_image(lot).float().cpu().numpy())
        return _normaliser(np.concatenate(out))


# ----------------------------------------------------------------------------- tests
def _hash_vecteur(jetons: list[str], dim: int) -> np.ndarray:
    v = np.zeros(dim, dtype=np.float32)
    for j in jetons:
        h = int(hashlib.md5(j.encode("utf-8")).hexdigest(), 16)
        v[h % dim] += 1.0 if (h >> 64) & 1 else -1.0
    return v


def _jetons(t: str) -> list[str]:
    mots = re.findall(r"[\wÀ-ÿ]+", t.lower())
    return mots + [m[i:i + 4] for m in mots if len(m) > 4 for i in range(len(m) - 3)]


class EncodeurTexteTest:
    """Sac de mots haché (déterministe) : sert uniquement aux tests, pas à l'évaluation."""
    nom = "test-texte"
    dim = 256

    def encoder(self, textes: list[str], batch: int = 0) -> np.ndarray:
        return _normaliser(np.stack([_hash_vecteur(_jetons(t), self.dim) + 1e-6 for t in textes]))


class EncodeurImageTest:
    """Vignette 8×8 + histogramme de couleurs pour les images ; hachage pour le texte. Tests uniquement."""
    nom = "test-image"
    dim = 256

    def encoder_textes(self, textes: list[str]) -> np.ndarray:
        return _normaliser(np.stack([_hash_vecteur(_jetons(t), self.dim) + 1e-6 for t in textes]))

    def encoder_images(self, images: list) -> np.ndarray:
        vecs = []
        for i in images:
            im = _ouvrir(i)
            vig = np.asarray(im.convert("L").resize((8, 8)), dtype=np.float32).ravel() / 255.0
            hist = np.concatenate([np.histogram(np.asarray(im)[..., c], bins=64, range=(0, 255))[0]
                                   for c in range(3)]).astype(np.float32)
            hist = hist / max(hist.sum(), 1)
            v = np.concatenate([vig, hist])
            vecs.append(np.pad(v, (0, self.dim - len(v))))
        return _normaliser(np.stack(vecs) - 0.01)


def encodeur_texte(nom: str | None = None):
    nom = nom or config.ENCODEUR_TEXTE
    if nom == "bge-m3":
        return EncodeurTexteBGEM3()
    if nom == "test":
        return EncodeurTexteTest()
    raise ValueError(f"encodeur texte inconnu : {nom}")


def encodeur_image(nom: str | None = None):
    nom = nom or config.encodeur_image_actif()
    if nom == "st-clip-multilingue":
        return EncodeurSTClip()
    if nom == "openclip-xlmr-b32":
        return EncodeurOpenClipXLMR()
    if nom == "test":
        return EncodeurImageTest()
    raise ValueError(f"encodeur image inconnu : {nom} (choix : {list(ENCODEURS_IMAGE)})")
