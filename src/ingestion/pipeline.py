"""Chaîne d'ingestion : inventaire → extraction / OCR → éléments + métadonnées → fichiers."""
from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path

from .. import config
from .elements import Element
from .extraction import (MOTS_MAX, _scinder, extraire_pdf, pages_scannees_en_images,
                         reference_depuis_legende, tableau_en_texte)
from .inventaire import Document, charger_inventaire, verifier_coherence
from .stockage import chemin_relatif, ecrire_elements, enregistrer_figure

log = logging.getLogger("maintidoc.ingestion")


def _base(doc: Document, page: int, type_el: str, eid: str, **kw) -> Element:
    return Element(
        element_id=eid, document_id=doc.document_id, page=page, type_element=type_el,
        version=doc.version, famille=doc.famille, equipement_id=list(doc.equipement_id),
        groupes_acces=list(doc.groupes_acces), type_document=doc.type_document,
        titre_document=doc.titre, usage_test=doc.usage_test, source=f"corpus/{doc.fichier}", **kw)


def entete_contexte(doc: Document, section: str = "") -> str:
    """En-tête ajouté devant chaque élément avant l'encodage (contexte du document)."""
    eq = ", ".join(doc.equipement_id)
    s = f"{doc.titre} [{doc.type_document} · {eq} · {doc.version}]"
    return s + (f" — {section}" if section else "")


def ingerer_pdf_natif(doc: Document, chemin: Path) -> list[Element]:
    passages, tableaux, figures = extraire_pdf(chemin)
    els: list[Element] = []
    cpt: dict[tuple[int, str], int] = {}

    def nid(page, t):
        cpt[(page, t)] = cpt.get((page, t), 0) + 1
        return f"{doc.document_id}:p{page}:{t}{cpt[(page, t)]}"

    for p in passages:
        if len(p.texte.split()) < 4:
            continue
        els.append(_base(doc, p.page, "passage", nid(p.page, "passage"), texte=p.texte,
                         texte_index=entete_contexte(doc, p.section) + "\n" + p.texte, section=p.section))
    for t in tableaux:
        lisible, index = tableau_en_texte(t)
        leg = t.legende + (f" (suite {t.partie + 1})" if t.partie else "")
        els.append(_base(doc, t.page, "tableau", nid(t.page, "tableau"),
                         texte=(leg + "\n" if leg else "") + lisible,
                         texte_index=entete_contexte(doc, t.section) + "\n" + (t.legende + "\n" if t.legende else "") + index,
                         section=t.section, legende=t.legende, reference=reference_depuis_legende(t.legende),
                         bbox=list(t.bbox)))
    for f in figures:
        eid = nid(f.page, "figure")
        img = enregistrer_figure(doc.document_id, eid.split(":", 1)[1].replace(":", "_"), f.png)
        leg = f.legende or f"Figure (page {f.page}) — {f.section or doc.titre}"
        els.append(_base(doc, f.page, "figure", eid, texte=leg,
                         texte_index=entete_contexte(doc, f.section) + "\n" + leg,
                         section=f.section, legende=f.legende, reference=reference_depuis_legende(f.legende),
                         image=img, bbox=list(f.bbox)))
    return els


def ingerer_pdf_scanne(doc: Document, chemin: Path, ocr) -> list[Element]:
    els: list[Element] = []
    for i, png in enumerate(pages_scannees_en_images(chemin, dpi=300), start=1):
        texte = ocr.lire(_sans_marges(png))
        img = enregistrer_figure(doc.document_id, f"p{i}_page_scannee1", _reduire(png))
        els.append(_base(doc, i, "page_scannee", f"{doc.document_id}:p{i}:page_scannee1",
                         texte=f"Page scannée {i} — {doc.titre}", texte_index="", image=img,
                         extraction=f"ocr:{ocr.nom}"))
        # paragraphes OCR → passages (≤ MOTS_MAX mots)
        paragraphes = [re.sub(r"\s+", " ", b).strip() for b in re.split(r"\n\s*\n", texte) if b.strip()]
        cur, k = [], 0
        def vider():
            nonlocal cur, k
            t = " ".join(cur).strip()
            for morceau in _scinder(t):
                if len(morceau.split()) >= 4:
                    k += 1
                    els.append(_base(doc, i, "passage_ocr", f"{doc.document_id}:p{i}:passage_ocr{k}",
                                     texte=morceau, texte_index=entete_contexte(doc) + "\n" + morceau,
                                     extraction=f"ocr:{ocr.nom}"))
            cur = []
        for par in paragraphes:
            cur.append(par)
            if len(" ".join(cur).split()) >= MOTS_MAX * 0.7:
                vider()
        vider()
    return els


