"""Page de test de la recherche multimodale (Streamlit).

    streamlit run ui/app_recherche.py
"""
from __future__ import annotations

import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

import streamlit as st  # noqa: E402

from src import config  # noqa: E402
from src.acces import AccesRefuse, Annuaire, GardeDocuments  # noqa: E402
from src.recherche.acces_fichiers import ServiceFichiers  # noqa: E402
from src.recherche.moteur import construire_moteur  # noqa: E402

st.set_page_config(page_title="MaintiDoc — recherche", page_icon="🔎", layout="wide")


@st.cache_resource(show_spinner="Chargement des modèles et connexion à Qdrant…")
def ressources():
    annuaire = Annuaire()
    garde = GardeDocuments(annuaire)
    return construire_moteur(), ServiceFichiers(garde), annuaire, garde


moteur, fichiers, annuaire, garde = ressources()

st.title("MaintiDoc — recherche multimodale")
st.caption("Livrable 2 : recherche texte + images avec contrôle d'accès. "
           "La génération de la réponse arrive en semaine 3.")

with st.sidebar:
    utilisateur = st.selectbox("Utilisateur (fictif)", annuaire.identifiants())
    u = annuaire.utilisateur(utilisateur)
    st.info("Groupes : " + ", ".join(u.groupes) + f"\n\nDocuments autorisés : {len(garde.documents_autorises(utilisateur))} / {len(garde.inventaire)}")
    mode = st.radio("Configuration", ["texte_images", "texte"],
                    format_func=lambda m: "Texte + images (fusion RRF)" if m == "texte_images" else "Texte seul")
    k = st.slider("Nombre de résultats", 3, 10, 5)

onglet_recherche, onglet_ouvrir = st.tabs(["🔎 Rechercher", "📄 Ouvrir un document"])

with onglet_recherche:
    col_q, col_p = st.columns([3, 1])
    question = col_q.text_input("Question", placeholder="Ex. : Que signifie le voyant orange fixe du GE-A-01 ?")
    photo = col_p.file_uploader("Photo (optionnelle)", type=["jpg", "jpeg", "png"])
    if photo is not None:
        col_p.image(photo, width=180)
    if st.button("Rechercher", type="primary") and (question.strip() or photo is not None):
        try:
            listes = moteur.listes(question, utilisateur, photo=photo.getvalue() if photo else None, mode=mode)
            res = moteur.fusionner(listes, utilisateur, k=k)
        except AccesRefuse as e:
            st.error(f"Accès refusé : {e}")
            listes, res = {}, []
        st.caption(f"Filtre appliqué avant la recherche : groupes_acces ∈ {list(u.groupes)} · listes fusionnées (RRF) : "
                   + (", ".join(f"{n} ({len(l)} candidats)" for n, l in listes.items()) or "—"))
        if question and not res:
            st.warning("Aucun résultat parmi les documents autorisés.")
        for r in res:
            with st.container(border=True):
                c1, c2 = st.columns([1, 3])
                with c1:
                    if r.image:
                        try:
                            c1.image(fichiers.image_element(utilisateur, r.element_id), use_container_width=True)
                        except AccesRefuse as e:
                            c1.error(str(e))
                    else:
                        c1.markdown(f"### #{r.rang}")
                with c2:
                    c2.markdown(f"**#{r.rang} · {r.document_id} · page {r.page}**"
                                f"{' · ' + r.reference if r.reference else ''} · _{r.type_element}_ · score {r.score:.4f}")
                    c2.caption(f"{r.titre_document} — {r.version} — rangs par liste : {r.listes}")
                    c2.text(r.extrait[:300])
                    with c2.expander("Voir la page d'origine"):
                        try:
                            st.image(fichiers.page_png(utilisateur, r.document_id, r.page))
                        except AccesRefuse as e:
                            st.error(f"Accès refusé : {e}")

with onglet_ouvrir:
    st.write("Ouverture directe d'une page : les droits sont revérifiés à chaque ouverture.")
    c1, c2 = st.columns([3, 1])
    doc_id = c1.selectbox("Document", sorted(garde.inventaire))
    page = c2.number_input("Page", 1, max(garde.inventaire[doc_id].nb_pages, 1), 1)
    if st.button("Ouvrir"):
        try:
            st.image(fichiers.page_png(utilisateur, doc_id, int(page)), width=600)
            st.success(f"{utilisateur} a accès à {doc_id}.")
        except AccesRefuse as e:
            st.error(f"⛔ Accès refusé — {e}")
