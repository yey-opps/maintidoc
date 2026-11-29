"""Tests du calcul des métriques du bonus (Recall@5, MRR@10) et de la lecture des éléments attendus."""
from scripts.evaluer_recherche import mrr_at_k, parse_attendus, rang_premier_bon, recall_at_k


def test_parse_attendus():
    assert parse_attendus("manuel_ge_a p.5 ; codes_alarme_ge_a p.2") == [("manuel_ge_a", 5), ("codes_alarme_ge_a", 2)]
    assert parse_attendus("aucun (accès refusé)") == []


def test_rang_premier_bon():
    res = [("a", 1), ("b", 2), ("c", 3)]
    assert rang_premier_bon(res, [("c", 3), ("b", 2)], 10) == 2
    assert rang_premier_bon(res, [("z", 1)], 10) is None
    assert rang_premier_bon(res, [("c", 3)], 2) is None


def test_recall_et_mrr():
    rangs = [1, 3, None, 6]                       # 4 questions
    assert recall_at_k(rangs, 5) == 0.5           # rangs 1 et 3
    assert abs(mrr_at_k(rangs, 10) - (1 + 1 / 3 + 0 + 1 / 6) / 4) < 1e-9
    assert mrr_at_k([11], 10) == 0.0
