"""Viabilidad de cine: arma los pares, aplica las reglas y reporta cobertura.

Uso (desde la raíz del repo, después de correr las dos ingestas):
    python -m src.viability.cine            # pares + reporte + muestra para validar
    python -m src.viability.cine validar    # resultados de las muestras ya completadas
    python -m src.viability.cine --force    # rearmar y regenerar las muestras de validación

Salidas:
    data/interim/cine_pares.parquet       todos los pares, con banderas y si entran a la muestra
    data/interim/cine_referencia.parquet  población de referencia para mu(X)
    reports/viabilidad_cine.md            embudo, cobertura y criterio de viabilidad
    data/interim/cine_descartados.parquet pares que la regla del título deja afuera
    reports/validacion_cine.csv           30 pares de la muestra, para revisar a mano
    reports/validacion_cine_descartados.csv  30 pares descartados, para revisar a mano

El reporte no muestra diferencias de nota entre partes: esta etapa decide si
hay datos suficientes, no qué dicen.

Cómo se arman los pares
-----------------------
1. Los vínculos de Wikidata entre dos películas de IMDb forman un grafo; cada
   componente conexa es un "universo". Puede ser una saga, un universo
   compartido (DC, Star Wars con sus spin-offs) o una cadena que no es de
   secuelas (en Wikidata, "sigue a" también se usa para el orden de un premio).
2. Dentro de cada universo, las películas que comparten título forman sagas:
   empiezan con la misma palabra significativa, o las palabras de una están
   todas en la otra. Así Wonder Woman -> Wonder Woman 1984 es un par, pero
   Man of Steel -> Suicide Squad no.
3. Dentro de cada saga las películas se ordenan por año de estreno (los
   empates, por la dirección de los vínculos) y se toman pares consecutivos.
   Una precuela estrenada después cuenta como la parte siguiente.
4. Las reglas de inclusión se aplican a cada par, no a cada película, para no
   saltear eslabones.
5. Los pares que serían consecutivos en el universo pero no comparten saga se
   guardan aparte: una muestra se valida a mano para estimar cuántas secuelas
   reales pierde la regla del título (por ejemplo, las de James Bond).
"""

from __future__ import annotations

import argparse
import math
import re
import sys
import unicodedata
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
DISCARDED_PATH = REPORTS / "validacion_cine_descartados.csv"
DISCARDED_PARQUET = DATA_INTERIM / "cine_descartados.parquet"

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


# ---------------------------------------------------------------------------
# Sagas: películas del mismo universo que comparten título
# ---------------------------------------------------------------------------

_STOP = {
    # inglés
    "the", "and", "of", "in", "on", "at", "to", "for", "with", "from", "part", "chapter",
    "episode", "vol", "volume", "movie", "film", "an",
    # español, portugués, francés, italiano, alemán
    "el", "la", "los", "las", "lo", "un", "una", "de", "del", "en", "y", "os", "as", "do",
    "dos", "da", "das", "le", "les", "des", "du", "et", "il", "gli", "di", "der", "die",
    "das", "den", "dem", "und", "ein", "eine",
}
_ROMAN = re.compile(r"^(?:i{1,3}|iv|vi{0,3}|ix|xi{0,3}|xiv|xv)$")


def title_key(title) -> tuple[str, frozenset]:
    """(primera palabra significativa, conjunto de palabras significativas).

    Se pasa a minúsculas, se sacan tildes, números, romanos y palabras vacías,
    y se recorta una 's' final ("Aliens" -> "alien").
    """
    if not isinstance(title, str) or not title:
        return ("", frozenset())
    s = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    # Siglas con puntos: "C.H.U.D." -> "chud", "S.W.A.T." -> "swat"
    s = re.sub(r"\b(?:[a-z]\.){2,}[a-z]?\.?|\b[a-z]\.[a-z]\b\.?",
               lambda m: m.group(0).replace(".", ""), s)
    words = []
    for w in re.findall(r"[a-z]+|[0-9]+", s):  # "Alien³" -> "alien", "3"
        if w.isdigit() or _ROMAN.match(w) or w in _STOP or len(w) < 2:
            continue
        if len(w) > 3 and w.endswith("s"):
            w = w[:-1]
        words.append(w)
    return (words[0] if words else "", frozenset(words))


