"""Descarga los datasets no comerciales de IMDb y arma la tabla de películas.

Uso (desde la raíz del repo):
    python -m src.ingest.imdb            # descarga si falta y arma el parquet (si ya está, solo lo rearma)
    python -m src.ingest.imdb --force    # vuelve a descargar todo

Salidas:
    data/raw/imdb/*.tsv.gz               archivos originales (no versionados)
    data/raw/imdb/_descarga.json         fecha de la descarga (las notas son una foto)
    data/interim/imdb_movies.parquet     películas con nota, votos y directores

Los datasets son solo para uso personal y no comercial:
https://developer.imdb.com/non-commercial-datasets/
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from src.config import DATA_INTERIM, DATA_RAW, USER_AGENT

BASE_URL = "https://datasets.imdbws.com/"
FILES = ["title.basics.tsv.gz", "title.ratings.tsv.gz", "title.crew.tsv.gz"]
RAW_DIR = DATA_RAW / "imdb"
OUT = DATA_INTERIM / "imdb_movies.parquet"


def download(force: bool = False, raw_dir: Path = RAW_DIR) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        dest = raw_dir / name
        if dest.exists() and not force:
            print(f"  {name}: ya está, no se descarga (usá --force para renovarlo)")
            continue
        tmp = dest.with_suffix(dest.suffix + ".part")
        req = urllib.request.Request(BASE_URL + name, headers={"User-Agent": USER_AGENT})
        print(f"  {name}: descargando...", end="", flush=True)
        with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f, length=1 << 20)
        tmp.replace(dest)
        print(f" {dest.stat().st_size / 1e6:.0f} MB")
    (raw_dir / "_descarga.json").write_text(json.dumps(
        {"fecha_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
         "archivos": FILES}, indent=2))


def _read_tsv(path: Path) -> str:
    """Expresión de DuckDB para leer un TSV de IMDb.

    IMDb no usa comillas (hay títulos con comillas sueltas) y marca los
    faltantes con \\N. Se lee todo como texto y se castea después.
    """
    p = path.as_posix()
    return (f"read_csv('{p}', delim='\t', header=true, quote='', escape='', "
            f"nullstr='\\N', all_varchar=true)")


def build_movies(raw_dir: Path = RAW_DIR, out: Path = OUT) -> int:
    """Películas (titleType = movie, no adultas) con nota, votos y directores."""
    out.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"""
        COPY (
            SELECT
                b.tconst,
                b.primaryTitle                     AS title,
                b.originalTitle                    AS original_title,
                TRY_CAST(b.startYear AS INTEGER)   AS year,
                TRY_CAST(b.runtimeMinutes AS INTEGER) AS runtime,
                b.genres,
                TRY_CAST(r.averageRating AS DOUBLE) AS rating,
                TRY_CAST(r.numVotes AS INTEGER)    AS votes,
                c.directors
            FROM {_read_tsv(raw_dir / 'title.basics.tsv.gz')} AS b
            JOIN {_read_tsv(raw_dir / 'title.ratings.tsv.gz')} AS r USING (tconst)
            LEFT JOIN {_read_tsv(raw_dir / 'title.crew.tsv.gz')} AS c USING (tconst)
            WHERE b.titleType = 'movie' AND b.isAdult = '0'
        ) TO '{out.as_posix()}' (FORMAT parquet)
    """)
    n = con.execute(f"SELECT count(*) FROM read_parquet('{out.as_posix()}')").fetchone()[0]
    con.close()
    return n


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="volver a descargar aunque ya estén")
    args = ap.parse_args(argv)

    print("1/2 Descarga de IMDb")
    download(force=args.force)
    print("2/2 Tabla de películas")
    n = build_movies()
    print(f"  {n:,} películas con nota -> {OUT.relative_to(OUT.parents[2])}")


if __name__ == "__main__":
    sys.exit(main())