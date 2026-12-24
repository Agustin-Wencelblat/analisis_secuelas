"""Tags y reviews de IMDb del MovieLens Tag Genome 2021 (fase 3, cine).

Antes de correrlo, bajá a mano el zip (1,8 GB) de
https://grouplens.org/datasets/movielens/tag-genome-2021/ y dejalo en
data/raw/genome_2021.zip. No hace falta descomprimirlo: el script lo lee directo.

Uso (desde la raíz del repo, con data/processed armado):
    python -m src.ingest.genome
    python -m src.ingest.genome --zip D:/descargas/genome_2021.zip

Salidas:
    data/interim/genome_tags.parquet     relevancia de cada tag (0 a 1) para las películas del análisis
    data/interim/resenas_cine.parquet    hasta 40 reviews por película, elegidas al azar
    data/interim/genome_resumen.json     cuántas películas y reviews se encontraron

Solo se guardan las películas de los pares de cine (muestra principal) y las
de control (la siguiente película original del director). Los datos de
GroupLens son para investigación: no se suben al repo.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import DATA_INTERIM, DATA_PROCESSED, DATA_RAW, PorQueRules as R

ZIP_PATH = DATA_RAW / "genome_2021.zip"
TAGS_PATH = DATA_INTERIM / "genome_tags.parquet"
RESENAS_PATH = DATA_INTERIM / "resenas_cine.parquet"
RESUMEN_PATH = DATA_INTERIM / "genome_resumen.json"


def tconst(imdb_id) -> str | None:
    """'0114709', 114709 o 'tt0114709' -> 'tt0114709'."""
    if imdb_id is None or (isinstance(imdb_id, float) and np.isnan(imdb_id)):
        return None
    s = str(imdb_id).strip()
    if s.startswith("tt"):
        s = s[2:]
    if not s.isdigit():
        return None
    return "tt" + s.zfill(7)


def peliculas_del_analisis(processed: Path = DATA_PROCESSED) -> set[str]:
    p = pd.read_parquet(processed / "cine_pares.parquet")
    p = p[p.grupo == "principal"]
    d = pd.read_parquet(processed / "cine_director.parquet")
    return set(p.tconst_1) | set(p.tconst_2) | set(d.tconst_sig)


def _miembro(z: zipfile.ZipFile, sufijo: str) -> str:
    nombres = [n for n in z.namelist() if n.replace("\\", "/").endswith(sufijo)]
    if not nombres:
        raise FileNotFoundError(f"no encontré '{sufijo}' dentro del zip")
    return min(nombres, key=len)


def _json_lines(z: zipfile.ZipFile, sufijo: str):
    with z.open(_miembro(z, sufijo)) as f:
        for linea in io.TextIOWrapper(f, encoding="utf-8"):
            linea = linea.strip()
            if linea:
                yield json.loads(linea)


def leer_metadata(z: zipfile.ZipFile, buscadas: set[str]) -> dict[int, str]:
    """item_id -> tconst, solo para las películas buscadas."""
    out = {}
    for m in _json_lines(z, "raw/metadata.json"):
        t = tconst(m.get("imdbId"))
        if t in buscadas:
            out[int(m["item_id"])] = t
    return out


def leer_tags(z: zipfile.ZipFile, items: dict[int, str]) -> pd.DataFrame:
    partes = []
    with z.open(_miembro(z, "scores/glmer.csv")) as f:
        for ch in pd.read_csv(f, chunksize=1_000_000, dtype={"tag": str, "item_id": int, "score": float}):
            ch = ch[ch.item_id.isin(items)]
            if len(ch):
                partes.append(ch)
    df = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=["tag", "item_id", "score"])
    df["tconst"] = df.item_id.map(items)
    return df[["tconst", "tag", "score"]].sort_values(["tconst", "tag"]).reset_index(drop=True)


def muestrear_resenas(lineas, items: dict[int, str], k: int = R.RESENAS_GUARDADAS_CINE,
                      min_chars: int = R.MIN_CARACTERES, seed: int = R.SEED) -> pd.DataFrame:
    """Muestra al azar de hasta k reviews por película (reservorio), con orden al azar.

    `lineas` es un iterable de dicts {item_id, txt}. El resultado no depende de
    cuántas reviews tenga cada película más allá de k.
    """
    rng = np.random.default_rng(seed)
    res: dict[int, list] = {}
    vistas: dict[int, int] = {}
    for i, r in enumerate(lineas):
        item = int(r["item_id"])
        if item not in items:
            continue
        txt = (r.get("txt") or "").strip()
        if len(txt) < min_chars:
            continue
        n = vistas.get(item, 0) + 1
        vistas[item] = n
        caja = res.setdefault(item, [])
        if len(caja) < k:
            caja.append((i, txt))
        else:
            j = int(rng.integers(0, n))
            if j < k:
                caja[j] = (i, txt)
    filas = []
    for item in sorted(res):
        caja = res[item]
        orden = rng.permutation(len(caja))
        for pos, idx in enumerate(orden):
            linea, txt = caja[idx]
            filas.append({"tconst": items[item], "resena_id": f"imdb-{item}-{linea}", "orden": pos,
                          "texto": txt, "n_disponibles": vistas[item]})
    cols = ["tconst", "resena_id", "orden", "texto", "n_disponibles"]
    return pd.DataFrame(filas, columns=cols)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zip", type=Path, default=ZIP_PATH)
    args = ap.parse_args(argv)
    if not args.zip.exists():
        print(f"No encontré {args.zip}. Bajalo de https://grouplens.org/datasets/movielens/tag-genome-2021/")
        return 1

    buscadas = peliculas_del_analisis()
    print(f"Películas del análisis: {len(buscadas)}")
    with zipfile.ZipFile(args.zip) as z:
        items = leer_metadata(z, buscadas)
        print(f"  en el Tag Genome: {len(items)}")
        print("Leyendo relevancia de tags (unos minutos)...")
        tags = leer_tags(z, items)
        print(f"  {tags.tconst.nunique()} películas con tags, {tags.tag.nunique()} tags")
        print("Muestreando reviews (unos minutos)...")
        res = muestrear_resenas(_json_lines(z, "raw/reviews.json"), items)
        print(f"  {res.tconst.nunique()} películas con reviews, {len(res)} reviews guardadas")

    DATA_INTERIM.mkdir(parents=True, exist_ok=True)
    tags.to_parquet(TAGS_PATH, index=False)
    res.to_parquet(RESENAS_PATH, index=False)
    resumen = {"peliculas_buscadas": len(buscadas), "en_genome": len(items),
               "con_tags": int(tags.tconst.nunique()), "tags": int(tags.tag.nunique()),
               "con_resenas": int(res.tconst.nunique()), "resenas_guardadas": int(len(res))}
    RESUMEN_PATH.write_text(json.dumps(resumen, indent=2), encoding="utf-8")
    print(f"Listo: {TAGS_PATH.name}, {RESENAS_PATH.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())