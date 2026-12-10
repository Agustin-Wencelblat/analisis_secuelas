"""Tablas finales de cine para el análisis.

Uso (desde la raíz del repo, después de `python -m src.viability.cine`):
    python -m src.build.cine

Salidas (data/processed/):
    cine_pares.parquet          pares de la muestra principal y secuelas tardías, con covariables
    cine_referencia.parquet     población de referencia para mu(X), con las mismas covariables
    cine_director.parquet       control: siguiente película del director de la parte 1 que no es secuela

El diccionario de cada columna está en docs/datos.md.
"""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from src.config import DATA_INTERIM, DATA_PROCESSED, CineRules as R
from src.ingest.imdb import OUT as MOVIES_PATH

PAIRS_IN = DATA_INTERIM / "cine_pares.parquet"
REF_IN = DATA_INTERIM / "cine_referencia.parquet"
PAIRS_OUT = DATA_PROCESSED / "cine_pares.parquet"
REF_OUT = DATA_PROCESSED / "cine_referencia.parquet"
DIRECTOR_OUT = DATA_PROCESSED / "cine_director.parquet"

GENRES = ["Action", "Adventure", "Animation", "Comedy", "Crime", "Drama", "Family",
          "Fantasy", "Horror", "Mystery", "Romance", "Sci-Fi", "Thriller"]


def genre_dummies(genres: pd.Series, prefix: str = "gen_") -> pd.DataFrame:
    """Una columna booleana por género frecuente (IMDb da hasta 3 por película)."""
    g = genres.fillna("").astype(str).str.split(",")
    return pd.DataFrame({f"{prefix}{x.lower().replace('-', '_')}": g.apply(lambda l: x in l)
                         for x in GENRES}, index=genres.index)


def _directors(s) -> set[str]:
    return set(s.split(",")) if isinstance(s, str) and s else set()


