"""Benchmark des encodeurs texte-image compatibles CLIP (au moins 2 modèles, mêmes conditions).

    python scripts/benchmark_clip.py

Qualité : sur eval/questions_figures.csv (20 descriptions en français), nombre de figures attendues
retrouvées dans les 5 premiers résultats de la collection images ; en complément, recherche par photo
(6 photos de eval/photos : bonne photo de référence au 1er rang).
Temps : chargement + encodage des images du corpus. Mémoire : pic RAM pendant le chargement et l'encodage.
Le modèle retenu est écrit dans data/encodeur_image_retenu.txt (utilisé par ingest.py si ENCODEUR_IMAGE est vide).
"""
from __future__ import annotations

import csv
import gc
import platform
import sys
import time
from pathlib import Path

import numpy as np

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
sys.stdout.reconfigure(encoding="utf-8")

from src import config  # noqa: E402
from src.indexation.encodeurs import ENCODEURS_IMAGE, encodeur_image  # noqa: E402
from src.ingestion.stockage import lire_elements  # noqa: E402
from scripts._bench import MesureMemoire, ecrire_lignes_benchmark  # noqa: E402
from scripts.evaluer_recherche import parse_attendus  # noqa: E402

PHOTOS_TEST = {  # photo de la question -> photo de référence attendue dans le corpus
    "q01_panneau_ge.jpg": "photo_panneau_ge_a", "q02_ecran_onduleur.jpg": "photo_ecran_alarme_ups_b",
    "q03_bloc_batterie.jpg": "photo_batteries_ups_b", "q04_panneau_onduleur.jpg": "photo_panneau_ups_a",
    "q05_plaque.jpg": "photo_plaque_ge_a", "q06_voyant_orange.jpg": "photo_panneau_ge_b",
}


def main():
    elements = lire_elements()
    if not elements:
        print("data/elements.jsonl absent : extraction des images du corpus (sans OCR ni index)…")
        from src.ingestion.pipeline import ingerer_corpus

        class SansOcr:  # le benchmark n'utilise que les images : l'OCR est inutile ici
            nom = "aucun"

            def lire(self, png):
                return ""
        elements, _ = ingerer_corpus(config.CORPUS, ocr=SansOcr())
    visuels = [e for e in elements if e.est_visuel and e.image]
    with open(RACINE / "eval" / "questions_figures.csv", encoding="utf-8", newline="") as fh:
        questions = list(csv.DictReader(fh))
    print(f"{len(visuels)} images à encoder, {len(questions)} questions, {len(PHOTOS_TEST)} photos de test, "
          f"device={config.device()}")

    synthese = []
    for nom in ENCODEURS_IMAGE:
        gc.collect()
        mem = MesureMemoire()
        with mem:
            t0 = time.perf_counter()
            enc = encodeur_image(nom)
            t_charge = time.perf_counter() - t0
            t1 = time.perf_counter()
            vi = enc.encoder_images([config.RACINE / e.image for e in visuels])
            t_images = time.perf_counter() - t1
            vq = enc.encoder_textes([q["question"] for q in questions])
            vp = enc.encoder_images([RACINE / "eval" / "photos" / p for p in PHOTOS_TEST])
        sims = vq @ vi.T
        trouves, detail = 0, []
        for q, s in zip(questions, sims):
            top = [(visuels[i].document_id, visuels[i].page) for i in np.argsort(-s)[:5]]
            ok = any(t in parse_attendus(q["elements_attendus"]) for t in top)
            trouves += ok
            detail.append((q["figure_id"], ok, top[0]))
        sp = vp @ vi.T
        photos_ok = sum(visuels[int(np.argmax(s))].document_id == attendu for s, attendu in zip(sp, PHOTOS_TEST.values()))
        print(f"  {nom:22s} figures {trouves}/{len(questions)} (top 5) · photos {photos_ok}/{len(PHOTOS_TEST)} (rang 1) · "
              f"encodage {t_images:.1f} s (+{t_charge:.1f} s chargement) · mémoire ≈ {mem.pic_mo:.0f} Mo")
        for fid, ok, top1 in detail:
            if not ok:
                print(f"      manqué {fid} (1er résultat : {top1[0]} p.{top1[1]})")
        synthese.append(dict(nom=nom, trouves=trouves, photos=photos_ok, t=t_images, charge=t_charge, mem=mem.pic_mo))
        del enc
        gc.collect()

    meilleur = max(synthese, key=lambda s: (s["trouves"], s["photos"], -s["t"]))
    machine = f"{platform.system()} {platform.machine()}, {config.device().upper()}"
    ecrire_lignes_benchmark("Encodeur texte-image", [{
        "composant": "Encodeur texte-image", "option": s["nom"] + " — " + ENCODEURS_IMAGE[s["nom"]][0],
        "qualite": f"{s['trouves']} figures attendues retrouvées sur {len(questions)} (top 5) ; "
                   f"{s['photos']}/{len(PHOTOS_TEST)} photos reconnues (rang 1)",
        "temps": f"{s['t']:.1f} s pour {len(visuels)} images (+{s['charge']:.1f} s de chargement)",
        "memoire": f"{s['mem']:.0f} Mo (pic RAM)", "licence": ENCODEURS_IMAGE[s["nom"]][1],
        "decision": "Retenu" if s is meilleur else "Écarté",
        "conditions": f"mêmes {len(visuels)} images et 20 questions, même machine ({machine})"} for s in synthese])
    config.DONNEES.mkdir(parents=True, exist_ok=True)
    (config.DONNEES / "encodeur_image_retenu.txt").write_text(meilleur["nom"], encoding="utf-8")
    print(f"Retenu : {meilleur['nom']} (écrit dans data/encodeur_image_retenu.txt, utilisé par ingest.py)")


if __name__ == "__main__":
    main()