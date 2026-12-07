"""Viabilidad de cine: arma los pares, aplica las reglas y reporta cobertura.

Uso (desde la raíz del repo, después de correr las dos ingestas):
    python -m src.viability.cine            # pares + reporte + muestra para validar
    python -m src.viability.cine validar    # tasa de error de la muestra ya completada

Salidas:
    data/interim/cine_pares.parquet       todos los pares, con banderas y si entran a la muestra
    data/interim/cine_referencia.parquet  población de referencia para mu(X)
    reports/viabilidad_cine.md            embudo, cobertura y criterio de viabilidad
    reports/validacion_cine.csv           30 pares al azar para revisar a mano

El reporte no muestra diferencias de nota entre partes: esta etapa decide si
hay datos suficientes, no qué dicen.

Cómo se arman los pares
-----------------------
1. Los vínculos de Wikidata entre dos películas de IMDb forman un grafo; cada
   componente conexa es una franquicia.
2. Dentro de cada franquicia las películas se ordenan por año de estreno (los
   empates, por la dirección de los vínculos) y se toman pares consecutivos.
   Así una precuela estrenada después cuenta como la parte siguiente.
3. Las reglas de inclusión se aplican a cada par, no a cada película, para no
   saltear eslabones (si una parte tiene pocos votos, el par se cae; no se
   une la parte anterior con la siguiente).
"""

from __future__ import annotations

import argparse
import math
import sys
from collections import defaultdict, deque
from datetime import date
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from src.config import DATA_INTERIM, REPORTS, CineRules as R
from src.ingest.imdb import OUT as MOVIES_PATH
from src.ingest.wikidata import OUT as EDGES_PATH

PAIRS_PATH = DATA_INTERIM / "cine_pares.parquet"
REF_PATH = DATA_INTERIM / "cine_referencia.parquet"
REPORT_PATH = REPORTS / "viabilidad_cine.md"
VALIDATION_PATH = REPORTS / "validacion_cine.csv"

VALIDATION_COLS = ["es_secuela", "orden_ok", "tipo_ok"]


# ---------------------------------------------------------------------------
# Carga
# ---------------------------------------------------------------------------

def load_movies(path: Path = MOVIES_PATH) -> pd.DataFrame:
    return duckdb.sql(f"SELECT * FROM read_parquet('{path.as_posix()}')").df()


def load_edges(path: Path = EDGES_PATH) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str).fillna("")


# ---------------------------------------------------------------------------
# Franquicias y pares
# ---------------------------------------------------------------------------

def _components(nodes: set[str], edges: list[tuple[str, str]]) -> dict[str, str]:
    """Componente conexa de cada nodo (union-find). Devuelve nodo -> raíz."""
    parent = {n: n for n in nodes}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in edges:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    return {n: find(n) for n in nodes}


def _depths(nodes: list[str], edges: list[tuple[str, str]]) -> tuple[dict[str, int], bool]:
    """Profundidad de cada nodo en el grafo dirigido (camino más largo desde
    una fuente), para desempatar películas del mismo año. Si hay ciclo,
    devuelve profundidad 0 para todos y marca el ciclo."""
    succ, indeg = defaultdict(list), {n: 0 for n in nodes}
    for a, b in edges:
        succ[a].append(b)
        indeg[b] += 1
    depth = {n: 0 for n in nodes}
    q = deque(n for n in nodes if indeg[n] == 0)
    seen = 0
    while q:
        n = q.popleft()
        seen += 1
        for m in succ[n]:
            depth[m] = max(depth[m], depth[n] + 1)
            indeg[m] -= 1
            if indeg[m] == 0:
                q.append(m)
    if seen < len(nodes):
        return {n: 0 for n in nodes}, True
    return depth, False


