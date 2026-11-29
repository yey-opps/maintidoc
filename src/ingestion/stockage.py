"""Conservation des originaux et des métadonnées.

- Toujours : figures en PNG dans data/figures/<document_id>/ et éléments dans data/elements.jsonl.
- Si STOCKAGE_DISTANT=1 (services de docker-compose) : originaux et figures copiés dans MinIO,
  métadonnées des éléments dans PostgreSQL (table elements). En cas d'indisponibilité, l'ingestion
  continue en local et le signale.
"""
from __future__ import annotations

import io
import json
import logging
from pathlib import Path

from .. import config
from .elements import Element

log = logging.getLogger("maintidoc.stockage")


def chemin_relatif(p: Path) -> str:
    p = Path(p).resolve()
    try:
        return p.relative_to(config.RACINE).as_posix()
    except ValueError:
        return p.as_posix()


def enregistrer_figure(document_id: str, nom: str, png: bytes) -> str:
    dossier = config.DOSSIER_FIGURES / document_id
    dossier.mkdir(parents=True, exist_ok=True)
    f = dossier / f"{nom}.png"
    f.write_bytes(png)
    return chemin_relatif(f)


def ecrire_elements(elements: list[Element], fichier: Path | None = None) -> Path:
    fichier = Path(fichier or config.FICHIER_ELEMENTS)
    fichier.parent.mkdir(parents=True, exist_ok=True)
    with open(fichier, "w", encoding="utf-8") as fh:
        for e in elements:
            d = e.payload()
            d["texte_index"] = e.texte_index
            fh.write(json.dumps(d, ensure_ascii=False) + "\n")
    return fichier


def lire_elements(fichier: Path | None = None) -> list[Element]:
    fichier = Path(fichier or config.FICHIER_ELEMENTS)
    if not fichier.exists():
        return []
    with open(fichier, encoding="utf-8") as fh:
        return [Element.depuis_dict(json.loads(l)) for l in fh if l.strip()]


class StockageDistant:
    """MinIO (fichiers) + PostgreSQL (métadonnées). Toute erreur désactive proprement le service concerné."""

    def __init__(self):
        self.minio = None
        self.pg = None
        if not config.STOCKAGE_DISTANT:
            return
        if config.MINIO_ACCESS_KEY and config.MINIO_SECRET_KEY:
            try:
                from minio import Minio
                cli = Minio(config.MINIO_ENDPOINT, access_key=config.MINIO_ACCESS_KEY,
                            secret_key=config.MINIO_SECRET_KEY, secure=False)
                if not cli.bucket_exists(config.MINIO_BUCKET):
                    cli.make_bucket(config.MINIO_BUCKET)
                self.minio = cli
            except Exception as e:
                log.warning("MinIO indisponible (%s) : fichiers conservés en local uniquement.", e)
        if config.POSTGRES_DSN:
            try:
                import psycopg
                self.pg = psycopg.connect(config.POSTGRES_DSN, autocommit=True, connect_timeout=5)
                self.pg.execute("""
                    CREATE TABLE IF NOT EXISTS elements (
                        element_id TEXT PRIMARY KEY,
                        document_id TEXT NOT NULL,
                        version TEXT, page INT, type_element TEXT,
                        famille TEXT, groupes_acces TEXT[], equipement_id TEXT[],
                        legende TEXT, image_uri TEXT, metadonnees JSONB)""")
            except Exception as e:
                log.warning("PostgreSQL indisponible (%s) : métadonnées conservées dans data/elements.jsonl.", e)
                self.pg = None

    @property
    def actif(self) -> bool:
        return bool(self.minio or self.pg)

    def etat(self) -> str:
        return f"MinIO={'oui' if self.minio else 'non'}, PostgreSQL={'oui' if self.pg else 'non'}"

    def deposer_fichier(self, chemin_local: Path, cle: str) -> str:
        if not self.minio:
            return ""
        try:
            data = Path(chemin_local).read_bytes()
            ctype = "application/pdf" if cle.endswith(".pdf") else ("image/png" if cle.endswith(".png") else "image/jpeg")
            self.minio.put_object(config.MINIO_BUCKET, cle, io.BytesIO(data), len(data), content_type=ctype)
            return f"s3://{config.MINIO_BUCKET}/{cle}"
        except Exception as e:
            log.warning("échec dépôt MinIO %s : %s", cle, e)
            return ""

    def enregistrer_elements(self, elements: list[Element], uris: dict[str, str]):
        if not self.pg:
            return
        from psycopg.types.json import Jsonb
        with self.pg.cursor() as cur:
            for e in elements:
                cur.execute(
                    """INSERT INTO elements (element_id, document_id, version, page, type_element, famille,
                           groupes_acces, equipement_id, legende, image_uri, metadonnees)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (element_id) DO UPDATE SET metadonnees = EXCLUDED.metadonnees,
                           image_uri = EXCLUDED.image_uri, groupes_acces = EXCLUDED.groupes_acces""",
                    (e.element_id, e.document_id, e.version, e.page, e.type_element, e.famille,
                     e.groupes_acces, e.equipement_id, e.legende, uris.get(e.element_id, ""), Jsonb(e.payload())))

    def vider(self):
        if self.pg:
            self.pg.execute("TRUNCATE elements")
