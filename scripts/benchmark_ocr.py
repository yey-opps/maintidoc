"""Benchmark OCR : au moins 2 moteurs locaux sur les documents scannés du corpus.

Mêmes pages (rendues à 300 dpi), même machine, quatre critères : qualité (CER et mots retrouvés
par rapport au texte d'origine, eval/ocr_verite/), temps, mémoire, licence.
Résultat : lignes « OCR » de eval/benchmark_outils.csv + eval/benchmark_ocr_detail.csv.

    python scripts/benchmark_ocr.py
"""
from __future__ import annotations

import argparse
import csv
import platform
import re
import sys
import time
import unicodedata
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
sys.stdout.reconfigure(encoding="utf-8")

from src import config  # noqa: E402
from src.ingestion.extraction import pages_scannees_en_images  # noqa: E402
from src.ingestion.inventaire import charger_inventaire  # noqa: E402
from src.ingestion.ocr import LICENCES, moteur_ocr  # noqa: E402
from scripts._bench import ecrire_lignes_benchmark, MesureMemoire  # noqa: E402


def normaliser(t: str) -> str:
    t = unicodedata.normalize("NFC", t).replace("’", "'").replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", t).strip()


def mots(t: str) -> list[str]:
    return re.findall(r"[\wÀ-ÿ]+", normaliser(t).lower())


def cer(ref: str, hyp: str) -> float:
    from rapidfuzz.distance import Levenshtein
    ref, hyp = normaliser(ref), normaliser(hyp)
    return Levenshtein.distance(ref, hyp) / max(len(ref), 1)


def rappel_mots(ref: str, hyp: str) -> float:
    from collections import Counter
    r, h = Counter(mots(ref)), Counter(mots(hyp))
    return sum(min(n, h[w]) for w, n in r.items()) / max(sum(r.values()), 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--moteurs", default="tesseract,easyocr")
    args = ap.parse_args()
    inv = charger_inventaire(config.CORPUS)
    scannes = [d for d in inv.values() if d.est_scanne]
    pages = []
    for d in scannes:
        for i, png in enumerate(pages_scannees_en_images(config.CORPUS / d.fichier, dpi=300), start=1):
            ref = (RACINE / "eval" / "ocr_verite" / f"{d.document_id}_p{i}.txt").read_text(encoding="utf-8")
            pages.append((d.document_id, i, png, ref))
    print(f"{len(pages)} pages scannées ({', '.join(d.document_id for d in scannes)})")

    detail, synthese = [], []
    for nom in args.moteurs.split(","):
        mem = MesureMemoire()
        with mem:
            t0 = time.perf_counter()
            try:
                moteur = moteur_ocr(nom, gpu=config.device() == "cuda")
            except Exception as e:
                print(f"  {nom} indisponible : {e}")
                continue
            t_charge = time.perf_counter() - t0
            cers, rappels, t_pages = [], [], 0.0
            for did, i, png, ref in pages:
                t1 = time.perf_counter()
                hyp = moteur.lire(png)
                dt = time.perf_counter() - t1
                t_pages += dt
                c, r = cer(ref, hyp), rappel_mots(ref, hyp)
                cers.append(c); rappels.append(r)
                detail.append(dict(moteur=nom, document_id=did, page=i, cer=f"{c:.3f}", mots_retrouves=f"{r:.3f}",
                                   temps_s=f"{dt:.1f}", extrait=normaliser(hyp)[:160]))
        cer_moy, rap_moy = sum(cers) / len(cers), sum(rappels) / len(rappels)
        print(f"  {nom:10s} CER={cer_moy:.3f}  mots retrouvés={rap_moy:.1%}  "
              f"temps={t_pages:.1f}s (+{t_charge:.1f}s chargement)  mémoire≈{mem.pic_mo:.0f} Mo")
        synthese.append(dict(nom=nom, cer=cer_moy, rappel=rap_moy, temps=t_pages, charge=t_charge,
                             mem=mem.pic_mo, version=getattr(moteur, "version", "")))

    if not synthese:
        sys.exit("aucun moteur OCR disponible")
    # Règle de décision : la recherche indexe des mots, donc la part de mots retrouvés prime ;
    # à 1 point près, on départage par le CER puis par le temps.
    top = max(s["rappel"] for s in synthese)
    candidats = [s for s in synthese if s["rappel"] >= top - 0.01]
    meilleur = min(candidats, key=lambda s: (round(s["cer"], 2), s["temps"]))
    machine = f"{platform.system()} {platform.machine()}, {config.device().upper()}"
    lignes = []
    for s in synthese:
        lignes.append({
            "composant": "OCR", "option": f"{s['nom']} {s['version']}".strip(),
            "qualite": f"CER {s['cer']:.1%} ; {s['rappel']:.1%} des mots retrouvés ({len(pages)} pages scannées)",
            "temps": f"{s['temps']:.1f} s pour {len(pages)} pages (+{s['charge']:.1f} s de chargement)",
            "memoire": f"{s['mem']:.0f} Mo (pic RAM, processus + sous-processus)",
            "licence": LICENCES.get(s["nom"], "?"),
            "decision": "Retenu" if s is meilleur else "Écarté",
            "conditions": f"mêmes pages à 300 dpi, même machine ({machine})",
        })
    ecrire_lignes_benchmark("OCR", lignes)
    with open(RACINE / "eval" / "benchmark_ocr_detail.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(detail[0].keys()))
        w.writeheader(); w.writerows(detail)
    print(f"Retenu : {meilleur['nom']} → mettre OCR_MOTEUR={meilleur['nom']} dans .env")


if __name__ == "__main__":
    main()
