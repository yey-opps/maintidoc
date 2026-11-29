"""API de recherche (FastAPI).

    uvicorn src.recherche.api:app --port 8000

POST /search                               question (+ photo) → 5 meilleurs éléments autorisés
GET  /documents/{document_id}/pages/{n}    image PNG de la page (403 si l'utilisateur n'y a pas accès)
GET  /elements/{element_id}/image          figure / photo d'un élément (403 si interdit)
L'utilisateur est transmis dans l'en-tête X-Utilisateur (authentification JWT prévue en semaine 4).
"""
from __future__ import annotations

from functools import lru_cache

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response

from ..acces import AccesRefuse, Annuaire, GardeDocuments
from .acces_fichiers import ServiceFichiers
from .moteur import MODES, construire_moteur

app = FastAPI(title="MaintiDoc — recherche multimodale", version="0.2-L2")


@lru_cache(maxsize=1)
def moteur():
    return construire_moteur()


@lru_cache(maxsize=1)
def fichiers():
    return ServiceFichiers(GardeDocuments(Annuaire()))


@app.get("/health")
def health():
    return {"statut": "ok"}


@app.post("/search")
async def search(question: str = Form(""), mode: str = Form("texte_images"), k: int = Form(5),
                 photo: UploadFile | None = File(None), x_utilisateur: str = Header(...)):
    if mode not in MODES:
        raise HTTPException(422, f"mode inconnu ({MODES})")
    if not question.strip() and photo is None:
        raise HTTPException(422, "question ou photo requise")
    img = await photo.read() if photo is not None else None
    try:
        res = moteur().rechercher(question, x_utilisateur, photo=img, mode=mode, k=min(max(k, 1), 10))
    except AccesRefuse as e:
        raise HTTPException(403, str(e))
    return {"utilisateur": x_utilisateur, "mode": mode, "resultats": [
        {"rang": r.rang, "document_id": r.document_id, "page": r.page, "type_element": r.type_element,
         "element_id": r.element_id, "reference": r.reference, "score": r.score, "extrait": r.extrait,
         "image": f"/elements/{r.element_id}/image" if r.image else None,
         "page_url": f"/documents/{r.document_id}/pages/{r.page}", "listes": r.listes} for r in res]}


@app.get("/documents/{document_id}/pages/{page}")
def page(document_id: str, page: int, x_utilisateur: str = Header(...)):
    try:
        return Response(fichiers().page_png(x_utilisateur, document_id, page), media_type="image/png")
    except AccesRefuse as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.get("/elements/{element_id}/image")
def image(element_id: str, x_utilisateur: str = Header(...)):
    try:
        data = fichiers().image_element(x_utilisateur, element_id)
    except AccesRefuse as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(404, str(e))
    return Response(data, media_type="image/jpeg" if element_id.endswith("photo1") else "image/png")
