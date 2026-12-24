"""Cobertura de tags y reviews antes de codificar (viabilidad de la fase 3).

Uso (desde la raíz del repo, después de bajar el Tag Genome y las reviews de AniList):
    python -m src.porque.cobertura

Salida:
    reports/viabilidad_resenas.md

Cuenta cuántos pares tienen tags y reviews suficientes en las dos partes, y
cuántas reviews hay que codificar. El criterio para seguir es el del
prerregistro: al menos 150 pares por medio para el análisis de la caída.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from src.config import DATA_INTERIM, DATA_PROCESSED, REPORTS, PorQueRules as R

REPORT = REPORTS / "viabilidad_resenas.md"


def _n_utiles(df: pd.DataFrame, obra: str, n_cod: int) -> pd.Series:
    """Reviews que se van a codificar por obra (las primeras n_cod del orden al azar)."""
    return df[df.orden < n_cod].groupby(obra).size()


def cobertura(processed: Path = DATA_PROCESSED, interim: Path = DATA_INTERIM) -> dict:
    out = {}
    cp = pd.read_parquet(processed / "cine_pares.parquet")
    cp = cp[cp.grupo == "principal"]
    cd = pd.read_parquet(processed / "cine_director.parquet").merge(cp[["tconst_1", "tconst_2"]])
    ap = pd.read_parquet(processed / "anime_pares.parquet")
    ap = ap[ap.grupo.isin(["principal", "programada"]) & ~(ap.brecha_meses < 0)]

    if (interim / "genome_tags.parquet").exists():
        con_tags = set(pd.read_parquet(interim / "genome_tags.parquet", columns=["tconst"]).tconst)
        ok = cp.tconst_1.isin(con_tags) & cp.tconst_2.isin(con_tags)
        okd = cd.tconst_1.isin(con_tags) & cd.tconst_2.isin(con_tags) & cd.tconst_sig.isin(con_tags)
        out["tags"] = {"pares": int(len(cp)), "pares_con_tags": int(ok.sum()),
                       "franquicias": int(cp[ok].franquicia.nunique()),
                       "pares_director": int(len(cd)), "pares_director_con_tags": int(okd.sum())}

    if (interim / "resenas_cine.parquet").exists():
        rc = pd.read_parquet(interim / "resenas_cine.parquet", columns=["tconst", "orden"])
        n = _n_utiles(rc, "tconst", R.RESENAS_CODIFICAR_CINE)
        bien = set(n[n >= R.MIN_RESENAS_OBRA].index)
        ok = cp.tconst_1.isin(bien) & cp.tconst_2.isin(bien)
        okd = cd.tconst_1.isin(bien) & cd.tconst_2.isin(bien) & cd.tconst_sig.isin(bien)
        out["cine"] = {"pares": int(len(cp)), "pares_ok": int(ok.sum()),
                       "franquicias": int(cp[ok].franquicia.nunique()),
                       "pares_director_ok": int(okd.sum()), "obras_con_resenas": int(len(n)),
                       "a_codificar": int(n.sum()), "mediana_por_obra": float(n.median()) if len(n) else 0.0}

    if (interim / "resenas_anime.parquet").exists():
        ra = pd.read_parquet(interim / "resenas_anime.parquet", columns=["id_media", "orden", "n_disponibles"])
        n = _n_utiles(ra, "id_media", R.RESENAS_CODIFICAR_ANIME)
        bien = set(n[n >= R.MIN_RESENAS_OBRA].index)
        res = {}
        for g in ["principal", "programada"]:
            sub = ap[ap.grupo == g]
            ok = sub.id_1.astype(int).isin(bien) & sub.id_2.astype(int).isin(bien)
            res[g] = {"pares": int(len(sub)), "pares_ok": int(ok.sum()),
                      "franquicias": int(sub[ok].franquicia.nunique())}
        disp = ra.groupby("id_media").n_disponibles.first()
        out["anime"] = {**res, "obras_con_resenas": int(len(n)), "a_codificar": int(n.sum()),
                        "mediana_por_obra": float(n.median()) if len(n) else 0.0,
                        "mediana_disponibles": float(disp.median()) if len(disp) else 0.0}
    return out


def reporte(c: dict) -> str:
    L = ["# Viabilidad de la fase 3: tags y reviews", "",
         f"Una obra entra si tiene al menos {R.MIN_RESENAS_OBRA} reviews para codificar; un par, si las dos partes "
         f"entran. Criterio para el análisis de la caída: al menos {R.MIN_PARES} pares por medio.", ""]
    total = 0
    if "tags" in c:
        t = c["tags"]
        L += ["## Tags (Tag Genome, cine)", "",
              f"- Pares con tags en las dos películas: **{t['pares_con_tags']}** de {t['pares']} "
              f"({t['franquicias']} sagas).",
              f"- Pares con control por director (las tres películas con tags): **{t['pares_director_con_tags']}** "
              f"de {t['pares_director']}.", ""]
    if "cine" in c:
        x = c["cine"]
        total += x["a_codificar"]
        L += ["## Reviews de cine (IMDb, vía Tag Genome)", "",
              f"- Pares con reviews suficientes: **{x['pares_ok']}** de {x['pares']} ({x['franquicias']} sagas): "
              f"{'alcanza' if x['pares_ok'] >= R.MIN_PARES else '**no alcanza**'}.",
              f"- Pares con control por director: **{x['pares_director_ok']}**.",
              f"- Películas con reviews: {x['obras_con_resenas']}; reviews a codificar: {x['a_codificar']} "
              f"(mediana {x['mediana_por_obra']:.0f} por película).", ""]
    if "anime" in c:
        x = c["anime"]
        total += x["a_codificar"]
        p, q = x["principal"], x["programada"]
        L += ["## Reviews de anime (AniList)", "",
              f"- Pares principales con reviews suficientes: **{p['pares_ok']}** de {p['pares']} "
              f"({p['franquicias']} franquicias): {'alcanza' if p['pares_ok'] >= R.MIN_PARES else '**no alcanza**'}.",
              f"- Pares programados: {q['pares_ok']} de {q['pares']}.",
              f"- Temporadas con reviews: {x['obras_con_resenas']}; reviews a codificar: {x['a_codificar']} "
              f"(mediana {x['mediana_por_obra']:.0f} por temporada; mediana disponible {x['mediana_disponibles']:.0f}).", ""]
    if total:
        L += ["## Tiempo de codificación", "",
              f"{total} reviews en total. A 2 segundos por review son unas {total * 2 / 3600:.0f} horas; a 5 segundos, "
              f"unas {total * 5 / 3600:.0f}. La velocidad real la da `python -m src.porque.codificar prueba`.", ""]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    c = cobertura()
    if not c:
        print("No encontré tags ni reviews en data/interim: corré antes src.ingest.genome y src.ingest.anilist_resenas.")
        return 1
    md = reporte(c)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())