def same_saga(keys_a: list, keys_b: list) -> bool:
    """Dos películas son de la misma saga si, para alguna variante de título
    (principal u original), empiezan con la misma palabra significativa o las
    palabras de una están todas en la otra ("First Blood" y
    "Rambo: First Blood Part II")."""
    for ha, wa in keys_a:
        for hb, wb in keys_b:
            if not wa or not wb:
                continue
            if ha == hb or wa <= wb or wb <= wa:
                return True
    return False


PAIR_COLUMNS = [
    "franquicia", "n_franquicia", "parte", "universo", "sagas_en_universo",
    "tconst_1", "titulo_1", "anio_1", "votos_1", "nota_1", "generos_1", "directores_1",
    "tconst_2", "titulo_2", "anio_2", "votos_2", "nota_2", "generos_2", "directores_2",
    "brecha_anios", "vinculo_directo", "reordenado", "mismo_anio", "ramificada", "ciclo", "serie_qid",
]


def _consecutive(groups: dict, mv: pd.DataFrame, edge_list, directed, edge_set, serie,
                 universe: dict, n_sagas_in_universe: dict) -> pd.DataFrame:
    """Pares consecutivos por año de estreno dentro de cada grupo."""
    edges_by_group = defaultdict(list)
    group_of = {n: g for g, ms in groups.items() for n in ms}
    for a, b in edge_list:
        if a in group_of and group_of.get(b) == group_of[a]:
            edges_by_group[group_of[a]].append((a, b))

    rows = []
    for g, ms in groups.items():
        if len(ms) < 2:
            continue
        ce = edges_by_group[g]
        depth, cycle = _depths(ms, ce)
        outdeg, indeg = defaultdict(int), defaultdict(int)
        for a, b in ce:
            outdeg[a] += 1
            indeg[b] += 1
        branched = any(v > 1 for v in outdeg.values()) or any(v > 1 for v in indeg.values())
        order = sorted(ms, key=lambda t: (int(mv.at[t, "year"]), depth[t], t))
        u = universe[order[0]]
        for k, (t1, t2) in enumerate(zip(order[:-1], order[1:]), start=1):
            m1, m2 = mv.loc[t1], mv.loc[t2]
            rows.append({
                "franquicia": order[0],
                "n_franquicia": len(order),
                "parte": k,
                "universo": u,
                "sagas_en_universo": n_sagas_in_universe[u],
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
    if not rows:
        return pd.DataFrame(columns=PAIR_COLUMNS)
    return pd.DataFrame(rows).sort_values(["franquicia", "parte"], ignore_index=True)


def build_pairs(movies: pd.DataFrame, edges: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Pares consecutivos por año de estreno dentro de cada saga.

    1. Los vínculos de Wikidata definen universos (componentes conexas). Un
       universo puede ser una saga, un universo compartido (DC, Star Wars con
       sus spin-offs) o una cadena que no es de secuelas (el orden de un premio).
    2. Dentro de cada universo, las películas que comparten título
       (`same_saga`) forman sagas. Los pares se arman dentro de cada saga.

    Devuelve los pares (sin filtrar) y los conteos del embudo. Los pares que
    serían consecutivos en el universo pero quedan fuera de toda saga se
    guardan en `funnel["descartados"]` para estimar cuántas secuelas reales
    se pierden.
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

    universe = _components(nodes, edge_list)
    uni_members = defaultdict(list)
    for n, r in universe.items():
        uni_members[r].append(n)

    has_orig = "original_title" in mv.columns
    keys = {t: [title_key(mv.at[t, "title"])]
               + ([title_key(mv.at[t, "original_title"])] if has_orig else [])
            for t in nodes}
    saga_edges = []
    for ms in uni_members.values():
        for i, a in enumerate(ms):
            for b in ms[i + 1:]:
                if same_saga(keys[a], keys[b]):
                    saga_edges.append((a, b))
    saga = _components(nodes, saga_edges)
    saga_members = defaultdict(list)
    for n, r in saga.items():
        saga_members[r].append(n)
    n_sagas = defaultdict(int)
    for r, ms in saga_members.items():
        if len(ms) > 1:
            n_sagas[universe[r]] += 1

    args = (mv, edge_list, directed, edge_set, serie, universe, n_sagas)
    pairs = _consecutive(saga_members, *args)
    uni_pairs = _consecutive(uni_members, *args)
    kept = set(zip(pairs.tconst_1, pairs.tconst_2))
    mask = [saga[a] != saga[b] and (a, b) not in kept
            for a, b in zip(uni_pairs.tconst_1, uni_pairs.tconst_2)]
    dropped = uni_pairs[pd.Series(mask, index=uni_pairs.index, dtype=bool)]

    funnel["universos"] = len(uni_members)
    funnel["pares_consecutivos_universo"] = len(uni_pairs)
    funnel["sagas"] = sum(1 for ms in saga_members.values() if len(ms) > 1)
    funnel["pares_consecutivos"] = len(pairs)
    funnel["descartados"] = dropped.reset_index(drop=True)
    return pairs, funnel


# ---------------------------------------------------------------------------
# Reglas de inclusión
# ---------------------------------------------------------------------------

def _has_excluded_genre(genres: pd.Series) -> pd.Series:
    g = genres.fillna("").astype(str)
    return pd.Series([any(x in s.split(",") for x in R.EXCLUDE_GENRES) for s in g],
                     index=g.index, dtype=bool)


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


def _sample(df: pd.DataFrame, n: int, seed: int, cols: list[str]) -> pd.DataFrame:
    s = df.sample(n=min(n, len(df)), random_state=seed).sort_values(["franquicia", "parte"])
    imdb = "https://www.imdb.com/title/"
    out = pd.DataFrame({
        "titulo_1": s.titulo_1, "anio_1": s.anio_1, "url_1": imdb + s.tconst_1 + "/",
        "titulo_2": s.titulo_2, "anio_2": s.anio_2, "url_2": imdb + s.tconst_2 + "/",
        "banderas": s.apply(_flags, axis=1),
    })
    for c in cols:
        out[c] = ""
    out["comentario"] = ""
    return out


def validation_sample(pairs: pd.DataFrame, n: int = R.VALIDATION_N, seed: int = 2026) -> pd.DataFrame:
    """Pares de la muestra principal: mide la precisión (cuántos no son secuelas)."""
    return _sample(pairs[pairs.principal], n, seed, VALIDATION_COLS)


def discarded_sample(dropped: pd.DataFrame, n: int = R.VALIDATION_N, seed: int = 2026) -> pd.DataFrame:
    """Pares descartados por no compartir título: mide cuántas secuelas reales se pierden."""
    return _sample(dropped[dropped.principal], n, seed, ["es_secuela"])


def _flags(r) -> str:
    f = [name for name in ("reordenado", "mismo_anio", "ramificada", "ciclo") if r[name]]
    if not r.vinculo_directo:
        f.append("sin_vinculo_directo")
    if r.get("sagas_en_universo", 1) > 1:
        f.append("universo_compartido")
    return ",".join(f)


def _fmt(n) -> str:
    return f"{n:,}".replace(",", ".")


def write_report(pairs: pd.DataFrame, funnel: dict, ref: pd.DataFrame,
                 n_sens: int, dropped: pd.DataFrame, path: Path = REPORT_PATH) -> str:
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
        f"| Universos (componentes conexas de los vínculos) | {_fmt(funnel['universos'])} |",
        f"| Pares consecutivos por estreno dentro de cada universo | {_fmt(funnel['pares_consecutivos_universo'])} |",
        f"| Sagas (películas del mismo universo que comparten título) | {_fmt(funnel['sagas'])} |",
        f"| Pares consecutivos por estreno dentro de cada saga | {_fmt(funnel['pares_consecutivos'])} |",
        f"| … con ≥ {_fmt(R.MIN_VOTES)} votos en ambas partes | {_fmt(int(pairs.ok_votos.sum()))} |",
        f"| … y sin {', '.join(sorted(R.EXCLUDE_GENRES))} | {_fmt(int((pairs.ok_votos & pairs.ok_genero).sum()))} |",
        f"| … y parte 1 estrenada entre {R.YEAR_MIN} y {R.YEAR_MAX} | {_fmt(int((pairs.ok_votos & pairs.ok_genero & pairs.ok_anio).sum()))} |",
        f"| **… y ≤ {R.MAX_GAP} años entre partes: muestra principal** | **{_fmt(n_main)}** |",
        f"| Secuelas tardías (> {R.MAX_GAP} años, subgrupo aparte) | {_fmt(int(pairs.tardia.sum()))} |",
        f"| Descartados por no compartir título (y que cumplirían las demás reglas) | {_fmt(int(dropped.principal.sum()))} |",
        "",
        "## Muestra principal",
        "",
        f"- Pares: **{_fmt(n_main)}** en **{_fmt(len(fr))}** sagas.",
        f"- Pares por saga: mediana {fr.median():.0f}, máximo {fr.max() if len(fr) else 0}.",
        f"- Años entre partes: mediana {main.brecha_anios.median():.0f}, "
        f"rango {main.brecha_anios.min()}–{main.brecha_anios.max()}." if n_main else "- Años entre partes: —",
        f"- Sensibilidad: con ≥ {_fmt(R.MIN_VOTES_SENS)} votos quedan **{_fmt(n_sens)}** pares.",
        "",
        "Banderas para revisar (cuántos pares de la muestra principal las tienen):",
        "",
        "| Bandera | Pares | Qué significa |",
        "|---|---:|---|",
        f"| `universo_compartido` | {int((main.sagas_en_universo > 1).sum())} | la saga es parte de un universo con otras sagas |",
        f"| `reordenado` | {int(main.reordenado.sum())} | Wikidata los vincula al revés del estreno (precuelas) |",
        f"| `sin_vinculo_directo` | {int((~main.vinculo_directo).sum())} | consecutivos en la saga pero sin vínculo directo |",
        f"| `mismo_anio` | {int(main.mismo_anio.sum())} | estrenadas el mismo año: el orden sale de los vínculos |",
        f"| `ramificada` | {int(main.ramificada.sum())} | la saga tiene ramas (vínculos dobles) |",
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
        f"- ⏳ Tasa de error < {R.VALIDATION_MAX_ERROR:.0%}: pendiente. "
        "Completar `reports/validacion_cine.csv` y correr `python -m src.viability.cine validar`.",
        "- ⏳ Secuelas reales entre los descartados: pendiente. "
        "Completar `reports/validacion_cine_descartados.csv` (informativo, no es criterio).",
        "",
        "Las sagas más grandes (revisar que no mezclen cosas distintas):",
        "",
    ]
    big = (pairs.groupby("franquicia")
           .agg(n=("n_franquicia", "first"), primera=("titulo_1", "first"))
           .sort_values("n", ascending=False).head(15))
    lines += ["| Primera película | Películas |", "|---|---:|"]
    lines += [f"| {r.primera} | {r.n} |" for r in big.itertuples()]
    text = "\n".join(lines) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return text


def _read_validation(path: Path, cols: list[str]) -> pd.DataFrame:
    # Excel en español guarda los CSV con ';' y a veces en latin-1: se aceptan ambos.
    try:
        v = pd.read_csv(path, sep=None, engine="python", dtype=str, encoding="utf-8-sig")
    except UnicodeDecodeError:
        v = pd.read_csv(path, sep=None, engine="python", dtype=str, encoding="latin-1")
    answers = v.fillna("")[cols].apply(lambda c: c.str.strip().str.lower())
    if (~answers.isin(["s", "n", ""])).any(axis=None):
        raise ValueError(f"Las columnas {', '.join(cols)} solo aceptan 's' o 'n'.")
    return answers


def _replace_line(report: Path, marker: str, new: str) -> None:
    if not report.exists():
        return
    text = report.read_text(encoding="utf-8")
    old = next((l for l in text.splitlines() if marker in l), None)
    if old:
        report.write_text(text.replace(old, new), encoding="utf-8")


def validate(path: Path = VALIDATION_PATH, report: Path = REPORT_PATH) -> dict:
    """Precisión: proporción de pares de la muestra principal que no son secuelas."""
    answers = _read_validation(path, VALIDATION_COLS)
    pending = (answers == "").any(axis=1)
    done = answers[~pending]
    errors, n = int((done == "n").any(axis=1).sum()), len(done)
    lo, hi = wilson(errors, n)
    res = {"revisados": n, "pendientes": int(pending.sum()), "errores": errors,
           "tasa": errors / n if n else float("nan"), "ic95": (lo, hi)}
    if n:
        ok = res["tasa"] < R.VALIDATION_MAX_ERROR
        _replace_line(report, "Tasa de error <",
                      f"- {'✅' if ok else '❌'} Tasa de error < {R.VALIDATION_MAX_ERROR:.0%}: "
                      f"{errors}/{n} = {res['tasa']:.0%} (IC 95 % de Wilson: {lo:.0%}–{hi:.0%}).")
    return res


def validate_discarded(path: Path = DISCARDED_PATH, report: Path = REPORT_PATH) -> dict:
    """Pérdida: proporción de pares descartados que sí eran secuelas."""
    answers = _read_validation(path, ["es_secuela"])
    done = answers[answers.es_secuela != ""]
    k, n = int((done.es_secuela == "s").sum()), len(done)
    lo, hi = wilson(k, n)
    res = {"revisados": n, "pendientes": int((answers.es_secuela == "").sum()),
           "secuelas": k, "tasa": k / n if n else float("nan"), "ic95": (lo, hi)}
    if n:
        _replace_line(report, "Secuelas reales entre los descartados",
                      f"- ℹ️ Secuelas reales entre los descartados: {k}/{n} = {res['tasa']:.0%} "
                      f"(IC 95 % de Wilson: {lo:.0%}–{hi:.0%}).")
    return res


# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("accion", nargs="?", default="pares", choices=["pares", "validar"])
    ap.add_argument("--force", action="store_true",
                    help="sobrescribir las muestras de validación aunque ya existan")
    args = ap.parse_args(argv)

    if args.accion == "validar":
        for name, fn, path in [("Muestra principal", validate, VALIDATION_PATH),
                               ("Descartados", validate_discarded, DISCARDED_PATH)]:
            if not path.exists():
                print(f"{name}: falta {path.name}")
                continue
            r = fn()
            print(f"{name}: revisados {r['revisados']} (pendientes: {r['pendientes']})")
            if r["revisados"]:
                lo, hi = r["ic95"]
                what = "no son secuela" if fn is validate else "sí eran secuela"
                k = r["errores"] if fn is validate else r["secuelas"]
                print(f"  {k} {what}  ->  {r['tasa']:.0%}  (IC 95 %: {lo:.0%}–{hi:.0%})")
        print(f"Reporte actualizado: reports/{REPORT_PATH.name}")
        return 0

    for p, cmd in [(MOVIES_PATH, "python -m src.ingest.imdb"), (EDGES_PATH, "python -m src.ingest.wikidata")]:
        if not p.exists():
            print(f"Falta {p.name}. Corré primero: {cmd}")
            return 1

    movies, edges = load_movies(), load_edges()
    if "original_title" not in movies.columns:
        print("Aviso: imdb_movies.parquet no tiene títulos originales. "
              "Corré de nuevo `python -m src.ingest.imdb` (no vuelve a descargar).")
    pairs, funnel = build_pairs(movies, edges)
    pairs = apply_rules(pairs)
    dropped = apply_rules(funnel.pop("descartados"))
    n_sens = int(apply_rules(pairs, R.MIN_VOTES_SENS).principal.sum())
    ref = reference_population(movies, pairs)

    DATA_INTERIM.mkdir(parents=True, exist_ok=True)
    pairs.to_parquet(PAIRS_PATH, index=False)
    dropped.to_parquet(DISCARDED_PARQUET, index=False)
    ref.to_parquet(REF_PATH, index=False)
    write_report(pairs, funnel, ref, n_sens, dropped)

    for path, make in [(VALIDATION_PATH, lambda: validation_sample(pairs)),
                       (DISCARDED_PATH, lambda: discarded_sample(dropped))]:
        if path.exists() and not args.force:
            print(f"{path.name} ya existe; no se sobrescribe (usá --force).")
        else:
            make().to_csv(path, index=False, encoding="utf-8-sig")

    n_main = int(pairs.principal.sum())
    print(f"Pares en la muestra principal: {n_main}  "
          f"({'alcanza' if n_main >= R.MIN_PAIRS else 'NO alcanza'} el mínimo de {R.MIN_PAIRS})")
    print(f"Reporte: reports/{REPORT_PATH.name}")
    print(f"Validación: reports/{VALIDATION_PATH.name} y reports/{DISCARDED_PATH.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())