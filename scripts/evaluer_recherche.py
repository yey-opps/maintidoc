"""Première évaluation de la recherche (livrable 2, partie 2.5) + bonus Recall@5 / MRR@10.

    python scripts/evaluer_recherche.py

Pour chaque question de eval/questions_test.csv, les listes (texte, image par le texte, photo) sont
calculées une seule fois, puis fusionnées selon chaque configuration :
  - texte          : liste BGE-M3 seule (photo ignorée) ;
  - texte_images   : fusion RRF texte + images (+ photo), réglage par défaut (k = RRF_K) ;
  - texte_images_k60 : même fusion avec la constante RRF classique k = 60 (réglage comparé).
Les questions « acces » n'ont pas d'élément attendu : on vérifie qu'aucun résultat ne sort des droits ;
elles sont exclues de Recall@5 et MRR@10.

Sorties : eval/resultats_evaluation.csv, eval/metriques.json, eval/resultats_detail.json
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
sys.stdout.reconfigure(encoding="utf-8")

from src import config  # noqa: E402

CONFIGS = {"texte": None, "texte_images": None, "texte_images_k60": 60}


def parse_attendus(champ: str) -> list[tuple[str, int]]:
    out = []
    for part in (champ or "").split(";"):
        part = part.strip()
        if not part or part.startswith("aucun"):
            continue
        doc, _, page = part.partition(" p.")
        out.append((doc.strip(), int(page)))
    return out


def rang_premier_bon(resultats: list[tuple[str, int]], attendus: list[tuple[str, int]], k: int) -> int | None:
    for i, (doc, page) in enumerate(resultats[:k], start=1):
        if (doc, page) in attendus:
            return i
    return None


def recall_at_k(rangs: list[int | None], k: int = 5) -> float:
    return sum(1 for r in rangs if r is not None and r <= k) / len(rangs) if rangs else 0.0


def mrr_at_k(rangs: list[int | None], k: int = 10) -> float:
    return sum(1.0 / r for r in rangs if r is not None and r <= k) / len(rangs) if rangs else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", default=str(RACINE / "eval" / "questions_test.csv"))
    ap.add_argument("--encodeurs", default="", help="'test' : encodeurs sans modèle (vérification du script)")
    args = ap.parse_args()

    from src.acces import GardeDocuments
    from src.recherche.moteur import construire_moteur
    enc = {}
    if args.encodeurs == "test":
        from src.indexation.encodeurs import EncodeurImageTest, EncodeurTexteTest
        enc = {"enc_texte": EncodeurTexteTest(), "enc_image": EncodeurImageTest()}
    moteur = construire_moteur(**enc)
    garde = GardeDocuments(moteur.annuaire)

    with open(args.questions, encoding="utf-8", newline="") as fh:
        questions = list(csv.DictReader(fh))
    lignes, detail = [], []
    rangs = {c: [] for c in CONFIGS}
    rangs_type = {}
    acces = []
    t0 = time.perf_counter()
    for q in questions:
        photo = (RACINE / "eval" / q["photo"]) if q["photo"].strip() else None
        attendus = parse_attendus(q["elements_attendus"])
        autorises = set(garde.documents_autorises(q["utilisateur"]))
        listes = moteur.listes(q["question"], q["utilisateur"], photo=photo, mode="texte_images")
        for conf, rrf_k in CONFIGS.items():
            sous = {"texte": listes["texte"]} if conf == "texte" else listes
            res = moteur.fusionner(sous, q["utilisateur"], k=10, rrf_k=rrf_k)
            paires = [(r.document_id, r.page) for r in res]
            hors_droits = [r.document_id for r in res if r.document_id not in autorises]
            rang = rang_premier_bon(paires, attendus, 10) if attendus else None
            if attendus:
                rangs[conf].append(rang)
                rangs_type.setdefault(conf, {}).setdefault(q["type_question"], []).append(rang)
            if q["type_question"] == "acces":
                acces.append((q["question_id"], conf, not hors_droits))
            lignes.append({
                "question_id": q["question_id"], "type_question": q["type_question"], "utilisateur": q["utilisateur"],
                "configuration": conf, "photo": "oui" if photo else "non",
                "top5": " | ".join(f"{r.document_id} p.{r.page} ({r.type_element})" for r in res[:5]),
                "attendu_dans_top5": ("oui" if rang and rang <= 5 else "non") if attendus else "sans objet",
                "rang_premier_bon": rang or "", "rr_at_10": f"{1 / rang:.3f}" if rang else ("0" if attendus else ""),
                "acces_respecte": "oui" if not hors_droits else "NON : " + ", ".join(hors_droits),
                "elements_attendus": q["elements_attendus"],
            })
            detail.append({"question_id": q["question_id"], "configuration": conf, "question": q["question"],
                           "resultats": [{"rang": r.rang, "source": r.source(), "type": r.type_element,
                                          "score": r.score, "listes": r.listes, "extrait": r.extrait[:160]} for r in res]})
    duree = time.perf_counter() - t0

    n = len(rangs["texte"])
    metriques = {
        "questions": len(questions), "questions_evaluees": n, "questions_acces": len({a[0] for a in acces}),
        "duree_secondes": round(duree, 1), "modeles": {"texte": moteur.enc_texte.nom, "image": moteur.enc_image.nom},
        "rrf_k_defaut": config.RRF_K, "poids": moteur.poids,
        "configurations": {c: {"recall@5": round(recall_at_k(r, 5), 3), "mrr@10": round(mrr_at_k(r, 10), 3),
                               "trouves_top5": sum(1 for x in r if x and x <= 5)} for c, r in rangs.items()},
        "par_type": {c: {t: {"n": len(r), "recall@5": round(recall_at_k(r, 5), 3), "mrr@10": round(mrr_at_k(r, 10), 3)}
                         for t, r in d.items()} for c, d in rangs_type.items()},
        "acces_respecte": f"{sum(ok for *_, ok in acces)}/{len(acces)} (question × configuration)",
    }
    eval_dir = RACINE / "eval"
    with open(eval_dir / "resultats_evaluation.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(lignes[0].keys()))
        w.writeheader(); w.writerows(lignes)
    (eval_dir / "metriques.json").write_text(json.dumps(metriques, ensure_ascii=False, indent=2), encoding="utf-8")
    (eval_dir / "resultats_detail.json").write_text(json.dumps(detail, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"\n{len(questions)} questions ({n} évaluées + {metriques['questions_acces']} d'accès) en {duree:.0f} s")
    print(f"{'configuration':20s} {'trouvés top 5':>14s} {'Recall@5':>9s} {'MRR@10':>8s}")
    for c, m in metriques["configurations"].items():
        print(f"{c:20s} {m['trouves_top5']:>9d}/{n:<4d} {m['recall@5']:>9.3f} {m['mrr@10']:>8.3f}")
    print(f"Contrôle d'accès respecté : {metriques['acces_respecte']}")
    print("Détail : eval/resultats_evaluation.csv, eval/metriques.json, eval/resultats_detail.json")


if __name__ == "__main__":
    main()