def _sans_marges(png: bytes) -> bytes:
    """Retire l'en-tête et le pied de page répétés avant l'OCR (même règle que pour les PDF natifs)."""
    import io
    from PIL import Image
    from .extraction import MARGE_BAS, MARGE_HAUT
    im = Image.open(io.BytesIO(png))
    pt = im.height / 842.0  # A4 = 842 points de haut
    im = im.crop((0, int(MARGE_HAUT * pt), im.width, int(im.height - MARGE_BAS * pt)))
    b = io.BytesIO(); im.save(b, "PNG")
    return b.getvalue()


def _reduire(png: bytes, largeur: int = 900) -> bytes:
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGB")
    if im.width > largeur:
        im = im.resize((largeur, int(im.height * largeur / im.width)))
    b = io.BytesIO(); im.save(b, "PNG", optimize=True)
    return b.getvalue()


def ingerer_image(doc: Document, chemin: Path) -> list[Element]:
    leg = f"Photo — {doc.titre} ({', '.join(doc.equipement_id)})"
    return [_base(doc, 1, "photo", f"{doc.document_id}:p1:photo1", texte=leg,
                  texte_index=entete_contexte(doc) + "\n" + leg, legende=doc.titre,
                  image=chemin_relatif(chemin), extraction="image")]


def _charger_ocr(nom: str):
    """Moteur retenu par le benchmark (Tesseract) ; repli sur EasyOCR s'il n'est pas installé."""
    from .ocr import moteur_ocr
    gpu = config.device() == "cuda"
    try:
        return moteur_ocr(nom, gpu=gpu)
    except Exception as e:
        if nom == "tesseract":
            log.warning("Tesseract indisponible (%s) : repli sur EasyOCR (plus lent, même usage).", e)
            return moteur_ocr("easyocr", gpu=gpu)
        raise


def ingerer_corpus(corpus: Path, ocr_nom: str = None, limite: int | None = None,
                   documents: list[str] | None = None, ocr=None) -> tuple[list[Element], dict]:
    corpus = Path(corpus)
    inventaire = charger_inventaire(corpus)
    problemes = verifier_coherence(corpus, inventaire)
    if problemes:
        raise ValueError("Inventaire incohérent avec le corpus :\n  " + "\n  ".join(problemes))
    docs = list(inventaire.values())
    if documents:
        docs = [d for d in docs if d.document_id in set(documents)]
    if limite:
        docs = docs[:limite]
    if config.DOSSIER_FIGURES.exists():
        shutil.rmtree(config.DOSSIER_FIGURES)
    elements: list[Element] = []
    stats = {"documents": 0, "pages_scannees": 0}
    for d in docs:
        chemin = corpus / d.fichier
        if d.est_image:
            els = ingerer_image(d, chemin)
        elif d.est_scanne:
            if ocr is None:
                ocr = _charger_ocr(ocr_nom or config.OCR_MOTEUR)
            stats["ocr"] = ocr.nom
            els = ingerer_pdf_scanne(d, chemin, ocr)
            stats["pages_scannees"] += sum(e.type_element == "page_scannee" for e in els)
        else:
            els = ingerer_pdf_natif(d, chemin)
        log.info("%-34s %3d éléments", d.document_id, len(els))
        elements.extend(els)
        stats["documents"] += 1
    ids = [e.element_id for e in elements]
    assert len(ids) == len(set(ids)), "element_id en double"
    for t in ("passage", "passage_ocr", "tableau", "figure", "photo", "page_scannee"):
        stats[t] = sum(e.type_element == t for e in elements)
    stats["elements"] = len(elements)
    ecrire_elements(elements)
    return elements, stats
