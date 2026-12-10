"""Tablas finales de anime para el análisis.

Uso (desde la raíz del repo, después de la viabilidad, `python -m src.ingest.anilist estadisticas`
y al menos una corrida de `python -m src.ingest.anilist_usuarios`):
    python -m src.build.anime

Salidas (data/processed/):
    anime_pares.parquet              pares de la muestra principal y continuaciones programadas, con covariables
    anime_referencia.parquet         población de referencia para mu(X), con las mismas covariables
    anime_usuarios.parquet           una fila por (usuario, par) para cada usuario que puntuó la parte 1
    anime_usuarios_resumen.parquet   por par: cuántos puntuaron la parte 1 y cuántos siguieron
Y el reporte reports/fase1_anime.md (cobertura y representatividad de la muestra de usuarios).

El diccionario de cada columna está en docs/datos.md.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import DATA_INTERIM, DATA_PROCESSED, REPORTS
from src.ingest.anilist import MEDIA_PATH, STATS_PATH
from src.ingest.anilist_usuarios import read_lists

PAIRS_IN = DATA_INTERIM / "anime_pares.parquet"
REF_IN = DATA_INTERIM / "anime_referencia.parquet"
PAIRS_OUT = DATA_PROCESSED / "anime_pares.parquet"
REF_OUT = DATA_PROCESSED / "anime_referencia.parquet"
USERS_OUT = DATA_PROCESSED / "anime_usuarios.parquet"
SUMMARY_OUT = DATA_PROCESSED / "anime_usuarios_resumen.parquet"
REPORT_PATH = REPORTS / "fase1_anime.md"

GENRES = ["Action", "Adventure", "Comedy", "Drama", "Ecchi", "Fantasy", "Horror", "Mahou Shoujo",
          "Mecha", "Music", "Mystery", "Psychological", "Romance", "Sci-Fi", "Slice of Life",
          "Sports", "Supernatural", "Thriller"]
STATS_COLS = ["n_puntajes", "media_dist", "de_dist", "estado_completed", "estado_dropped",
              "estado_current", "estado_paused", "estado_planning"]


def genre_dummies(genres: pd.Series, prefix: str = "gen_") -> pd.DataFrame:
    g = genres.fillna("").astype(str).str.split(",")
    return pd.DataFrame({f"{prefix}{x.lower().replace(' ', '_').replace('-', '_')}": g.apply(lambda l: x in l)
                         for x in GENRES}, index=genres.index)


def _add_stats(df: pd.DataFrame, stats: pd.DataFrame | None, id_col: str, suffix: str) -> pd.DataFrame:
    if stats is None or not len(stats):
        for c in STATS_COLS:
            df[f"{c}{suffix}"] = np.nan
        return df
    s = stats.set_index("id")[STATS_COLS]
    s.columns = [f"{c}{suffix}" for c in STATS_COLS]
    return df.join(s, on=id_col)


def build_pairs(pairs: pd.DataFrame, media: pd.DataFrame, stats: pd.DataFrame | None) -> pd.DataFrame:
    p = pairs[pairs.principal | pairs.programada].copy()
    p["grupo"] = np.where(p.principal, "principal", "programada")
    mv = media.set_index("id")
    for k in ("1", "2"):
        p[f"nota_media_{k}"] = p[f"id_{k}"].map(mv.nota_media)
        p[f"fuente_{k}"] = p[f"id_{k}"].map(mv.fuente)
        p[f"episodios_{k}"] = p[f"id_{k}"].map(mv.episodios)
        p[f"log_popularidad_{k}"] = np.log10(p[f"popularidad_{k}"].astype(float))
    p["decada_1"] = (p.anio_1.astype(float) // 10 * 10).astype("Int64")
    # Orden del par dentro de su franquicia (1 = temporadas 1 y 2 de la cadena)
    p["parte"] = (p.sort_values(["anio_1", "id_1"]).groupby("franquicia").cumcount() + 1)
    p = _add_stats(p, stats, "id_1", "_1")
    p = _add_stats(p, stats, "id_2", "_2")
    p["retencion_completados"] = p.estado_completed_2 / p.estado_completed_1
    p = pd.concat([p, genre_dummies(p.generos_1)], axis=1)
    cols = (["grupo", "franquicia", "parte", "pares_franquicia",
             "id_1", "titulo_1", "titulo_en_1", "anio_1", "decada_1", "nota_1", "nota_media_1",
             "popularidad_1", "log_popularidad_1", "episodios_1", "fuente_1", "estudio_1", "generos_1",
             "id_2", "titulo_2", "titulo_en_2", "anio_2", "nota_2", "nota_media_2",
             "popularidad_2", "log_popularidad_2", "episodios_2", "fuente_2", "estudio_2", "generos_2",
             "brecha_meses", "mismo_estudio", "via_puente", "ramificada", "reordenado",
             "retencion_completados"]
            + [f"{c}_{k}" for k in ("1", "2") for c in STATS_COLS]
            + [c for c in p.columns if c.startswith("gen_")])
    return p[cols].reset_index(drop=True)


def build_reference(ref: pd.DataFrame, stats: pd.DataFrame | None) -> pd.DataFrame:
    r = ref.copy()
    r["decada"] = (r.anio.astype(float) // 10 * 10).astype("Int64")
    r["log_popularidad"] = np.log10(r.popularidad.astype(float))
    r = pd.concat([r, genre_dummies(r.generos)], axis=1)
    cols = (["id", "titulo", "titulo_en", "anio", "decada", "nota", "nota_media", "popularidad",
             "log_popularidad", "episodios", "fuente", "estudio", "generos", "tiene_secuela"]
            + [c for c in r.columns if c.startswith("gen_")])
    return r[cols].reset_index(drop=True)


def build_users(lists: list[dict], pairs: pd.DataFrame) -> pd.DataFrame:
    """Una fila por (usuario, par) para cada usuario que puntuó la parte 1.

    r_1 y r_2 están en escala 0-100 (AniList normaliza todas las escalas).
    r_2 es NaN si el usuario no puntuó la parte 2: estado_2 vacío si no la
    tiene en la lista (o solo como pendiente, que no se descarga), o el estado
    si la tiene sin puntaje. Se excluyen los usuarios con probable escala de 3
    puntos.
    """
    by_first = {int(r.id_1): (int(r.id_2), r.franquicia, r.grupo) for r in pairs.itertuples()}
    rows = []
    for u in lists:
        if not u.get("ok") or u.get("probable_3"):
            continue
        entries = {int(mid): (st, sc) for mid, st, sc in u.get("entradas", [])}
        for mid, (st1, sc1) in entries.items():
            if mid not in by_first or not sc1:
                continue
            id2, franq, grupo = by_first[mid]
            st2, sc2 = entries.get(id2, (None, 0))
            rows.append({"usuario": u["id"], "franquicia": franq, "grupo": grupo,
                         "id_1": mid, "id_2": id2, "r_1": float(sc1), "estado_1": st1,
                         "r_2": float(sc2) if sc2 else np.nan, "estado_2": st2})
    df = pd.DataFrame(rows, columns=["usuario", "franquicia", "grupo", "id_1", "id_2", "r_1",
                                     "estado_1", "r_2", "estado_2"])
    return df.astype({"usuario": "int64", "franquicia": "int64", "id_1": "int64", "id_2": "int64",
                      "r_1": "float64", "r_2": "float64"})


def summarize_users(users: pd.DataFrame, pairs: pd.DataFrame) -> pd.DataFrame:
    """Cobertura por par y comparación de la muestra con la distribución completa.

    Solo usa la parte 1, salvo la cantidad de usuarios que siguieron: este
    resumen no muestra diferencias de nota entre partes.
    """
    g = users.groupby("id_1")
    s = pd.DataFrame({
        "n_puntuaron_1": g.size(),
        "n_siguieron": g.r_2.count(),
        "media_r1_muestra": g.r_1.mean(),
    })
    out = pairs[["id_1", "id_2", "grupo", "franquicia", "titulo_1", "media_dist_1"]].join(s, on="id_1")
    out[["n_puntuaron_1", "n_siguieron"]] = out[["n_puntuaron_1", "n_siguieron"]].fillna(0).astype(int)
    return out


def write_report(summary: pd.DataFrame, users: pd.DataFrame, n_lists: int,
                 path: Path = REPORT_PATH) -> str:
    main = summary[summary.grupo == "principal"]
    lines = [
        "# Fase 1: anime",
        "",
        f"Generado el {date.today().isoformat()} con `python -m src.build.anime`.",
        "Este reporte describe la cobertura de la muestra de usuarios; no muestra diferencias de nota entre partes.",
        "",
        f"- Usuarios usados (sin la probable escala de 3 puntos): {n_lists:,}".replace(",", "."),
        f"- Filas usuario-par: {len(users):,}".replace(",", "."),
        "",
        "## Cobertura de la muestra principal",
        "",
        "| Usuarios que puntuaron la parte 1 | Pares | … de los cuales siguieron ≥ 30 |",
        "|---|---:|---:|",
    ]
    for lo in (1, 30, 100, 300, 1000):
        sel = main[main.n_puntuaron_1 >= lo]
        lines.append(f"| ≥ {lo} | {len(sel)} | {int((sel.n_siguieron >= 30).sum())} |")
    comp = main[(main.n_puntuaron_1 >= 30) & main.media_dist_1.notna()]
    lines += ["", "## Representatividad", ""]
    if len(comp) >= 3:
        diff = comp.media_r1_muestra - comp.media_dist_1
        r = np.corrcoef(comp.media_r1_muestra, comp.media_dist_1)[0, 1]
        lines += [
            f"Para los {len(comp)} pares con ≥ 30 usuarios en la muestra, la media de la parte 1 "
            "en la muestra se compara con la media de la distribución completa que publica AniList "
            "(agrupada de a 10 puntos, así que es aproximada):",
            "",
            f"- Correlación entre las dos: {r:.3f}",
            f"- Diferencia media (muestra − distribución): {diff.mean():+.2f} puntos "
            f"(DE {diff.std():.2f}, en escala 0-100)",
            "",
            "Una diferencia media cercana a 0 indica que la muestra de usuarios no está sesgada "
            "hacia usuarios más generosos o más exigentes que el resto de AniList.",
        ]
    else:
        lines.append("Todavía no hay suficientes pares con ≥ 30 usuarios para comparar.")
    text = "\n".join(lines) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return text


def main(argv: list[str] | None = None) -> int:
    for p, cmd in [(PAIRS_IN, "python -m src.viability.anime"), (MEDIA_PATH, "python -m src.ingest.anilist")]:
        if not p.exists():
            print(f"Falta {p.name}. Corré primero: {cmd}")
            return 1
    pairs_in, ref_in, media = pd.read_parquet(PAIRS_IN), pd.read_parquet(REF_IN), pd.read_parquet(MEDIA_PATH)
    stats = pd.read_parquet(STATS_PATH) if STATS_PATH.exists() else None
    if stats is None:
        print("Aviso: faltan las distribuciones de puntaje. Corré: python -m src.ingest.anilist estadisticas")

    pairs = build_pairs(pairs_in, media, stats)
    reference = build_reference(ref_in, stats)
    lists = read_lists()
    n_lists = sum(1 for u in lists if u.get("ok") and not u.get("probable_3"))
    if not n_lists:
        print("Aviso: todavía no hay usuarios. Corré: python -m src.ingest.anilist_usuarios")
    users = build_users(lists, pairs)
    summary = summarize_users(users, pairs)

    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    pairs.to_parquet(PAIRS_OUT, index=False)
    reference.to_parquet(REF_OUT, index=False)
    users.to_parquet(USERS_OUT, index=False)
    summary.to_parquet(SUMMARY_OUT, index=False)
    write_report(summary, users, n_lists)
    n_main = int((pairs.grupo == "principal").sum())
    print(f"Pares: {n_main} en la muestra principal y {len(pairs) - n_main} programados -> {PAIRS_OUT.name}")
    print(f"Referencia: {len(reference):,} series -> {REF_OUT.name}")
    print(f"Usuarios: {n_lists:,} listas, {len(users):,} filas usuario-par -> {USERS_OUT.name}")
    print(f"Reporte: reports/{REPORT_PATH.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())