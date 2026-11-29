"""Extraction PyMuPDF : texte structuré, tableaux et figures d'un PDF natif.

Découpage retenu (justification détaillée dans le rapport) :
- un passage ne traverse jamais une page : la page est l'unité de citation ;
- les passages suivent les titres de section (structure du document) ;
- taille cible 40 à 220 mots (≈ 60 à 330 jetons) : assez pour porter une idée complète,
  assez court pour une citation précise ; découpage aux frontières de paragraphe, sans chevauchement,
  mais chaque passage reçoit un en-tête de contexte (document, équipement, section) avant l'encodage ;
- un tableau est un élément à part (≤ 8 lignes de données), sinon des groupes de 4 lignes
  qui répètent l'en-tête et la légende (tables de codes d'alarme : une recherche « A12 » tombe sur la bonne ligne) ;
- une figure est enregistrée en PNG (150 dpi) avec sa légende, sa page et sa position.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

MARGE_HAUT = 42.0   # bandeau d'en-tête des documents du corpus
MARGE_BAS = 42.0    # pied de page (mention « document synthétique », numéro de page)
TAILLE_TITRE = 11.0
MOTS_MIN = 40
MOTS_MAX = 220
LIGNES_TABLEAU_MAX = 8
LIGNES_PAR_GROUPE = 4

RE_LEGENDE = re.compile(r"^(Figure|Tableau)\s+([A-Z]?\.?\d+(?:\.\d+)?)\s*[—–-]", re.I)


@dataclass
class Bloc:
    texte: str
    bbox: tuple[float, float, float, float]
    taille: float
    gras: bool

    @property
    def nb_mots(self) -> int:
        return len(self.texte.split())


@dataclass
class PassageBrut:
    page: int
    section: str
    texte: str


@dataclass
class TableauBrut:
    page: int
    section: str
    legende: str
    entete: list[str]
    lignes: list[list[str]]
    bbox: tuple
    partie: int = 0


@dataclass
class FigureBrute:
    page: int
    section: str
    legende: str
    bbox: tuple
    png: bytes


def _nettoyer(t: str) -> str:
    t = t.replace("­", "").replace("\xa0", " ")
    return re.sub(r"[ \t]+", " ", re.sub(r"\s*\n\s*", " ", t)).strip()


def _dans(bbox, zone, tol=2.0) -> bool:
    cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    return zone[0] - tol <= cx <= zone[2] + tol and zone[1] - tol <= cy <= zone[3] + tol


def reference_depuis_legende(legende: str) -> str:
    m = RE_LEGENDE.match(legende or "")
    if not m:
        return ""
    return ("fig " if m.group(1).lower().startswith("f") else "tableau ") + m.group(2)


def _blocs_texte(page: pymupdf.Page) -> list[Bloc]:
    h = page.rect.height
    blocs = []
    for b in page.get_text("dict")["blocks"]:
        if b.get("type") != 0:
            continue
        x0, y0, x1, y1 = b["bbox"]
        if y1 < MARGE_HAUT or y0 > h - MARGE_BAS:
            continue
        spans = [s for l in b["lines"] for s in l["spans"] if s["text"].strip()]
        if not spans:
            continue
        texte = _nettoyer(" ".join("".join(s["text"] for s in l["spans"]) for l in b["lines"]))
        taille = max(s["size"] for s in spans)
        gras = any("Bold" in s["font"] or (s["flags"] & 16) for s in spans)
        blocs.append(Bloc(texte, tuple(b["bbox"]), taille, gras))
    blocs.sort(key=lambda b: (round(b.bbox[1]), b.bbox[0]))
    return blocs


def _tableaux(page: pymupdf.Page):
    res = []
    try:
        trouves = page.find_tables().tables
    except Exception:
        return res
    for t in trouves:
        if t.row_count < 2 or t.col_count < 2:
            continue  # encadrés « ATTENTION / NOTE » : traités comme du texte
        lignes = [[_nettoyer(c or "") for c in r] for r in t.extract()]
        lignes = [r for r in lignes if any(r)]
        if len(lignes) >= 2:
            res.append((tuple(t.bbox), lignes))
    return res


def extraire_pdf(chemin: Path, dpi_figure: int = 150):
    """Retourne (passages, tableaux, figures) d'un PDF natif."""
    doc = pymupdf.open(chemin)
    passages: list[PassageBrut] = []
    tableaux: list[TableauBrut] = []
    figures: list[FigureBrute] = []
    section = ""
    for i, page in enumerate(doc):
        num = i + 1
        tabs = _tableaux(page)
        imgs = [tuple(info["bbox"]) for info in page.get_image_info()
                if (info["bbox"][2] - info["bbox"][0]) > 40 and (info["bbox"][3] - info["bbox"][1]) > 40]
        blocs = _blocs_texte(page)

        legendes_tab: dict[int, str] = {}
        legendes_fig: dict[int, str] = {}
        restants: list[Bloc] = []
        for b in blocs:
            if any(_dans(b.bbox, tb) for tb, _ in tabs):
                continue
            m = RE_LEGENDE.match(b.texte)
            if m and b.taille < TAILLE_TITRE:
                if m.group(1).lower().startswith("f"):
                    # légende de figure : image juste au-dessus
                    cands = [(b.bbox[1] - im[3], k) for k, im in enumerate(imgs) if -5 <= b.bbox[1] - im[3] <= 45]
                    if cands:
                        legendes_fig[min(cands)[1]] = b.texte
                        continue
                else:
                    cands = [(tb[1] - b.bbox[3], k) for k, (tb, _) in enumerate(tabs) if -5 <= tb[1] - b.bbox[3] <= 45]
                    if cands:
                        legendes_tab[min(cands)[1]] = b.texte
                        continue
            restants.append(b)

        # --- passages, en suivant les titres de section
        courant: list[str] = []
        sec_courante = section

        def vider():
            nonlocal courant
            texte = " ".join(courant).strip()
            if texte:
                passages.extend(PassageBrut(num, sec_courante, t) for t in _scinder(texte))
            courant = []

        for b in restants:
            est_titre = b.taille >= TAILLE_TITRE and b.nb_mots <= 14
            if est_titre:
                if sum(len(c.split()) for c in courant) >= MOTS_MIN:
                    vider()
                    sec_courante = b.texte
                elif not courant:
                    sec_courante = b.texte
                else:
                    courant.append(b.texte + " :")
                section = b.texte
                continue
            courant.append(b.texte)
            if sum(len(c.split()) for c in courant) >= MOTS_MAX:
                vider()
        vider()

        # --- tableaux
        for k, (tb, lignes) in enumerate(tabs):
            entete, donnees = lignes[0], lignes[1:]
            leg = legendes_tab.get(k, "")
            if len(donnees) <= LIGNES_TABLEAU_MAX:
                groupes = [donnees]
            else:
                groupes = [donnees[j:j + LIGNES_PAR_GROUPE] for j in range(0, len(donnees), LIGNES_PAR_GROUPE)]
            for p, g in enumerate(groupes):
                tableaux.append(TableauBrut(num, section, leg, entete, g, tb, p if len(groupes) > 1 else 0))

        # --- figures
        for k, im in enumerate(imgs):
            pix = page.get_pixmap(clip=pymupdf.Rect(im), dpi=dpi_figure)
            figures.append(FigureBrute(num, section, legendes_fig.get(k, ""), im, pix.tobytes("png")))
    doc.close()
    return passages, tableaux, figures