def build_pairs(pairs: pd.DataFrame, movies: pd.DataFrame) -> pd.DataFrame:
    p = pairs[pairs.principal | pairs.tardia].copy()
    p["grupo"] = np.where(p.principal, "principal", "tardia")
    runtime = movies.set_index("tconst").runtime
    p["duracion_1"] = p.tconst_1.map(runtime)
    p["duracion_2"] = p.tconst_2.map(runtime)
    p["decada_1"] = (p.anio_1 // 10 * 10).astype(int)
    p["log_votos_1"] = np.log10(p.votos_1)
    p["log_votos_2"] = np.log10(p.votos_2)
    p["mismo_director"] = [bool(_directors(a) & _directors(b))
                           for a, b in zip(p.directores_1, p.directores_2)]
    p = pd.concat([p, genre_dummies(p.generos_1)], axis=1)
    cols = (["grupo", "franquicia", "universo", "parte", "n_franquicia",
             "tconst_1", "titulo_1", "anio_1", "decada_1", "nota_1", "votos_1", "log_votos_1",
             "duracion_1", "generos_1", "directores_1",
             "tconst_2", "titulo_2", "anio_2", "nota_2", "votos_2", "log_votos_2",
             "duracion_2", "generos_2", "directores_2",
             "brecha_anios", "mismo_director", "mismo_anio", "vinculo_directo", "reordenado",
             "ramificada", "ciclo", "sagas_en_universo", "serie_qid"]
            + [c for c in p.columns if c.startswith("gen_")])
    return p[cols].reset_index(drop=True)


def build_reference(ref: pd.DataFrame) -> pd.DataFrame:
    r = ref.copy()
    r["decada"] = (r.year // 10 * 10).astype(int)
    r["log_votos"] = np.log10(r.votes)
    r = pd.concat([r, genre_dummies(r.genres)], axis=1)
    cols = (["tconst", "title", "year", "decada", "rating", "votes", "log_votos", "runtime",
             "genres", "directors", "tiene_secuela"]
            + [c for c in r.columns if c.startswith("gen_")])
    return r[cols].rename(columns={"title": "titulo", "year": "anio", "rating": "nota",
                                   "votes": "votos", "runtime": "duracion", "genres": "generos",
                                   "directors": "directores"}).reset_index(drop=True)


def director_next(pairs_main: pd.DataFrame, movies: pd.DataFrame, all_sequels: set[str]) -> pd.DataFrame:
    """Para cada par, la primera película posterior del director de la parte 1
    que no es secuela de nada, con al menos el mínimo de votos y que no es un
    documental.

    Sirve de control: la película siguiente del mismo director pasa por la
    misma selección por el éxito de la parte 1, pero no es secuela.
    """
    m = movies[movies.year.notna() & movies.directors.notna() & (movies.votes >= R.MIN_VOTES)].copy()
    m = m[~m.genres.fillna("").str.split(",").apply(lambda l: any(g in l for g in R.EXCLUDE_GENRES))]
    m = m[~m.tconst.isin(all_sequels)]
    m["director"] = m.directors.str.split(",")
    e = (m.explode("director")[["director", "tconst", "title", "year", "rating", "votes"]]
         .sort_values(["director", "year", "tconst"]).reset_index(drop=True))
    d_arr, y_arr, t_arr = e.director.to_numpy(), e.year.to_numpy(dtype=float), e.tconst.to_numpy()
    cuts = np.flatnonzero(d_arr[1:] != d_arr[:-1]) + 1
    bounds = np.concatenate([[0], cuts, [len(e)]])
    span = {d_arr[a]: (a, b) for a, b in zip(bounds[:-1], bounds[1:]) if a < b}

    rows = []
    for r in pairs_main.itertuples():
        dirs = r.directores_1.split(",") if isinstance(r.directores_1, str) and r.directores_1 else []
        best = None   # (director, índice en e)
        for d in dirs:
            if d not in span:
                continue
            a, b = span[d]
            k = a + int(np.searchsorted(y_arr[a:b], r.anio_1, side="right"))
            while k < b and t_arr[k] == r.tconst_2:
                k += 1
            if k < b and (best is None or y_arr[k] < y_arr[best[1]]):
                best = (d, k)
        if best is None:
            continue
        d, k = best
        n = e.iloc[k]
        rows.append({"tconst_1": r.tconst_1, "tconst_2": r.tconst_2, "director": d,
                     "tconst_sig": n.tconst, "titulo_sig": n.title, "anio_sig": int(n.year),
                     "nota_sig": float(n.rating), "votos_sig": int(n.votes),
                     "brecha_sig": int(n.year) - int(r.anio_1)})
    return pd.DataFrame(rows, columns=["tconst_1", "tconst_2", "director", "tconst_sig", "titulo_sig",
                                       "anio_sig", "nota_sig", "votos_sig", "brecha_sig"])


def main(argv: list[str] | None = None) -> int:
    for p, cmd in [(PAIRS_IN, "python -m src.viability.cine"), (MOVIES_PATH, "python -m src.ingest.imdb")]:
        if not p.exists():
            print(f"Falta {p.name}. Corré primero: {cmd}")
            return 1
    pairs = pd.read_parquet(PAIRS_IN)
    ref = pd.read_parquet(REF_IN)
    movies = pd.read_parquet(MOVIES_PATH)

    out = build_pairs(pairs, movies)
    reference = build_reference(ref)
    director = director_next(out[out.grupo == "principal"], movies, set(pairs.tconst_2))

    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    out.to_parquet(PAIRS_OUT, index=False)
    reference.to_parquet(REF_OUT, index=False)
    director.to_parquet(DIRECTOR_OUT, index=False)
    n_main = int((out.grupo == "principal").sum())
    print(f"Pares: {n_main} en la muestra principal y {len(out) - n_main} tardíos -> {PAIRS_OUT.name}")
    print(f"Referencia: {len(reference):,} películas -> {REF_OUT.name}")
    print(f"Control por director: {len(director)} de {n_main} pares con película siguiente -> "
          f"{DIRECTOR_OUT.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())