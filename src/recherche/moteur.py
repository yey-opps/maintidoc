"""Recherche multimodale avec contrôle d'accès et fusion RRF.

Pour une question (et éventuellement une photo), trois listes sont calculées sur le corpus autorisé :
  - « texte »       : question → BGE-M3 → collection texte (passages, tableaux, légendes, OCR) ;
  - « image_texte » : question → encodeur texte CLIP → collection images (figures, photos, pages scannées) ;
  - « photo »       : photo → encodeur image CLIP → collection images (si une photo est fournie).
Les listes sont fusionnées par Reciprocal Rank Fusion pondérée : score(e) = Σ poids_l / (k + rang_l(e)).
Une figure présente dans les deux collections (légende + image) partage le même element_id : ses rangs s'additionnent.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .. import config
from ..acces import AccesRefuse, Annuaire
from ..indexation.qdrant_store import MagasinVectoriel

MODES = ("texte", "texte_images")


@dataclass
class Resultat:
    rang: int
    element_id: str
    document_id: str
    page: int
    type_element: str
    score: float
    extrait: str
    image: str
    reference: str
    version: str
    titre_document: str
    listes: dict = field(default_factory=dict)  # nom de liste -> (rang, score brut)

    def source(self) -> str:
        ref = f", {self.reference}" if self.reference else ""
        return f"{self.document_id} p.{self.page}{ref}"


def rrf(listes: dict[str, list[dict]], poids: dict[str, float], k: int = 10) -> list[tuple[str, float, dict, dict]]:
    scores: dict[str, float] = {}
    payloads: dict[str, dict] = {}
    detail: dict[str, dict] = {}
    for nom, res in listes.items():
        w = poids.get(nom, 1.0)
        for rang, r in enumerate(res, start=1):
            eid = r["element_id"]
            scores[eid] = scores.get(eid, 0.0) + w / (k + rang)
            payloads.setdefault(eid, r)
            if r.get("type_element") in ("figure", "photo") and nom != "texte":
                payloads[eid] = {**payloads[eid], "image": r.get("image", payloads[eid].get("image", ""))}
            detail.setdefault(eid, {})[nom] = (rang, round(r["score"], 4))
    ordre = sorted(scores, key=lambda e: (-scores[e], e))
    return [(e, scores[e], payloads[e], detail[e]) for e in ordre]


class MoteurRecherche:
    def __init__(self, magasin: MagasinVectoriel, enc_texte, enc_image, annuaire: Annuaire):
        self.magasin = magasin
        self.enc_texte = enc_texte
        self.enc_image = enc_image
        self.annuaire = annuaire
        self.poids = {"texte": config.POIDS_TEXTE, "image_texte": config.POIDS_IMAGE_TEXTE, "photo": config.POIDS_PHOTO}

    def listes(self, question: str, utilisateur: str, photo=None, mode: str = "texte_images",
               top: int | None = None) -> dict[str, list[dict]]:
        if mode not in MODES:
            raise ValueError(f"mode inconnu : {mode}")
        u = self.annuaire.utilisateur(utilisateur)                 # lève AccesRefuse si inconnu
        filtre = self.magasin.filtre_groupes(list(u.groupes))      # filtre AVANT la recherche
        top = top or config.TOP_K_LISTE
        out: dict[str, list[dict]] = {}
        if question and question.strip():
            vq = self.enc_texte.encoder([question])[0]
            out["texte"] = self.magasin.chercher(self.magasin.col_texte, vq, filtre, top)
            if mode == "texte_images":
                vqi = self.enc_image.encoder_textes([question])[0]
                out["image_texte"] = self.magasin.chercher(self.magasin.col_images, vqi, filtre, top)
        if photo is not None and mode == "texte_images":
            vp = self.enc_image.encoder_images([photo])[0]
            out["photo"] = self.magasin.chercher(self.magasin.col_images, vp, filtre, top)
        return out

    def rechercher(self, question: str, utilisateur: str, photo=None, mode: str = "texte_images",
                   k: int = 5, rrf_k: int | None = None) -> list[Resultat]:
        listes = self.listes(question, utilisateur, photo, mode)
        return self.fusionner(listes, utilisateur, k=k, rrf_k=rrf_k)

    def fusionner(self, listes: dict[str, list[dict]], utilisateur: str, k: int = 5,
                  rrf_k: int | None = None) -> list[Resultat]:
        if not listes:
            return []
        fusion = rrf(listes, self.poids, rrf_k or config.RRF_K)
        u = self.annuaire.utilisateur(utilisateur)
        resultats = []
        for eid, score, p, det in fusion:
            # défense en profondeur : ne devrait jamais arriver grâce au pré-filtrage
            if not set(u.groupes) & set(p.get("groupes_acces", [])):
                raise AccesRefuse(f"élément hors droits renvoyé par l'index : {eid}")
            resultats.append(Resultat(
                rang=len(resultats) + 1, element_id=eid, document_id=p["document_id"], page=int(p["page"]),
                type_element=p["type_element"], score=round(score, 5), extrait=(p.get("texte") or "")[:300],
                image=p.get("image", ""), reference=p.get("reference", ""), version=p.get("version", ""),
                titre_document=p.get("titre_document", ""), listes=det))
            if len(resultats) >= k:
                break
        return resultats


def construire_moteur(enc_texte=None, enc_image=None, client=None) -> MoteurRecherche:
    from ..indexation.encodeurs import encodeur_image, encodeur_texte
    from ..indexation.qdrant_store import client_qdrant
    return MoteurRecherche(MagasinVectoriel(client or client_qdrant()), enc_texte or encodeur_texte(),
                           enc_image or encodeur_image(), Annuaire())


def chemin_image(resultat_image: str) -> Path:
    return config.RACINE / resultat_image
