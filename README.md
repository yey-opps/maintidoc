# MaintiDoc — assistant documentaire multimodal pour la maintenance

**Équipe :** YASMINA-ABDELLAH — Yasmina, Abdellah
**Module :** IA générative multimodale, EMSI 2026
**Version :** `v0.2-L2` (livrable 2 : RAG multimodal — ingestion, recherche et contrôle d'accès)

MaintiDoc retrouve, pour une question en français (avec ou sans photo), les passages, tableaux, figures et photos
pertinents d'un corpus de maintenance, **uniquement parmi les documents que l'utilisateur a le droit de consulter**.
Le corpus couvre deux familles d'équipements de secours énergie d'un data center fictif : groupes électrogènes
(`famille_1`) et onduleurs (`famille_2`). La génération de la réponse par le modèle vision-langage arrive en semaine 3.

```
question (+ photo) ─► utilisateur → groupes (config/utilisateurs.yaml)
                      │
                      ├─ BGE-M3 ───────────► Qdrant « maintidoc_texte »  ┐  filtre groupes_acces
                      ├─ CLIP (texte) ─────► Qdrant « maintidoc_images » ├─ appliqué DANS la requête
                      └─ CLIP (photo) ─────► Qdrant « maintidoc_images » ┘  (pré-filtrage)
                                   │
                      fusion RRF pondérée ─► 5 résultats : document, page, élément, extrait/miniature, score
```

## 1. Installation

Prérequis : **Python 3.10 à 3.13**, **Docker Desktop**, ~6 Go d'espace disque (bibliothèques + modèles).
Un GPU NVIDIA est utilisé automatiquement s'il est présent ; sinon tout tourne sur CPU.

```bash
git clone https://github.com/yey-opps/maintidoc.git
cd maintidoc
python -m venv .venv
# Windows : .venv\Scripts\activate      Linux / macOS : source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env          # Windows : copy .env.example .env
# puis renseigner POSTGRES_PASSWORD, MINIO_ROOT_USER, MINIO_ROOT_PASSWORD dans .env
docker compose up -d          # Qdrant (6333), PostgreSQL (5432), MinIO (9000, console 9001)
```

**OCR (optionnel mais recommandé).** Tesseract est retenu par le benchmark. Sous Windows : installer
« Tesseract OCR » (build UB Mannheim) en cochant la langue **French**. S'il n'est pas dans le `PATH`, indiquer
`TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` dans `.env`. Sans Tesseract, l'ingestion bascule
automatiquement sur EasyOCR (plus lent, plus gourmand en mémoire, même résultat d'usage).

Les modèles (BGE-M3, CLIP) sont téléchargés depuis Hugging Face au premier lancement puis mis en cache.

## 2. Commandes

| Étape | Commande | Sortie |
|---|---|---|
| Tests du contrôle d'accès | `pytest tests/` | 14 tests (sans GPU, sans Docker, sans téléchargement) |
| Benchmark OCR | `python scripts/benchmark_ocr.py` | `eval/benchmark_outils.csv`, `eval/benchmark_ocr_detail.csv` |
| Benchmark encodeurs texte-image | `python scripts/benchmark_clip.py` | `eval/benchmark_outils.csv`, `data/encodeur_image_retenu.txt` |
| Ingestion + indexation | `python scripts/ingest.py --corpus corpus/` | `data/elements.jsonl`, `data/figures/`, Qdrant, PostgreSQL, MinIO |
| Évaluation (20 questions) | `python scripts/evaluer_recherche.py` | `eval/resultats_evaluation.csv`, `eval/metriques.json` |
| Page de test | `streamlit run ui/app_recherche.py` | http://localhost:8501 |
| API | `uvicorn src.recherche.api:app --port 8000` | `POST /search`, http://localhost:8000/docs |

Essai rapide sur quelques documents : `python scripts/ingest.py --corpus corpus/ --documents manuel_ge_a,photo_panneau_ge_a`.

Exemple d'appel à l'API :

```bash
curl -X POST http://localhost:8000/search -H "X-Utilisateur: tech_ge_01" \
     -F "question=Que signifie le voyant orange ?" -F "photo=@eval/photos/q01_panneau_ge.jpg"
```

## 3. Modèles et outils

| Composant | Outil | Version | Licence | Choix |
|---|---|---|---|---|
| Extraction PDF | PyMuPDF | 1.25.5 | AGPL-3.0 | imposé |
| OCR | Tesseract (fra) | 5.x | Apache 2.0 | benchmark (vs EasyOCR 1.7.2) |
| Embeddings texte | BAAI/bge-m3 (dense, 1024 d.) via sentence-transformers | 3.4.1 | MIT | imposé |
| Encodeur texte-image | voir `eval/benchmark_outils.csv` | — | — | benchmark (2 modèles) |
| Base vectorielle | Qdrant | serveur 1.13.4, client 1.13.3 | Apache 2.0 | imposé |
| Métadonnées / fichiers | PostgreSQL 16.6 / MinIO | — | PostgreSQL / AGPL-3.0 | imposés |
| API / interface | FastAPI 0.115.8 / Streamlit 1.42.0 | — | MIT / Apache 2.0 | imposés |

**Temps d'indexation du corpus** (39 documents, 297 éléments) : voir `data/ingestion_stats.json` après `ingest.py`
— *valeurs mesurées à reporter ici.*

## 4. Choix principaux

- **Découpage** : passages de 40 à 220 mots qui suivent les titres de section et ne traversent jamais une page
  (la page est l'unité de citation) ; chaque passage reçoit un en-tête de contexte (document, équipement, version, section).
  Tableaux à part ; les tables longues (codes d'alarme) sont découpées en groupes de 4 lignes qui répètent l'en-tête.
- **Figures** : enregistrées en PNG (`data/figures/<document_id>/`) avec page, position et légende ; indexées deux fois
  sous le même `element_id` (légende → index texte, image → index visuel).
- **Métadonnées** : reprises de `corpus/inventaire.csv` (document_id, version, page, element_id, type, equipement_id,
  famille, groupes d'accès) et stockées en charge utile Qdrant, dans PostgreSQL et dans `data/elements.jsonl`.
- **Fusion** : Reciprocal Rank Fusion pondérée (texte 1,0 · image par le texte 0,5 · photo 1,0), constante k = 10.
- **Contrôle d'accès** : groupes lus côté serveur dans `config/utilisateurs.yaml` ; filtre `groupes_acces` dans chaque
  requête Qdrant (aucune recherche possible sans filtre) ; ouverture des pages et images revérifiée sur l'inventaire.

## 5. Structure du dépôt

```
maintidoc/
├── README.md  .gitignore  .env.example  requirements.txt  docker-compose.yml  pytest.ini
├── config/utilisateurs.yaml          utilisateurs fictifs et groupes
├── src/
│   ├── ingestion/                    inventaire, extraction PyMuPDF, OCR, découpage, stockage
│   ├── indexation/                   encodeurs BGE-M3 / CLIP, Qdrant
│   ├── recherche/                    moteur (RRF), API FastAPI, ouverture protégée des fichiers
│   └── acces/                        annuaire et garde d'accès
├── scripts/                          ingest.py, evaluer_recherche.py, benchmark_ocr.py, benchmark_clip.py
├── ui/app_recherche.py               page de test Streamlit
├── tests/                            test_acces.py, test_metriques.py
├── eval/                             questions_test.csv, questions_figures.csv, photos/, ocr_verite/,
│                                     benchmark_outils.csv, resultats_evaluation.csv, metriques.json
├── docs/diagrammes/  docs/veille/    diagrammes ; veille_rag.md et sources_veille.csv
├── corpus/                           39 documents, inventaire.csv, prompts_corpus.md (livrable 1)
├── generation/  interne/             génération du corpus ; vérité terrain du module RE (ne pas indexer)
└── data/                             généré par ingest.py (non versionné)
```

## 6. Utilisateurs de test

| Utilisateur | Groupe | Accès |
|---|---|---|
| `tech_ge_01`, `tech_ge_02` | techniciens_ge | documents groupes électrogènes |
| `tech_ond_01`, `tech_ond_02` | techniciens_onduleurs | documents onduleurs |
| `resp_01` | responsables | manuels, codes, schémas, historiques des deux familles + note de service |

Aucun secret n'est versionné : `.env` est exclu par `.gitignore`, seules les variables (sans valeur) figurent dans `.env.example`.