def _scinder(texte: str) -> list[str]:
    """Coupe un texte trop long en morceaux de ≤ MOTS_MAX mots, aux fins de phrase."""
    mots = texte.split()
    if len(mots) <= MOTS_MAX:
        return [texte]
    phrases = re.split(r"(?<=[.!?;:])\s+", texte)
    morceaux, cur = [], []
    for ph in phrases:
        if cur and len(" ".join(cur + [ph]).split()) > MOTS_MAX:
            morceaux.append(" ".join(cur))
            cur = []
        cur.append(ph)
    if cur:
        morceaux.append(" ".join(cur))
    return morceaux


def tableau_en_texte(t: TableauBrut) -> tuple[str, str]:
    """(texte lisible, texte pour l'index) : chaque ligne répète les noms de colonnes."""
    lisible = [" | ".join(t.entete)] + [" | ".join(r) for r in t.lignes]
    index = []
    for r in t.lignes:
        index.append(" ; ".join(f"{h}: {v}" for h, v in zip(t.entete, r) if v))
    return "\n".join(lisible), "\n".join(index)


def rendre_page(chemin: Path, page: int, dpi: int = 110) -> bytes:
    doc = pymupdf.open(chemin)
    try:
        return doc[page - 1].get_pixmap(dpi=dpi).tobytes("png")
    finally:
        doc.close()


def pages_scannees_en_images(chemin: Path, dpi: int = 300) -> list[bytes]:
    doc = pymupdf.open(chemin)
    try:
        return [p.get_pixmap(dpi=dpi).tobytes("png") for p in doc]
    finally:
        doc.close()
