"""Élément recherchable : passage, tableau, figure, photo ou page scannée."""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field

TYPES_ELEMENT = ("passage", "tableau", "figure", "photo", "passage_ocr", "page_scannee")
TYPES_VISUELS = ("figure", "photo", "page_scannee")


@dataclass
class Element:
    element_id: str            # ex. manuel_ge_a:p5:tableau1
    document_id: str
    page: int
    type_element: str
    texte: str                 # texte affiché / extrait (passage, tableau, légende…)
    texte_index: str           # texte encodé par BGE-M3 (avec en-tête de contexte)
    version: str
    famille: str
    equipement_id: list[str]
    groupes_acces: list[str]
    type_document: str
    titre_document: str
    usage_test: str
    section: str = ""
    legende: str = ""          # « Figure 5.1 — … », « Tableau 8.2 — … »
    reference: str = ""        # « fig 5.1 », « tableau 8.2 »
    image: str = ""            # chemin relatif de l'image (figures, photos, pages scannées)
    bbox: list[float] = field(default_factory=list)
    source: str = ""           # chemin relatif du fichier d'origine
    extraction: str = "pymupdf"  # pymupdf | ocr:<moteur> | image

    @property
    def point_id(self) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, "maintidoc/" + self.element_id))

    @property
    def est_visuel(self) -> bool:
        return self.type_element in TYPES_VISUELS

    def payload(self) -> dict:
        p = asdict(self)
        p.pop("texte_index")
        p["texte"] = self.texte[:2000]
        return p

    @classmethod
    def depuis_dict(cls, d: dict) -> "Element":
        champs = {k: d[k] for k in cls.__dataclass_fields__ if k in d}
        champs.setdefault("texte_index", d.get("texte", ""))
        return cls(**champs)
