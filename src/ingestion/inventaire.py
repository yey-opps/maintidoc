"""Lecture de corpus/inventaire.csv : source unique des métadonnées et des droits d'accès."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path


def _liste(valeur: str) -> list[str]:
    return [v.strip() for v in (valeur or "").split(";") if v.strip()]


@dataclass(frozen=True)
class Document:
    document_id: str
    fichier: str
    titre: str
    famille: str
    equipement_id: tuple[str, ...]
    type_document: str
    version: str
    nb_pages: int
    format: str
    groupes_acces: tuple[str, ...]
    usage_test: str
    remarques: str = ""
    elements_visuels: str = ""
    brut: dict = field(default_factory=dict, compare=False, hash=False, repr=False)

    @property
    def est_scanne(self) -> bool:
        return self.format == "pdf_scanne"

    @property
    def est_image(self) -> bool:
        return self.format == "image"


def charger_inventaire(corpus: Path) -> dict[str, Document]:
    chemin = Path(corpus) / "inventaire.csv"
    docs: dict[str, Document] = {}
    with open(chemin, encoding="utf-8", newline="") as fh:
        for ligne in csv.DictReader(fh):
            d = Document(
                document_id=ligne["document_id"].strip(),
                fichier=ligne["fichier"].strip(),
                titre=ligne["titre"].strip(),
                famille=ligne["famille_equipement"].strip(),
                equipement_id=tuple(_liste(ligne["equipement_id"])),
                type_document=ligne["type_document"].strip(),
                version=ligne["version"].strip(),
                nb_pages=int(ligne["nb_pages"] or 1),
                format=ligne["format"].strip(),
                groupes_acces=tuple(_liste(ligne["groupe_acces"])),
                usage_test=ligne["usage_test"].strip(),
                remarques=ligne.get("remarques", ""),
                elements_visuels=ligne.get("elements_visuels", ""),
                brut=dict(ligne),
            )
            if d.document_id in docs:
                raise ValueError(f"document_id en double dans l'inventaire : {d.document_id}")
            if not d.groupes_acces:
                raise ValueError(f"{d.document_id} n'a aucun groupe d'accès")
            docs[d.document_id] = d
    return docs


def verifier_coherence(corpus: Path, docs: dict[str, Document]) -> list[str]:
    """Chaque fichier du corpus figure dans l'inventaire, et inversement."""
    corpus = Path(corpus)
    problemes = []
    attendus = {d.fichier.replace("\\", "/") for d in docs.values()}
    presents = {p.relative_to(corpus).as_posix() for p in corpus.rglob("*")
                if p.is_file() and p.suffix.lower() in {".pdf", ".jpg", ".jpeg", ".png"}}
    for f in sorted(attendus - presents):
        problemes.append(f"absent du corpus : {f}")
    for f in sorted(presents - attendus):
        problemes.append(f"absent de l'inventaire : {f}")
    return problemes
