"""Outils communs aux benchmarks : mesure du pic mémoire et écriture de eval/benchmark_outils.csv."""
from __future__ import annotations

import csv
import threading
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
FICHIER = RACINE / "eval" / "benchmark_outils.csv"
COLONNES = ["composant", "option", "qualite", "temps", "memoire", "licence", "decision", "conditions"]


class MesureMemoire:
    """Pic de mémoire résidente (RSS) du processus pendant le bloc, en Mo, au-dessus du niveau de départ."""

    def __init__(self, intervalle: float = 0.05):
        import psutil
        self._p = psutil.Process()
        self._intervalle = intervalle
        self.pic_mo = 0.0

    def _rss(self) -> int:
        """RSS du processus + de ses sous-processus (Tesseract tourne dans un processus enfant)."""
        total = self._p.memory_info().rss
        for c in self._p.children(recursive=True):
            try:
                total += c.memory_info().rss
            except Exception:
                pass
        return total

    def _boucle(self):
        while not self._stop.is_set():
            self._pic = max(self._pic, self._rss())
            self._stop.wait(self._intervalle)

    def __enter__(self):
        self._base = self._rss()
        self._pic = self._base
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._boucle, daemon=True)
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._t.join()
        self._pic = max(self._pic, self._rss())
        self.pic_mo = (self._pic - self._base) / 1e6
        return False


def ecrire_lignes_benchmark(composant: str, lignes: list[dict]):
    """Remplace les lignes du composant dans benchmark_outils.csv (les autres composants sont conservés)."""
    existantes = []
    if FICHIER.exists():
        with open(FICHIER, encoding="utf-8", newline="") as fh:
            existantes = [r for r in csv.DictReader(fh) if r.get("composant") != composant]
    FICHIER.parent.mkdir(parents=True, exist_ok=True)
    with open(FICHIER, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLONNES)
        w.writeheader()
        for r in existantes + lignes:
            w.writerow({k: r.get(k, "") for k in COLONNES})
