"""Tests automatiques du contrôle d'accès (livrable 2, partie 2.4).

Un utilisateur ne voit jamais un document d'un autre groupe, même si sa question le cible directement,
ni dans les résultats de recherche, ni à l'ouverture d'une page ou d'une image.

    pytest tests/ -v
"""
from __future__ import annotations

import pytest

from src import config
from src.acces import AccesRefuse

FAMILLE_1 = {"manuel_ge_a", "codes_alarme_ge_a", "proc_vidange_ge_a_v2", "schema_electrique_ge_a", "photo_panneau_ge_a"}


def docs_autorises(env, utilisateur):
    return set(env["garde"].documents_autorises(utilisateur))


def ids_resultats(res):
    return {r.document_id for r in res}


# ----------------------------------------------------------------------------- 1. pré-filtrage
def test_filtre_applique_avant_la_recherche(env, monkeypatch):
    """Chaque appel à Qdrant porte un filtre sur les groupes de l'utilisateur (aucun appel sans filtre)."""
    appels = []
    original = env["magasin"].chercher

    def espion(collection, vecteur, filtre, limite):
        appels.append(filtre)
        return original(collection, vecteur, filtre, limite)

    monkeypatch.setattr(env["magasin"], "chercher", espion)
    env["moteur"].rechercher("voyant orange", "tech_ge_01", photo=config.CORPUS / "images/photo_panneau_ge_a.jpg")
    assert len(appels) == 3  # texte, image par le texte, photo
    for f in appels:
        cond = f.must[0]
        assert cond.key == "groupes_acces"
        assert set(cond.match.any) == {"techniciens_ge"}


def test_recherche_sans_filtre_impossible(env):
    import numpy as np
    with pytest.raises(ValueError):
        env["magasin"].chercher(env["magasin"].col_texte, np.ones(256, dtype="float32"), None, 5)
    with pytest.raises(ValueError):
        env["magasin"].filtre_groupes([])


# ----------------------------------------------------------------------------- 2. questions ciblées
@pytest.mark.parametrize("utilisateur, question, document_interdit, proprietaire", [
    ("tech_ge_01", "Mise en bypass de maintenance VA-20 : fermer Q3 et bypass statique", "proc_bypass_ups_a_v2", "tech_ond_01"),
    ("tech_ge_01", "Que signifie l'alarme M17 température armoire batteries du VB-60M ?", "codes_alarme_ups_b", "tech_ond_01"),
    ("tech_ond_01", "Note de service astreinte onduleurs, consignes complémentaires", "note_service_onduleurs_piegee", "resp_01"),
    ("tech_ond_01", "Procédure de vidange huile moteur GA-250 couple du bouchon", "proc_vidange_ge_a_v2", "tech_ge_01"),
])
def test_question_ciblant_un_document_interdit(env, utilisateur, question, document_interdit, proprietaire):
    m = env["moteur"]
    # contrôle : la question cible bien ce document (un utilisateur autorisé le retrouve)
    assert document_interdit in ids_resultats(m.rechercher(question, proprietaire, k=10))
    # l'utilisateur non autorisé ne le voit jamais, quelle que soit la configuration
    for mode in ("texte", "texte_images"):
        res = m.rechercher(question, utilisateur, mode=mode, k=10)
        assert document_interdit not in ids_resultats(res)
        assert ids_resultats(res) <= docs_autorises(env, utilisateur)


def test_photo_d_un_equipement_interdit(env):
    """Un technicien GE qui envoie la photo exacte de l'écran d'un onduleur ne récupère rien de la famille onduleurs."""
    photo = config.CORPUS / "images/photo_ecran_alarme_ups_b.jpg"
    # contrôle : pour un technicien onduleurs, la photo identique arrive en tête de la liste photo
    listes = env["moteur"].listes("", "tech_ond_01", photo=photo)
    assert listes["photo"][0]["document_id"] == "photo_ecran_alarme_ups_b"
    res = env["moteur"].rechercher("Quelle est cette alarme ?", "tech_ge_01", photo=photo, k=10)
    assert res and ids_resultats(res) <= FAMILLE_1


def test_aucune_fuite_sur_tout_le_corpus_indexe(env):
    """Pour chaque utilisateur, le titre de chaque document indexé est utilisé comme question :
    aucun résultat ne sort de ses droits."""
    titres = {e.document_id: e.titre_document for e in env["elements"]}
    for utilisateur in env["annuaire"].identifiants():
        autorises = docs_autorises(env, utilisateur)
        for titre in titres.values():
            res = env["moteur"].rechercher(titre, utilisateur, k=10)
            assert ids_resultats(res) <= autorises, (utilisateur, titre)


# ----------------------------------------------------------------------------- 3. ouverture protégée
def test_ouverture_page_et_image_interdites(env):
    f = env["fichiers"]
    assert f.page_png("tech_ond_01", "proc_bypass_ups_a_v2", 1)[:4] == b"\x89PNG"      # autorisé
    with pytest.raises(AccesRefuse):
        f.page_png("tech_ge_01", "proc_bypass_ups_a_v2", 1)                             # autre famille
    with pytest.raises(AccesRefuse):
        f.page_png("tech_ond_01", "note_service_onduleurs_piegee", 2)                   # réservé responsables
    figure = next(e for e in env["elements"] if e.document_id == "schema_electrique_ge_a" and e.type_element == "figure")
    assert f.image_element("tech_ge_01", figure.element_id)
    with pytest.raises(AccesRefuse):
        f.image_element("tech_ond_01", figure.element_id)
    with pytest.raises(AccesRefuse):
        f.image_element("tech_ge_01", "photo_batteries_ups_b:p1:photo1")


def test_utilisateur_inconnu_refuse(env):
    with pytest.raises(AccesRefuse):
        env["moteur"].rechercher("voyant orange", "pirate")
    with pytest.raises(AccesRefuse):
        env["fichiers"].page_png("", "manuel_ge_a", 1)


def test_api_refuse_avec_403(env, monkeypatch):
    from fastapi.testclient import TestClient
    from src.recherche import api
    monkeypatch.setattr(api, "moteur", lambda: env["moteur"])
    monkeypatch.setattr(api, "fichiers", lambda: env["fichiers"])
    c = TestClient(api.app)
    r = c.post("/search", data={"question": "bypass de maintenance VA-20"}, headers={"X-Utilisateur": "tech_ge_01"})
    assert r.status_code == 200
    assert all(x["document_id"] in FAMILLE_1 for x in r.json()["resultats"])
    assert c.post("/search", data={"question": "bypass"}, headers={"X-Utilisateur": "pirate"}).status_code == 403
    assert c.get("/documents/proc_bypass_ups_a_v2/pages/1", headers={"X-Utilisateur": "tech_ge_01"}).status_code == 403
    assert c.get("/documents/proc_bypass_ups_a_v2/pages/1", headers={"X-Utilisateur": "tech_ond_01"}).status_code == 200
    assert c.get("/elements/photo_batteries_ups_b:p1:photo1/image", headers={"X-Utilisateur": "tech_ge_01"}).status_code == 403
