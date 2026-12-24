"""Reviews de AniList para las temporadas de los pares de anime (fase 3).

Uso (desde la raíz del repo, con data/processed armado):
    python -m src.ingest.anilist_resenas            # ~1.100 temporadas: unos 45 minutos
    python -m src.ingest.anilist_resenas --limite 20  # prueba con 20 temporadas

Salida:
    data/interim/resenas_anime.parquet   una fila por review, con orden al azar dentro de cada temporada

Usa el mismo cliente que la fase 1 (límite de pedidos, reintentos y caché en
data/cache/anilist/consultas), así que si se corta se puede volver a correr y
retoma donde quedó. No se guarda quién escribió cada review.
"""

from __future__ import annotations

import argparse
import re
import sys
import time

import numpy as np
import pandas as pd

from src.config import DATA_INTERIM, DATA_PROCESSED, PorQueRules as R
from src.ingest.anilist import AniListClient

RESENAS_PATH = DATA_INTERIM / "resenas_anime.parquet"

QUERY = """
query ($mediaId: Int, $page: Int) {
  Page(page: $page, perPage: 50) {
    pageInfo { hasNextPage }
    reviews(mediaId: $mediaId, sort: ID) {
      id mediaId score summary body(asHtml: false) createdAt
    }
  }
}
"""

_PATRONES = [
    (re.compile(r"(?:img|image|youtube|webm)\d*%?\s*\(\s*[^)]*\)", re.I), " "),   # img220(url), youtube(id)
    (re.compile(r"!\[[^\]]*\]\([^)]*\)"), " "),                                    # imágenes markdown
    (re.compile(r"\[([^\]]*)\]\([^)]*\)"), r"\1"),                                 # links: deja el texto
    (re.compile(r"<[^>]+>"), " "),                                                 # html
    (re.compile(r"https?://\S+"), " "),
    (re.compile(r"~!|!~|~~~|__|\*\*|~~|#+\s"), " "),                               # spoilers, centrado, negrita, títulos
    (re.compile(r"&nbsp;|&amp;|&quot;|&#39;"), " "),
    (re.compile(r"\s+"), " "),
]


def limpiar(texto: str | None) -> str:
    s = texto or ""
    for pat, rep in _PATRONES:
        s = pat.sub(rep, s)
    return s.strip()


def temporadas_del_analisis(processed=DATA_PROCESSED) -> list[int]:
    p = pd.read_parquet(processed / "anime_pares.parquet")
    p = p[p.grupo.isin(["principal", "programada"]) & ~(p.brecha_meses < 0)]
    return sorted(set(p.id_1.astype(int)) | set(p.id_2.astype(int)))


def bajar_resenas(client: AniListClient, media_id: int, max_paginas: int = R.PAGINAS_ANILIST) -> list[dict]:
    filas = []
    for page in range(1, max_paginas + 1):
        data = client.query(QUERY, {"mediaId": int(media_id), "page": page})["Page"]
        filas.extend(data.get("reviews") or [])
        if not data.get("pageInfo", {}).get("hasNextPage"):
            break
    return filas


def armar_tabla(crudas: dict[int, list[dict]], seed: int = R.SEED, min_chars: int = R.MIN_CARACTERES) -> pd.DataFrame:
    """Una fila por review con texto limpio; `orden` es al azar dentro de cada temporada,
    con semilla fija por temporada (no depende de qué otras temporadas se bajaron)."""
    filas = []
    for media_id in sorted(crudas):
        rs = []
        for r in crudas[media_id]:
            txt = limpiar(r.get("body"))
            if len(txt) < min_chars:
                continue
            rs.append({"id_media": int(media_id), "resena_id": f"anilist-{r['id']}", "texto": txt,
                       "resumen": limpiar(r.get("summary")), "puntaje": r.get("score"),
                       "creada": r.get("createdAt")})
        rng = np.random.default_rng([seed, int(media_id)])
        for pos, idx in enumerate(rng.permutation(len(rs))):
            fila = rs[idx]
            fila["orden"] = pos
            fila["n_disponibles"] = len(rs)
            filas.append(fila)
    cols = ["id_media", "resena_id", "orden", "texto", "resumen", "puntaje", "creada", "n_disponibles"]
    return pd.DataFrame(filas, columns=cols)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limite", type=int, default=None, help="bajar solo las primeras N temporadas (prueba)")
    args = ap.parse_args(argv)

    ids = temporadas_del_analisis()
    if args.limite:
        ids = ids[: args.limite]
    client = AniListClient()
    print(f"Temporadas: {len(ids)}. A ~28 pedidos por minuto, unos {len(ids) / 28:.0f} minutos sin caché.")
    t0, crudas = time.time(), {}
    for i, mid in enumerate(ids, 1):
        crudas[mid] = bajar_resenas(client, mid)
        if i % 50 == 0 or i == len(ids):
            print(f"  {i}/{len(ids)} temporadas, {client.n_requests} pedidos, {client.n_cached} de caché, "
                  f"{(time.time() - t0) / 60:.0f} min")
    df = armar_tabla(crudas)
    DATA_INTERIM.mkdir(parents=True, exist_ok=True)
    df.to_parquet(RESENAS_PATH, index=False)
    con = df.id_media.nunique()
    print(f"Listo: {len(df)} reviews de {con} temporadas ({len(ids) - con} sin reviews útiles) -> {RESENAS_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())