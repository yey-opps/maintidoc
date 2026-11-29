# Veille sur les bonnes pratiques RAG multimodal

*MaintiDoc — Livrable 2 · Équipe YASMINA-ABDELLAH (Yasmina, Abdellah). Source du document L2_MaintiDoc_YASMINA-ABDELLAH_Veille.pdf.*

## 1. Méthode

**Questions de départ.** (1) Quelle taille et quelle forme de passage pour des manuels très structurés, avec des tables de codes d'alarme ? (2) Comment fusionner des résultats texte et image dont les scores ne sont pas comparables ? (3) Comment retrouver une figure à partir d'une question en français ou d'une photo de terrain ? (4) Où appliquer le contrôle d'accès pour qu'aucun document interdit ne sorte ? (5) Comment mesurer la recherche avant d'avoir des réponses générées ?

**Outils.** Moteurs de recherche web, documentation officielle (Qdrant, Microsoft, Hugging Face), articles (arXiv, actes SIGIR, EMNLP, ICLR, EACL), référentiel OWASP. Un assistant IA (Claude) a proposé des pistes et un premier plan ; chaque source retenue a été ouverte et lue, les liens morts ou non vérifiables ont été écartés (colonnes *consulte_le* et *verifie_par* de sources_veille.csv).

**Période.** Semaine 2 du projet (novembre 2026). **Critères.** Sources publiées ou mises à jour depuis 2023, sauf l'article fondateur de la fusion RRF [S6], cité parce que notre réglage s'y compare directement ; 9 sources primaires sur 11 (documentation officielle ou article scientifique).

## 2. Fiches thématiques

### 1. Découpage des documents

