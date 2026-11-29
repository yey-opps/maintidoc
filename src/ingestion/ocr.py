"""OCR local des documents scannés. Deux moteurs comparés par scripts/benchmark_ocr.py."""
from __future__ import annotations

import io
import re
from functools import lru_cache

from PIL import Image

MOTEURS = ("tesseract", "easyocr")
LICENCES = {"tesseract": "Apache 2.0", "easyocr": "Apache 2.0"}


def _post(texte: str) -> str:
    texte = texte.replace("\u00ad", "")
    texte = re.sub(r"-\n(\w)", r"\1", texte)          # césures
    texte = re.sub(r"[ \t]+", " ", texte)
    texte = re.sub(r"\n{3,}", "\n\n", texte)
    return texte.strip()


class OcrTesseract:
    nom = "tesseract"

    def __init__(self, langue: str = "fra"):
        import os
        import shutil
        import pytesseract
        from .. import config
        # Windows : l'installateur ne met pas toujours Tesseract dans le PATH
        cmd = config.TESSERACT_CMD or shutil.which("tesseract") or next(
            (p for p in (r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                         r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe") if os.path.exists(p)), None)
        if cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd
        self._pt = pytesseract
        self.langue = langue
        try:
            langues = pytesseract.get_languages(config="")
        except Exception:
            langues = []
        if langues and langue not in langues:
            raise RuntimeError(f"langue « {langue} » absente de Tesseract (installée : {', '.join(langues)})")
        try:
            self.version = str(pytesseract.get_tesseract_version())
        except Exception as e:  # pragma: no cover
            raise RuntimeError("Tesseract n'est pas installé ou pas dans le PATH "
                               "(voir README, section OCR).") from e

    def lire(self, png: bytes) -> str:
        img = Image.open(io.BytesIO(png)).convert("L")
        return _post(self._pt.image_to_string(img, lang=self.langue, config="--psm 3"))


class OcrEasy:
    nom = "easyocr"

    def __init__(self, gpu: bool = False):
        import easyocr
        self.version = easyocr.__version__
        self._reader = easyocr.Reader(["fr"], gpu=gpu, verbose=False)

    COTE_MAX = 1800  # px : limite la mémoire du détecteur CRAFT (≈ 1,3 Go à 300 dpi pleine page)

    def lire(self, png: bytes) -> str:
        import numpy as np
        im = Image.open(io.BytesIO(png)).convert("RGB")
        if max(im.size) > self.COTE_MAX:
            r = self.COTE_MAX / max(im.size)
            im = im.resize((int(im.width * r), int(im.height * r)), Image.LANCZOS)
        res = self._reader.readtext(np.array(im), detail=1, paragraph=False,
                                    canvas_size=self.COTE_MAX, mag_ratio=1.0, batch_size=4)
        # regroupement en lignes (ordre de lecture) à partir des boîtes
        boites = sorted(((min(p[1] for p in b), min(p[0] for p in b), max(p[1] for p in b), t) for b, t, _ in res))
        lignes, cur, y_cur, h_cur = [], [], None, None
        for y0, x0, y1, t in boites:
            if y_cur is None or y0 > y_cur + 0.6 * h_cur:
                if cur:
                    lignes.append(" ".join(w for _, w in sorted(cur)))
                cur, y_cur, h_cur = [], y0, max(y1 - y0, 1)
            cur.append((x0, t))
        if cur:
            lignes.append(" ".join(w for _, w in sorted(cur)))
        return _post("\n".join(lignes))


@lru_cache(maxsize=2)
def moteur_ocr(nom: str, gpu: bool = False):
    if nom == "tesseract":
        return OcrTesseract()
    if nom == "easyocr":
        return OcrEasy(gpu=gpu)
    raise ValueError(f"moteur OCR inconnu : {nom} (choix : {MOTEURS})")