def build_pairs(movies: pd.DataFrame, edges: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Pares consecutivos por año de estreno dentro de cada franquicia.

    Devuelve la tabla de pares (sin filtrar) y los conteos del embudo previo.
    """
    funnel = {"vinculos_wikidata": len(edges)}
    mv = movies.set_index("tconst")
    valid = set(mv.index[mv["year"].notna() & mv["votes"].notna() & mv["rating"].notna()])

    e = edges[edges.a_imdb.isin(valid) & edges.b_imdb.isin(valid)]
    e = e.drop_duplicates(["a_imdb", "b_imdb"])
    funnel["vinculos_entre_peliculas"] = len(e)

    edge_list = list(zip(e.a_imdb, e.b_imdb))
    directed = set(edge_list)
    edge_set = directed | {(b, a) for a, b in edge_list}
    serie = dict(zip(e.a_imdb, e.serie_qid))

    nodes = set(e.a_imdb) | set(e.b_imdb)
    comp = _components(nodes, edge_list)
    members = defaultdict(list)
    for n, root in comp.items():
        members[root].append(n)
    edges_by_comp = defaultdict(list)
    for a, b in edge_list:
        edges_by_comp[comp[a]].append((a, b))

    rows = []
    for root, ms in members.items():
        ce = edges_by_comp[root]
        depth, cycle = _depths(ms, ce)
        outdeg, indeg = defaultdict(int), defaultdict(int)
        for a, b in ce:
            outdeg[a] += 1
            indeg[b] += 1
        branched = any(v > 1 for v in outdeg.values()) or any(v > 1 for v in indeg.values())

        order = sorted(ms, key=lambda t: (int(mv.at[t, "year"]), depth[t], t))
        fid = order[0]
        for k, (t1, t2) in enumerate(zip(order[:-1], order[1:]), start=1):
            m1, m2 = mv.loc[t1], mv.loc[t2]
            rows.append({
                "franquicia": fid,
                "n_franquicia": len(order),
                "parte": k,
                "tconst_1": t1, "titulo_1": m1.title, "anio_1": int(m1.year),
                "votos_1": int(m1.votes), "nota_1": float(m1.rating), "generos_1": m1.genres,
                "directores_1": m1.directors,
                "tconst_2": t2, "titulo_2": m2.title, "anio_2": int(m2.year),
                "votos_2": int(m2.votes), "nota_2": float(m2.rating), "generos_2": m2.genres,
                "directores_2": m2.directors,
                "brecha_anios": int(m2.year) - int(m1.year),
                "vinculo_directo": (t1, t2) in edge_set,
                "reordenado": (t2, t1) in directed and (t1, t2) not in directed,
                "mismo_anio": int(m1.year) == int(m2.year),
                "ramificada": branched,
                "ciclo": cycle,
                "serie_qid": serie.get(t1, "") or serie.get(t2, ""),
            })
    pairs = pd.DataFrame(rows).sort_values(["franquicia", "parte"], ignore_index=True)
    funnel["franquicias"] = len(members)
    funnel["pares_consecutivos"] = len(pairs)
    return pairs, funnel


# ---------------------------------------------------------------------------
# Reglas de inclusión
# ---------------------------------------------------------------------------

def _has_excluded_genre(genres: pd.Series) -> pd.Series:
    g = genres.fillna("")
    return g.apply(lambda s: any(x in s.split(",") for x in R.EXCLUDE_GENRES))


def apply_rules(pairs: pd.DataFrame, min_votes: int = R.MIN_VOTES) -> pd.DataFrame:
    """Agrega una columna booleana por regla y las columnas `principal` y `tardia`."""
    p = pairs.copy()
    p["ok_votos"] = (p.votos_1 >= min_votes) & (p.votos_2 >= min_votes)
    p["ok_genero"] = ~(_has_excluded_genre(p.generos_1) | _has_excluded_genre(p.generos_2))
    p["ok_anio"] = p.anio_1.between(R.YEAR_MIN, R.YEAR_MAX)
    base = p.ok_votos & p.ok_genero & p.ok_anio
    p["principal"] = base & (p.brecha_anios <= R.MAX_GAP)
    p["tardia"] = base & (p.brecha_anios > R.MAX_GAP)
    return p


def reference_population(movies: pd.DataFrame, pairs: pd.DataFrame,
                         min_votes: int = R.MIN_VOTES) -> pd.DataFrame:
    """Películas comparables que no son secuelas: base para estimar mu(X)."""
    sequels = set(pairs.tconst_2)
    m = movies[movies.year.notna()].copy()
    keep = (
        (m.votes >= min_votes)
        & m.year.between(R.YEAR_MIN, R.YEAR_MAX)
        & ~_has_excluded_genre(m.genres)
        & ~m.tconst.isin(sequels)
    )
    out = m[keep].copy()
    out["tiene_secuela"] = out.tconst.isin(set(pairs.tconst_1))
    return out


# ---------------------------------------------------------------------------
# Reporte y validación
# ---------------------------------------------------------------------------

def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Intervalo de Wilson al 95 % para una proporción."""
    if n == 0:
        return (0.0, 1.0)
    phat = k / n
    den = 1 + z**2 / n
    center = (phat + z**2 / (2 * n)) / den
    half = z * math.sqrt(phat * (1 - phat) / n + z**2 / (4 * n**2)) / den
    return (max(0.0, center - half), min(1.0, center + half))


def validation_sample(pairs: pd.DataFrame, n: int = R.VALIDATION_N, seed: int = 2026) -> pd.DataFrame:
    main = pairs[pairs.principal]
    s = main.sample(n=min(n, len(main)), random_state=seed).sort_values(["franquicia", "parte"])
    imdb = "https://www.imdb.com/title/"
    out = pd.DataFrame({
        "franquicia": s.franquicia,
        "titulo_1": s.titulo_1, "anio_1": s.anio_1, "url_1": imdb + s.tconst_1 + "/",
        "titulo_2": s.titulo_2, "anio_2": s.anio_2, "url_2": imdb + s.tconst_2 + "/",
        "banderas": s.apply(_flags, axis=1),
    })
    for c in VALIDATION_COLS:
        out[c] = ""
    out["comentario"] = ""
    return out


def _flags(r) -> str:
    f = [name for name in ("reordenado", "mismo_anio", "ramificada", "ciclo") if r[name]]
    if not r.vinculo_directo:
        f.append("sin_vinculo_directo")
    return ",".join(f)


def _fmt(n) -> str:
    return f"{n:,}".replace(",", ".")


def write_report(pairs: pd.DataFrame, funnel: dict, ref: pd.DataFrame,
                 n_sens: int, path: Path = REPORT_PATH) -> str:
    main = pairs[pairs.principal]
    n_main = len(main)
    fr = main.groupby("franquicia").size()
    lines = [
        "# Viabilidad: cine (IMDb + Wikidata)",
        "",
        f"Generado el {date.today().isoformat()} con `python -m src.viability.cine`.",
        "Este reporte cuenta datos; no muestra diferencias de nota entre partes.",
        "",
        "## Embudo",
        "",
        "| Paso | Cantidad |",
        "|---|---:|",
        f"| Vínculos de Wikidata con ID de IMDb en ambas puntas | {_fmt(funnel['vinculos_wikidata'])} |",
        f"| … entre dos películas de IMDb con nota y año | {_fmt(funnel['vinculos_entre_peliculas'])} |",
        f"| Franquicias (componentes conexas) | {_fmt(funnel['franquicias'])} |",
        f"| Pares consecutivos por año de estreno | {_fmt(funnel['pares_consecutivos'])} |",
        f"| … con ≥ {_fmt(R.MIN_VOTES)} votos en ambas partes | {_fmt(int(pairs.ok_votos.sum()))} |",
        f"| … y sin {', '.join(sorted(R.EXCLUDE_GENRES))} | {_fmt(int((pairs.ok_votos & pairs.ok_genero).sum()))} |",
        f"| … y parte 1 estrenada entre {R.YEAR_MIN} y {R.YEAR_MAX} | {_fmt(int((pairs.ok_votos & pairs.ok_genero & pairs.ok_anio).sum()))} |",
        f"| **… y ≤ {R.MAX_GAP} años entre partes: muestra principal** | **{_fmt(n_main)}** |",
        f"| Secuelas tardías (> {R.MAX_GAP} años, subgrupo aparte) | {_fmt(int(pairs.tardia.sum()))} |",
        "",
        "## Muestra principal",
        "",
        f"- Pares: **{_fmt(n_main)}** en **{_fmt(len(fr))}** franquicias.",
        f"- Pares por franquicia: mediana {fr.median():.0f}, máximo {fr.max() if len(fr) else 0}.",
        f"- Años entre partes: mediana {main.brecha_anios.median():.0f}, "
        f"rango {main.brecha_anios.min()}–{main.brecha_anios.max()}." if n_main else "- Años entre partes: —",
        f"- Sensibilidad: con ≥ {_fmt(R.MIN_VOTES_SENS)} votos quedan **{_fmt(n_sens)}** pares.",
        "",
        "Banderas para revisar (cuántos pares de la muestra principal las tienen):",
        "",
        "| Bandera | Pares | Qué significa |",
        "|---|---:|---|",
        f"| `reordenado` | {int(main.reordenado.sum())} | Wikidata los vincula al revés del estreno (precuelas) |",
        f"| `sin_vinculo_directo` | {int((~main.vinculo_directo).sum())} | consecutivos por estreno pero sin vínculo directo |",
        f"| `mismo_anio` | {int(main.mismo_anio.sum())} | estrenadas el mismo año: el orden sale de los vínculos |",
        f"| `ramificada` | {int(main.ramificada.sum())} | la franquicia tiene ramas (spin-offs o vínculos dobles) |",
        f"| `ciclo` | {int(main.ciclo.sum())} | los vínculos forman un ciclo: probable error en Wikidata |",
        "",
        "## Población de referencia para $\\mu(X)$",
        "",
        f"- {_fmt(len(ref))} películas que cumplen los mismos filtros y no son secuelas; "
        f"{_fmt(int(ref.tiene_secuela.sum()))} recibieron secuela.",
        "",
        "## Criterio de viabilidad",
        "",
        f"- {'✅' if n_main >= R.MIN_PAIRS else '❌'} ≥ {R.MIN_PAIRS} pares en la muestra principal: {_fmt(n_main)}.",
        f"- ⏳ Tasa de error de Wikidata < {R.VALIDATION_MAX_ERROR:.0%}: pendiente. "
        "Completar `reports/validacion_cine.csv` y correr `python -m src.viability.cine validar`.",
        "",
        "Las franquicias más grandes (revisar que no mezclen cosas distintas):",
        "",
    ]
    big = (pairs.groupby("franquicia")
           .agg(n=("n_franquicia", "first"), primera=("titulo_1", "first"))
           .sort_values("n", ascending=False).head(10))
    lines += ["| Primera película | Películas |", "|---|---:|"]
    lines += [f"| {r.primera} | {r.n} |" for r in big.itertuples()]
    text = "\n".join(lines) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return text


def validate(path: Path = VALIDATION_PATH, report: Path = REPORT_PATH) -> dict:
    """Lee la muestra completada a mano y calcula la tasa de error."""
    # Excel en español guarda los CSV con ';' y a veces en latin-1: se aceptan ambos.
    try:
        v = pd.read_csv(path, sep=None, engine="python", dtype=str, encoding="utf-8-sig")
    except UnicodeDecodeError:
        v = pd.read_csv(path, sep=None, engine="python", dtype=str, encoding="latin-1")
    v = v.fillna("")
    answers = v[VALIDATION_COLS].apply(lambda c: c.str.strip().str.lower())
    pending = (answers == "").any(axis=1)
    bad_values = ~answers.isin(["s", "n", ""]).all(axis=1)
    if bad_values.any():
        raise ValueError("Las columnas es_secuela, orden_ok y tipo_ok solo aceptan 's' o 'n'.")
    done = answers[~pending]
    errors = int((done == "n").any(axis=1).sum())
    n = len(done)
    lo, hi = wilson(errors, n)
    res = {"revisados": n, "pendientes": int(pending.sum()), "errores": errors,
           "tasa": errors / n if n else float("nan"), "ic95": (lo, hi)}
    if report.exists() and n:
        ok = res["tasa"] < R.VALIDATION_MAX_ERROR
        text = report.read_text(encoding="utf-8")
        old = next((l for l in text.splitlines() if "Tasa de error de Wikidata" in l), None)
        new = (f"- {'✅' if ok else '❌'} Tasa de error de Wikidata < {R.VALIDATION_MAX_ERROR:.0%}: "
               f"{errors}/{n} = {res['tasa']:.0%} (IC 95 % de Wilson: {lo:.0%}–{hi:.0%}).")
        if old:
            report.write_text(text.replace(old, new), encoding="utf-8")
    return res


# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("accion", nargs="?", default="pares", choices=["pares", "validar"])
    ap.add_argument("--force", action="store_true",
                    help="sobrescribir la muestra de validación aunque ya exista")
    args = ap.parse_args(argv)

    if args.accion == "validar":
        r = validate()
        print(f"Revisados: {r['revisados']} (pendientes: {r['pendientes']})")
        if r["revisados"]:
            lo, hi = r["ic95"]
            print(f"Errores: {r['errores']}  ->  tasa {r['tasa']:.0%}  (IC 95 %: {lo:.0%}–{hi:.0%})")
            print(f"Reporte actualizado: {REPORT_PATH.name}")
        return 0

    for p, cmd in [(MOVIES_PATH, "python -m src.ingest.imdb"), (EDGES_PATH, "python -m src.ingest.wikidata")]:
        if not p.exists():
            print(f"Falta {p.name}. Corré primero: {cmd}")
            return 1

    movies, edges = load_movies(), load_edges()
    pairs, funnel = build_pairs(movies, edges)
    pairs = apply_rules(pairs)
    n_sens = int(apply_rules(pairs, R.MIN_VOTES_SENS).principal.sum())
    ref = reference_population(movies, pairs)

    DATA_INTERIM.mkdir(parents=True, exist_ok=True)
    pairs.to_parquet(PAIRS_PATH, index=False)
    ref.to_parquet(REF_PATH, index=False)
    write_report(pairs, funnel, ref, n_sens)

    if VALIDATION_PATH.exists() and not args.force:
        print(f"{VALIDATION_PATH.name} ya existe; no se sobrescribe (usá --force).")
    else:
        validation_sample(pairs).to_csv(VALIDATION_PATH, index=False, encoding="utf-8-sig")

    n_main = int(pairs.principal.sum())
    print(f"Pares en la muestra principal: {n_main}  "
          f"({'alcanza' if n_main >= R.MIN_PAIRS else 'NO alcanza'} el mínimo de {R.MIN_PAIRS})")
    print(f"Reporte: reports/{REPORT_PATH.name}   Validación: reports/{VALIDATION_PATH.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())