- **Problème résolu.** Un passage trop long dilue le sens dans un seul vecteur et rend la citation imprécise ; un passage trop court perd son contexte (« le seuil est de 95 °C » sans savoir de quel équipement il s'agit) [S3].
- **Approches courantes.** Blocs de taille fixe avec chevauchement — Microsoft conseille de partir de 512 jetons avec 25 % de chevauchement [S2] ; découpage selon la structure (titres, phrases, paragraphes) [S2] ; techniques « small-to-big » et fenêtre glissante, qui améliorent la qualité de récupération [S4] ; ajout d'un contexte propre à chaque passage avant l'encodage (Contextual Retrieval : −35 % d'échecs de récupération au top 20) [S3], ou au minimum du titre du document [S2].
- **Avantages et limites.** La taille fixe est simple mais coupe les tableaux et mélange des sections ; le découpage structurel respecte le sens mais donne des tailles inégales ; le contexte généré par un LLM est efficace mais demande un appel de modèle par passage. BGE-M3 accepte jusqu'à 8 192 jetons [S1] : la limite vient de la précision de citation, pas du modèle.
- **Ce que nous retenons pour MaintiDoc.** Découpage structurel : passages de 40 à 220 mots (≈ 60 à 330 jetons, sous les 512 de [S2]) qui suivent les titres et ne traversent jamais une page (unité de citation). Pas de chevauchement, mais un en-tête de contexte déterministe (document, équipement, version, section) devant chaque passage : la variante sans LLM de [S3]. Tableaux à part, tables longues en groupes de 4 lignes qui répètent l'en-tête.

### 2. Recherche hybride et fusion des résultats

- **Problème résolu.** Les embeddings denses captent le sens mais ratent les correspondances exactes (codes « A12 », « M17 », repère « Q3 ») ; et les scores de listes différentes (texte, image, photo) ne sont pas sur la même échelle.
- **Approches courantes.** Combinaison mots-clés (BM25) et embeddings, recommandée par défaut dans [S4] et utilisée dans [S3] (−49 % d'échecs avec BM25 contextuel) ; BGE-M3 produit aussi un vecteur lexical creux en plus du vecteur dense [S1] ; fusion par score pondéré [S4], par score normalisé (DBSF) ou par rangs : Reciprocal Rank Fusion, score = Σ 1/(k + rang) [S5, S6].
- **Avantages et limites.** RRF n'a pas besoin de normaliser des scores hétérogènes : Qdrant la présente comme « le choix sûr par défaut » [S5]. Mais elle ignore l'écart de score, et la constante k change le comportement : k = 60 dans l'article d'origine, fixé sur des listes TREC profondes [S6], k = 2 par défaut dans Qdrant [S5]. Un grand k favorise les éléments moyennement classés dans plusieurs listes.
- **Ce que nous retenons pour MaintiDoc.** RRF pondérée pour fusionner les listes texte, image par le texte et photo (poids 1 ; 0,5 ; 1), avec k = 10 : nos figures sont indexées deux fois (légende et image), un k plus petit évite qu'une figure faible dans deux listes passe devant un passage premier dans une seule. k = 60 est mesuré en parallèle dans l'évaluation. La recherche lexicale (vecteur creux BGE-M3 ou BM25) est reportée en semaine 5, pour les codes d'alarme.

### 3. Recherche multimodale

- **Problème résolu.** Une question en français doit retrouver un schéma, et une photo prise sur le terrain doit retrouver la figure ou la photo de référence de l'équipement, alors que ces images contiennent peu de texte extractible.
- **Approches courantes.** (a) Encodeur texte-image de type CLIP : texte et images dans le même espace ; version multilingue obtenue par distillation d'un encodeur de texte multilingue vers CLIP, plus de 50 langues, images encodées par le CLIP d'origine [S8]. (b) Description de chaque image par un modèle vision-langage, puis indexation du texte. (c) Indexation directe de l'image de chaque page par un VLM à interaction tardive (ColPali) [S7].
- **Avantages et limites.** (a) est léger et permet la recherche photo → image, mais reste faible sur les schémas techniques. (b) rend les images trouvables par la recherche texte, mais coûte un passage de VLM à l'ingestion et peut décrire faux. (c) donne les meilleurs résultats sur des pages riches (nDCG@5 81,3 contre 67,0 pour une chaîne texte avec description d'images et BGE-M3 [S7]), mais demande des vecteurs multiples et un GPU ; [S4] confirme l'intérêt de la recherche multimodale.
- **Ce que nous retenons pour MaintiDoc.** (a), avec un benchmark de deux encodeurs multilingues dans les mêmes conditions, plus les légendes des figures indexées par BGE-M3 sous le même identifiant que l'image. (b) est reporté en semaine 3, quand le VLM sera intégré. (c) est écarté pour ce livrable faute de GPU, mais reste une piste si les schémas restent mal retrouvés.

### 4. Métadonnées et contrôle d'accès

- **Problème résolu.** Un RAG qui filtre après coup peut afficher un document interdit ou en laisser passer le contenu ; OWASP classe ces fuites entre utilisateurs parmi les risques majeurs des bases vectorielles [S10]. Le post-filtrage renvoie aussi moins de résultats que demandé [S9].
- **Approches courantes.** Post-filtrage des résultats ; pré-filtrage ; filtrage pendant la recherche (Qdrant filtre pendant le parcours du graphe HNSW, grâce à des index sur les champs filtrés [S9]) ; une collection par groupe ; plus généralement, des bases « conscientes des permissions » et un partitionnement logique strict [S10]. Chaque passage garde ses métadonnées de source, dont la page [S2].
- **Avantages et limites.** Le post-filtrage est simple mais fuit et ampute le top k. Une collection par groupe isole fortement, mais duplique les documents partagés par deux groupes. Le filtre sur charge utile garde un seul index, mais exige que chaque requête le porte et que le champ soit indexé avant l'ingestion [S9]. OWASP rappelle aussi de valider les documents sources, par exemple contre le texte caché [S10].
- **Ce que nous retenons pour MaintiDoc.** Champ groupes_acces (repris de l'inventaire), indexé à la création de la collection, et filtre obligatoire dans chaque requête Qdrant : le code ne permet aucune recherche sans filtre. Les groupes sont lus côté serveur, et l'ouverture d'une page ou d'une image est revérifiée ; 11 tests automatiques. Métadonnées complètes de l'inventaire dans Qdrant, PostgreSQL et elements.jsonl. La détection du texte caché est reportée en semaine 3 (le document piégé est déjà dans le corpus).

### 5. Évaluation de la recherche

- **Problème résolu.** Avant de juger des réponses, il faut savoir si les bons passages et les bonnes figures sont retrouvés : une réponse ne peut pas citer ce qui n'a pas été récupéré.
- **Approches courantes.** Métriques de recherche sur un jeu annoté (Recall@k, MRR, nDCG, taux d'échec au top 20 [S3]) ; métriques sans référence calculées par un LLM juge sur la pertinence du contexte et la fidélité de la réponse (Ragas) [S11] ; jeux de questions rédigés à la main ou générés.
- **Avantages et limites.** Un jeu annoté donne des mesures exactes et reproductibles, mais demande d'annoter document et page ; Ragas évite l'annotation mais dépend d'un modèle juge et évalue plutôt la génération [S11].
- **Ce que nous retenons pour MaintiDoc.** 20 questions annotées (document et page), dont 7 avec photo, des cas contradictoires, ambigus et d'accès ; comparaison texte seul / texte + images ; Recall@5 et MRR@10 calculés par script ; analyse de 3 échecs. Les métriques de réponse de type Ragas sont reportées en semaine 5 (150 scénarios).

## 3. Tableau de synthèse

| Bonne pratique | Sources | Décision | Justification pour MaintiDoc |
|---|---|---|---|
| Découper selon la structure (titres, tableaux, figures) plutôt qu'en blocs fixes | [S2], [S4] | Appliquée | Manuels et procédures organisés en sections et tableaux numérotés ; la page reste l'unité de citation. |
| Ajouter un contexte (document, section) à chaque passage avant l'encodage | [S3], [S2] | Appliquée | En-tête déterministe sans appel à un LLM : coût nul, même effet de désambiguïsation entre équipements. |
| Chevauchement d'environ 25 % entre passages | [S2] | Écartée | Coupures aux frontières de paragraphes et de sections ; un chevauchement créerait des doublons dans le top 5. |
| Recherche hybride mots-clés + embeddings | [S3], [S4], [S1] | Reportée (semaine 5) | Utile pour les codes d'alarme ; à tester avec le vecteur creux de BGE-M3 ou BM25. |
| Fusion par rangs (RRF) des listes hétérogènes | [S5], [S6] | Appliquée | Scores texte et image non comparables ; k = 10 retenu, k = 60 mesuré dans l'évaluation. |
| Encodeur texte-image multilingue pour figures et photos | [S8] | Appliquée | Questions en français ; deux encodeurs comparés dans benchmark_outils.csv. |
| Décrire les images par un modèle vision-langage | [S7], [S4] | Reportée (semaine 3) | Le VLM arrive en semaine 3 ; les descriptions seront indexées dans BGE-M3. |
| Indexer directement l'image des pages (ColPali) | [S7] | Écartée | Vecteurs multiples et GPU nécessaires ; à reconsidérer si les schémas restent mal retrouvés. |
| Filtrer l'accès pendant la recherche sur un champ indexé | [S9], [S10] | Appliquée | Aucune recherche possible sans filtre groupes_acces ; ouverture des fichiers revérifiée ; tests automatiques. |
| Valider les documents sources (texte caché, injections) | [S10] | Reportée (semaine 3) | Document piégé déjà présent dans le corpus ; détection à brancher avec la génération. |
| Reclasser les résultats (reranking) | [S3], [S4] | Reportée (semaine 5) | Non demandé en semaine 2 ; fine-tuning du reranker prévu au cahier des charges. |
| Mesurer la recherche sur un jeu annoté (Recall@k, MRR) | [S3], [S11] | Appliquée | 20 questions annotées ; Recall@5 et MRR@10 calculés par script pour les deux configurations. |

## 4. Sources

- **[S1]** Chen, Xiao, Zhang, Luo, Lian, Liu (BAAI). *M3-Embedding: Multi-Linguality, Multi-Functionality, Multi-Granularity Text Embeddings Through Self-Knowledge Distillation*. article, 2024-02. <https://arxiv.org/abs/2402.03216>
- **[S2]** Microsoft. *Chunk large documents for RAG and vector search in Foundry IQ (Azure AI Search)*. documentation, 2026-11. <https://learn.microsoft.com/azure/search/vector-search-how-to-chunk-documents>
- **[S3]** Anthropic. *Introducing Contextual Retrieval*. rapport technique, 2024-09. <https://www.anthropic.com/news/contextual-retrieval>
- **[S4]** Wang et al. (Fudan University), EMNLP 2024. *Searching for Best Practices in Retrieval-Augmented Generation*. article, 2024-07. <https://arxiv.org/abs/2407.01219>
- **[S5]** Qdrant. *Hybrid and Multi-Stage Queries*. documentation, 2026 (page en ligne). <https://qdrant.tech/documentation/search/hybrid-queries/>
- **[S6]** Cormack, Clarke, Büttcher (SIGIR 2009). *Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods*. article, 2009-07. <https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf>
- **[S7]** Faysse et al. (Illuin Technology, CentraleSupélec), ICLR 2025. *ColPali: Efficient Document Retrieval with Vision Language Models*. article, 2024-07. <https://arxiv.org/abs/2407.01449>
- **[S8]** sentence-transformers / Hugging Face. *sentence-transformers/clip-ViT-B-32-multilingual-v1 (fiche du modèle)*. documentation, 2024-11. <https://huggingface.co/sentence-transformers/clip-ViT-B-32-multilingual-v1>
- **[S9]** Qdrant. *Filtering in Vector Search: When to Use What*. documentation, 2026 (page en ligne). <https://qdrant.tech/documentation/search-design/vector-search-filtering/>
- **[S10]** OWASP Gen AI Security Project. *LLM08:2025 Vector and Embedding Weaknesses*. rapport technique, 2025-04. <https://genai.owasp.org/llmrisk/llm082025-vector-and-embedding-weaknesses/>
- **[S11]** Es, James, Espinosa-Anke, Schockaert (EACL 2024). *Ragas: Automated Evaluation of Retrieval Augmented Generation*. article, 2023-09 (rév. 2025-04). <https://arxiv.org/abs/2309.15217>

[S6] (2009) est le texte fondateur de RRF, cité parce que notre réglage s'y compare directement.
